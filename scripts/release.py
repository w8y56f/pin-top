#!/usr/bin/env python3
"""Prepare locally, then explicitly publish. All generated artifacts live under build/release."""
import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/release'


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def gh(path, *args):
    result = run('gh', 'api', path, *args)
    return json.loads(result) if result else None


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def download(asset, path):
    url = asset['browser_download_url']
    if not url.startswith('https://'):
        raise RuntimeError('Non-HTTPS asset')
    if asset.get('url'):
        # Draft assets require authenticated API access; keep tokens out of URLs and output.
        with Path(path).open('wb') as output:
            subprocess.run(['gh', 'api', asset['url'], '-H', 'Accept: application/octet-stream'],
                           cwd=ROOT, stdout=output, check=True, timeout=180)
        return
    run('curl', '--fail', '--silent', '--show-error', '--location',
        '--proto', '=https', '--proto-redir', '=https', '--connect-timeout', '15',
        '--max-time', '180', '--output', str(path), url)



def inspect(apk):
    text = run(str(TOOLS / 'aapt'), 'dump', 'badging', str(apk))
    def field(pattern):
        match = re.search(pattern, text)
        if not match:
            raise RuntimeError('Cannot read APK metadata')
        return match.group(1)
    signatures = run(str(TOOLS / 'apksigner'), 'verify', '--print-certs', str(apk))
    certs = sorted(re.findall(r'Signer #\d+ certificate SHA-256 digest: (\w+)', signatures))
    if not certs:
        raise RuntimeError('Missing signing certificate')
    return dict(package=field(r"package: name='([^']+)'"),
                versionCode=int(field(r"versionCode='(\d+)'")),
                versionName=field(r"versionName='([^']+)'"),
                minSdk=int(field(r"sdkVersion:'(\d+)'")), certificates=certs)


def next_code(current, history):
    return max(current, history + 1)


def validate(meta, actual, apk):
    for key in ('versionCode', 'versionName', 'minSdk', 'package'):
        if meta[key] != actual[key]:
            raise RuntimeError('APK metadata mismatch: ' + key)
    if meta['sha256'] != digest(apk) or meta['certificates'] != actual['certificates']:
        raise RuntimeError('APK hash/signature mismatch')


def releases():
    pages = json.loads(run('gh', 'api', '--paginate', '--slurp', f'repos/{REPO}/releases?per_page=100'))
    return [r for page in pages for r in page]


def history(items):
    maximum, certificates = 0, None
    for release in items:
        apks = [a for a in release['assets'] if a['name'].endswith('.apk')]
        if not apks:
            raise RuntimeError('Historical release has no APK; cannot determine build/signature')
        metadata = next((a for a in release['assets'] if a['name'] == 'update.json'), None)
        data = None
        if metadata:
            path = OUT / 'historical.json'
            download(metadata, path)
            data = json.loads(path.read_text())
        matched = False
        for asset in apks:
            path = OUT / 'historical.apk'
            download(asset, path)
            actual = inspect(path)
            if actual['package'] != 'com.stone.pintop':
                raise RuntimeError('Historical package mismatch')
            maximum = max(maximum, actual['versionCode'])
            if certificates is not None and certificates != actual['certificates']:
                raise RuntimeError('Historical signing certificates differ')
            certificates = actual['certificates']
            if data and data['apkName'] == asset['name']:
                for key in ('versionCode', 'versionName', 'minSdk'):
                    if data[key] != actual[key]:
                        raise RuntimeError('Historical metadata mismatch')
                if data['sha256'] != digest(path):
                    raise RuntimeError('Historical APK hash mismatch')
                matched = True
        if data and not matched:
            raise RuntimeError('Historical update.json references missing APK')
    return maximum, certificates


def prepare(items):
    version = re.search(r'versionName = "([^"]+)"', (ROOT / 'app/build.gradle.kts').read_text())[1]
    # A previous attempt may have created our draft before uploading any assets.
    items = [r for r in items if r['assets'] or r['tag_name'] != version or not r['draft']]
    saved = OUT / 'prepared.json'
    if saved.exists():
        previous = json.loads(saved.read_text())
        apk = OUT / previous['apkName']
        configured = int(re.search(r'versionCode = (\d+)', (ROOT / 'app/build.gradle.kts').read_text())[1])
        if (previous['commit'] == run('git', 'rev-parse', 'HEAD')
                and configured == previous['versionCode'] and not run('git', 'status', '--porcelain')
                and not previous.get('dirty') and apk.exists()):
            validate(previous, inspect(apk), apk)
            maximum, certs = history([r for r in items if r['assets']])
            if maximum <= previous['versionCode'] and (certs is None or certs == previous['certificates']):
                print('Reusing prepared build:', apk)
                return
    maximum, certificates = history(items)
    gradle = ROOT / 'app/build.gradle.kts'
    text = gradle.read_text()
    current = int(re.search(r'versionCode = (\d+)', text)[1])
    code = next_code(current, maximum)
    gradle.write_text(re.sub(r'versionCode = \d+', f'versionCode = {code}', text))
    subprocess.check_call(['./gradlew', ':app:assembleDebug'], cwd=ROOT)
    output = json.loads((ROOT / 'app/build/outputs/apk/debug/output-metadata.json').read_text())
    source = ROOT / 'app/build/outputs/apk/debug' / output['elements'][0]['outputFile']
    actual = inspect(source)
    if actual['versionCode'] != code or actual['package'] != 'com.stone.pintop':
        raise RuntimeError('Unexpected build metadata')
    if certificates is not None and actual['certificates'] != certificates:
        raise RuntimeError('Signing key differs from historical release; do not replace key')
    name = f"pin-top-{actual['versionName']}-build-{code}.apk"
    target = OUT / name
    target.write_bytes(source.read_bytes())
    meta = dict(actual, apkName=name, sha256=digest(target), commit=run('git', 'rev-parse', 'HEAD'))
    (OUT / 'update.json').write_text(json.dumps(meta, indent=2) + '\n')
    (OUT / 'prepared.json').write_text(json.dumps(dict(meta, dirty=bool(run('git', 'status', '--porcelain'))), indent=2))
    print(target)
    print('Prepared locally. Commit/push only with existing user authorization, then prepare again before publish.')


def publish(items, notes_file=None):
    meta = json.loads((OUT / 'update.json').read_text())
    prepared = json.loads((OUT / 'prepared.json').read_text())
    if prepared.get('dirty') or run('git', 'status', '--porcelain') or run('git', 'rev-parse', 'HEAD') != meta['commit']:
        raise RuntimeError('Publish requires a clean, unchanged prepared commit; commit/push require user authorization')
    run('git', 'fetch', 'origin')
    branch = run('git', 'branch', '--show-current')
    run('git', 'merge-base', '--is-ancestor', meta['commit'], f'origin/{branch}')
    apk = OUT / meta['apkName']
    validate(meta, inspect(apk), apk)
    maximum, certificates = history([r for r in items if r['assets'] or r['tag_name'] != meta['versionName'] or not r['draft']])
    if certificates and certificates != meta['certificates']:
        raise RuntimeError('Signing certificate mismatch')
    tag = meta['versionName']
    release = next((r for r in items if r['tag_name'] == tag), None)
    if release and (release.get('immutable') or release['prerelease']):
        raise RuntimeError('Release immutable or prerelease; stop without replacing assets')
    # Equal build is only a retry if its uploaded APK is byte-for-byte identical.
    if maximum >= meta['versionCode']:
        existing = next((a for a in (release or {}).get('assets', []) if a['name'] == meta['apkName']), None)
        if maximum != meta['versionCode'] or not existing:
            raise RuntimeError('Build code must exceed historical builds')
        path = OUT / 'retry.apk'
        download(existing, path)
        if digest(path) != meta['sha256']:
            raise RuntimeError('Refusing to overwrite a different build')
    marker = f"<!-- pintop-build-{meta['versionCode']} -->"
    body = Path(notes_file).read_text() if notes_file else ((release or {}).get('body') or '')
    if marker not in body:
        body += (f"\n\n{marker}\n版本 {tag} / versionCode: {meta['versionCode']}\n"
                 f"构建提交: {meta['commit']}\nSHA-256: {meta['sha256']}\n"
                 '使用既有 debug 签名。原 Tag 指向首次发布代码；修复构建提交以上述元数据为准。\n')
    notes = OUT / 'notes.md'
    notes.write_text(body)
    if not release:
        # Never silently reuse an unrelated existing tag.
        existing_tag = run('git', 'ls-remote', 'origin', f'refs/tags/{tag}', f'refs/tags/{tag}^{{}}')
        if existing_tag and existing_tag.splitlines()[-1].split()[0] != meta['commit']:
            raise RuntimeError('Existing tag points elsewhere; refusing to move it')
        run('gh', 'release', 'create', tag, '--repo', REPO, '--target', meta['commit'], '--title', tag,
            '--notes-file', str(notes), '--draft')
        release = next(r for r in releases() if r['tag_name'] == tag)
    # New APK first; metadata second; verify remote bytes before deleting old APKs.
    assets = release['assets']
    existing = next((a for a in assets if a['name'] == meta['apkName']), None)
    if existing:
        path = OUT / 'existing.apk'
        download(existing, path)
        if digest(path) != meta['sha256']:
            raise RuntimeError('Same asset name contains different APK')
    else:
        run('gh', 'release', 'upload', tag, str(apk), '--repo', REPO)
    run('gh', 'release', 'upload', tag, str(OUT / 'update.json'), '--clobber', '--repo', REPO)
    remote = gh(f'repos/{REPO}/releases/{release["id"]}')
    remote_meta = next(a for a in remote['assets'] if a['name'] == 'update.json')
    download(remote_meta, OUT / 'verified.json')
    if json.loads((OUT / 'verified.json').read_text()) != meta:
        raise RuntimeError('Remote metadata differs')
    remote_apk = next(a for a in remote['assets'] if a['name'] == meta['apkName'])
    download(remote_apk, OUT / 'verified.apk')
    validate(meta, inspect(OUT / 'verified.apk'), OUT / 'verified.apk')
    target = []
    if release['draft']:
        existing_tag = run('git', 'ls-remote', 'origin', f'refs/tags/{tag}', f'refs/tags/{tag}^{{}}')
        if existing_tag and existing_tag.splitlines()[-1].split()[0] != meta['commit']:
            raise RuntimeError('Draft tag points elsewhere; refusing to move it')
        target = ['--target', meta['commit']]
    run('gh', 'release', 'edit', tag, '--repo', REPO, '--notes-file', str(notes), '--draft=false', '--latest', *target)
    for old in remote['assets']:
        if old['name'].endswith('.apk') and old['name'] != meta['apkName']:
            gh(f'repos/{REPO}/releases/assets/{old["id"]}', '-X', 'DELETE')
    print(remote['html_url'])


@contextmanager
def remote_lock():
    # Git ref creation is atomic across machines; never steal an existing lock.
    ref = 'refs/heads/pintop-release-lock'
    gh(f'repos/{REPO}/git/refs', '-X', 'POST', '-f', f'ref={ref}',
       '-f', 'sha=' + run('git', 'rev-parse', 'HEAD'))
    try:
        yield
    finally:
        gh(f'repos/{REPO}/git/refs/heads/pintop-release-lock', '-X', 'DELETE')


def main():
    global REPO, TOOLS
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'publish'])
    parser.add_argument('--notes-file', type=Path, help='Release notes to use before appending build metadata')
    args = parser.parse_args()
    os.chdir(ROOT)
    origin = run('git', 'remote', 'get-url', 'origin')
    match = re.fullmatch(r'(?:https://github.com/|git@github.com:)([^/]+/[^/]+?)(?:\.git)?', origin)
    if not match:
        raise RuntimeError('Not a GitHub origin')
    REPO = match[1]
    sdk = os.environ.get('ANDROID_HOME') or re.search(r'^sdk.dir=(.+)$', (ROOT / 'local.properties').read_text(), re.M)[1]
    TOOLS = sorted((Path(sdk) / 'build-tools').iterdir(), key=lambda p: tuple(int(n) for n in p.name.split('.')))[-1]
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / 'release.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == 'prepare':
            prepare(releases())
        else:
            with remote_lock():
                publish(releases(), args.notes_file)


if __name__ == '__main__':
    main()
