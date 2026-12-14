import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('release', Path(__file__).with_name('release.py'))
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


class ReleaseTests(unittest.TestCase):
    def test_code_allocation(self):
        self.assertEqual(r.next_code(1, 5), 6)
        self.assertEqual(r.next_code(6, 5), 6)  # prepared but unpublished, including retry
        self.assertEqual(r.next_code(6, 6), 7)

    def test_publish_order_and_retry_protection(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            apk = out / 'pin-top-1.5.1-build-6.apk'
            apk.write_bytes(b'APK')
            actual = dict(versionCode=6, versionName='1.5.1', minSdk=30,
                          package='com.stone.pintop', certificates=['cert'])
            meta = dict(actual, apkName=apk.name, sha256=r.digest(apk), commit='a' * 40)
            (out / 'update.json').write_text(json.dumps(meta))
            (out / 'prepared.json').write_text(json.dumps(dict(meta, dirty=False)))
            old = dict(name='old.apk', id=1)
            new = dict(name=apk.name, id=2)
            metadata = dict(name='update.json', id=3)
            release = dict(tag_name='1.5.1', id=10, assets=[old], body='', draft=False,
                           prerelease=False, html_url='https://github.com/owner/repo/releases/tag/1.5.1')
            remote = dict(release, assets=[old, new, metadata])
            events = []
            def run(*args):
                if args[:3] == ('git', 'rev-parse', 'HEAD'):
                    return meta['commit']
                if args[:2] == ('git', 'status'):
                    return ''
                if args[:2] == ('git', 'branch'):
                    return 'main'
                events.append(args)
                return ''
            def download(asset, target):
                events.append(('download', asset['name']))
                Path(target).write_bytes(json.dumps(meta).encode() if asset['name'] == 'update.json' else b'APK')
            def gh(path, *args):
                events.append(('api', path, *args))
                return remote
            with patch.object(r, 'OUT', out), patch.object(r, 'REPO', 'owner/repo', create=True), \
                    patch.object(r, 'run', side_effect=run), patch.object(r, 'inspect', return_value=actual), \
                    patch.object(r, 'history', return_value=(5, ['cert'])), \
                    patch.object(r, 'download', side_effect=download), patch.object(r, 'gh', side_effect=gh):
                r.publish([release])
                uploads = [i for i, e in enumerate(events) if e[:3] == ('gh', 'release', 'upload')]
                self.assertEqual(len(uploads), 2)
                self.assertIn(str(apk), events[uploads[0]])
                self.assertIn(str(out / 'update.json'), events[uploads[1]])
                verified = events.index(('download', apk.name))
                deletion = next(i for i, e in enumerate(events) if e[-1] == 'DELETE')
                self.assertLess(uploads[1], verified)
                self.assertLess(verified, deletion)
                events.clear()
                with patch.object(r, 'history', return_value=(6, ['cert'])):
                    with self.assertRaises(RuntimeError):
                        r.publish([release])  # equal code without identical uploaded asset is forbidden
                self.assertFalse(any(e[:3] == ('gh', 'release', 'upload') for e in events))
                events.clear()
                with patch.object(r, 'history', return_value=(6, ['cert'])):
                    r.publish([dict(release, assets=[old, new, metadata])])
                self.assertEqual(len([e for e in events if e[:3] == ('gh', 'release', 'upload')]), 1)
                self.assertTrue(any(str(out / 'update.json') in e for e in events))
                with patch.object(r, 'history', return_value=(5, ['other-key'])):
                    with self.assertRaises(RuntimeError):
                        r.publish([release])

    def test_atomic_remote_lock_and_cleanup(self):
        events = []
        with patch.object(r, 'REPO', 'owner/repo', create=True), patch.object(r, 'run', return_value='a' * 40), \
                patch.object(r, 'gh', side_effect=lambda *args: events.append(args)):
            with self.assertRaises(RuntimeError):
                with r.remote_lock():
                    raise RuntimeError('interrupted publish')
        self.assertIn('POST', events[0])
        self.assertIn('DELETE', events[-1])
        with patch.object(r, 'REPO', 'owner/repo', create=True), patch.object(r, 'run', return_value='a' * 40), \
                patch.object(r, 'gh', side_effect=RuntimeError('lock already exists')) as api:
            with self.assertRaises(RuntimeError):
                with r.remote_lock():
                    self.fail('concurrent publication must not proceed')
            self.assertEqual(api.call_count, 1)  # do not delete another publisher's lock

    def test_draft_asset_uses_authenticated_api(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(r.subprocess, 'run') as process:
            r.download(dict(url='https://api.github.com/repos/owner/repo/releases/assets/1',
                            browser_download_url='https://github.com/owner/repo/releases/download/1/a.apk'),
                       Path(directory) / 'a.apk')
            command = process.call_args.args[0]
            self.assertEqual(command[:2], ['gh', 'api'])
            self.assertIn('Accept: application/octet-stream', command)
            self.assertTrue(process.call_args.kwargs['check'])

    def test_apk_metadata_and_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            apk = Path(directory) / 'app.apk'
            apk.write_bytes(b'actual')
            actual = dict(versionCode=6, versionName='1.5.1', minSdk=30, package='com.stone.pintop', certificates=['key'])
            meta = dict(actual, sha256=r.digest(apk))
            r.validate(meta, actual, apk)
            with self.assertRaises(RuntimeError):
                r.validate(dict(meta, versionCode=7), actual, apk)
            with self.assertRaises(RuntimeError):
                r.validate(dict(meta, certificates=['other']), actual, apk)
            apk.write_bytes(b'tampered')
            with self.assertRaises(RuntimeError):
                r.validate(meta, actual, apk)


if __name__ == '__main__':
    unittest.main()
