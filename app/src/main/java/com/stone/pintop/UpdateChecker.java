package com.stone.pintop;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.widget.Toast;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.lang.ref.WeakReference;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.Executors;
import javax.net.ssl.HttpsURLConnection;

/** Process-wide request, with no retained Activity and no background scheduling. */
public final class UpdateChecker extends Application implements Application.ActivityLifecycleCallbacks {
    private final Handler main = new Handler(Looper.getMainLooper());
    private final java.util.concurrent.ExecutorService worker = Executors.newSingleThreadExecutor();
    private WeakReference<Activity> foreground = new WeakReference<>(null);
    private SharedPreferences prefs;
    private boolean busy, manual, pending;
    private JSONObject pendingResult;
    private String pendingError;
    private AlertDialog dialog;
    private Activity dialogOwner;

    @Override public void onCreate() {
        super.onCreate();
        prefs = getSharedPreferences("updates", MODE_PRIVATE);
        registerActivityLifecycleCallbacks(this);
    }
    public void check(Activity activity, boolean requested) {
        if (requested) {
            manual = true;
            Toast.makeText(activity, "正在检查更新…", Toast.LENGTH_SHORT).show();
        }
        if (busy) return;
        long now = System.currentTimeMillis();
        if (!UpdatePolicy.request(requested, now, prefs.getLong("requestedAt", 0))) return;
        // Record before dispatch, including failures; manual requests also count for automatic throttling.
        prefs.edit().putLong("requestedAt", now).apply();
        busy = true;
        worker.execute(() -> {
            JSONObject result = null;
            String error = null;
            try { result = fetch(); }
            catch (java.net.SocketTimeoutException e) { error = "请求超时，请稍后重试"; }
            catch (java.net.UnknownHostException e) { error = "无法连接 GitHub，请检查网络"; }
            catch (Exception e) { error = e instanceof IOException ? e.getMessage() : "更新元数据无效"; }
            JSONObject release = result;
            String failure = error;
            main.post(() -> finish(release, failure));
        });
    }
    private void finish(JSONObject result, String error) {
        busy = false;
        boolean requested = manual;
        manual = false;
        Activity a = foreground.get();
        if (a == null || a.isFinishing() || a.isDestroyed()) {
            pending = true;
            pendingResult = result;
            pendingError = error;
            manual = requested;
            return;
        }
        if (error != null) {
            if (requested) show(a, new AlertDialog.Builder(a).setTitle("检查更新失败")
                    .setMessage(error).setNegativeButton("关闭", null)
                    .setPositiveButton("重试", (d, w) -> check(a, true)));
            return;
        }
        int code = result.optInt("versionCode");
        if (!UpdatePolicy.offer(code, BuildConfig.VERSION_CODE, prefs.getInt("skipped", 0), requested)) {
            if (requested) Toast.makeText(a, "已是最新版本", Toast.LENGTH_LONG).show();
            return;
        }
        String version = result.optString("versionName");
        String title = version + " · 构建 " + code
                + (version.equals(BuildConfig.VERSION_NAME) ? "（修复构建）" : "");
        show(a, new AlertDialog.Builder(a).setTitle(title).setMessage(result.optString("notes"))
                .setNegativeButton("稍后", null)
                .setNeutralButton("跳过此构建", (d, w) -> prefs.edit().putInt("skipped", code).apply())
                .setPositiveButton("前往下载", (d, w) -> {
                    try { a.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(result.optString("page")))); }
                    catch (android.content.ActivityNotFoundException e) {
                        Toast.makeText(a, "未找到浏览器", Toast.LENGTH_LONG).show();
                    }
                }));
    }
    private void show(Activity a, AlertDialog.Builder builder) {
        dismiss();
        dialogOwner = a;
        dialog = builder.show();
    }
    private void dismiss() {
        if (dialog != null) dialog.dismiss();
        dialog = null;
        dialogOwner = null;
    }
    static JSONObject fetch() throws Exception {
        JSONObject release = new JSONObject(get("https://api.github.com/repos/" + BuildConfig.UPDATE_REPO + "/releases/latest"));
        if (release.optBoolean("draft") || release.optBoolean("prerelease")) throw new IOException("没有正式 Release");
        JSONObject meta = asset(release.getJSONArray("assets"), "update.json");
        return parse(release, new JSONObject(get(meta.getString("browser_download_url"))),
                Build.VERSION.SDK_INT, BuildConfig.VERSION_CODE);
    }
    static JSONObject parse(JSONObject release, JSONObject data, int deviceSdk, int localCode) throws Exception {
        JSONArray assets = release.getJSONArray("assets");
        Object code = data.get("versionCode"), sdk = data.get("minSdk");
        if (!(code instanceof Integer) || (int) code <= 0 || !(sdk instanceof Integer) || (int) sdk < 1
                || data.getString("versionName").trim().isEmpty()
                || !data.getString("sha256").matches("[a-fA-F0-9]{64}")
                || !data.getString("commit").matches("[a-fA-F0-9]{40}")) throw new IOException("更新元数据无效");
        String apkName = data.getString("apkName");
        if (!apkName.endsWith(".apk") || apkName.contains("/")) throw new IOException("更新元数据无效");
        JSONObject apk = asset(assets, apkName);
        https(apk.getString("browser_download_url"));
        String digest = apk.optString("digest");
        if (!digest.isEmpty() && !digest.equalsIgnoreCase("sha256:" + data.getString("sha256")))
            throw new IOException("安装包校验信息不一致");
        if ((int) code > localCode && (int) sdk > deviceSdk)
            throw new IOException("新构建需要 Android API " + sdk + "，当前设备不兼容");
        String page = release.getString("html_url");
        if (!page.startsWith("https://github.com/" + BuildConfig.UPDATE_REPO + "/releases/"))
            throw new IOException("Release 地址无效");
        data.put("page", page);
        data.put("notes", release.optString("body", "").isEmpty() ? "暂无更新说明" : release.getString("body"));
        return data;
    }
    private static JSONObject asset(JSONArray assets, String name) throws Exception {
        JSONObject found = null;
        for (int i = 0; i < assets.length(); i++) {
            JSONObject item = assets.getJSONObject(i);
            if (name.equals(item.optString("name"))) {
                if (found != null || !"uploaded".equals(item.optString("state")) || item.optLong("size") <= 0)
                    throw new IOException("安装包或元数据尚未就绪");
                found = item;
            }
        }
        if (found == null) throw new IOException("Release 缺少附件：" + name);
        return found;
    }
    private static URL https(String value) throws Exception {
        URL url = new URL(value);
        if (!"https".equals(url.getProtocol())) throw new IOException("更新地址必须使用 HTTPS");
        return url;
    }
    interface Connections { HttpsURLConnection open(URL url) throws Exception; }
    static String get(String value) throws Exception {
        return get(value, url -> (HttpsURLConnection) url.openConnection());
    }
    static String get(String value, Connections connections) throws Exception {
        for (int redirects = 0; redirects < 6; redirects++) {
            HttpsURLConnection c = connections.open(https(value));
            c.setConnectTimeout(10000);
            c.setReadTimeout(10000);
            c.setInstanceFollowRedirects(false);
            c.setRequestProperty("User-Agent", "PinTop-update");
            c.setRequestProperty("Accept", "application/json");
            try {
                int status = c.getResponseCode();
                if (status >= 300 && status < 400) { value = new URL(https(value), c.getHeaderField("Location")).toString(); continue; }
                if (status == 404) throw new IOException("没有正式 Release 或更新附件尚未就绪");
                if (status == 403 || status == 429) throw new IOException("GitHub 访问受限或请求限流，请稍后重试");
                if (status != 200) throw new IOException("GitHub 请求失败（HTTP " + status + "）");
                try (var in = c.getInputStream(); var out = new ByteArrayOutputStream()) {
                    byte[] buffer = new byte[8192]; int n;
                    while ((n = in.read(buffer)) != -1) {
                        if (out.size() + n > 1024 * 1024) throw new IOException("更新数据过大");
                        out.write(buffer, 0, n);
                    }
                    return out.toString(StandardCharsets.UTF_8.name());
                }
            } finally { c.disconnect(); }
        }
        throw new IOException("GitHub 重定向过多");
    }
    @Override public void onActivityResumed(Activity a) {
        foreground = new WeakReference<>(a);
        if (pending) {
            pending = false;
            JSONObject result = pendingResult;
            String error = pendingError;
            pendingResult = null;
            pendingError = null;
            finish(result, error);
        }
        check(a, false);
    }
    @Override public void onActivityPaused(Activity a) {
        if (foreground.get() == a) foreground.clear();
        if (dialogOwner == a) dismiss();
    }
    @Override public void onActivityCreated(Activity a, Bundle b) { }
    @Override public void onActivityStarted(Activity a) { }
    @Override public void onActivityStopped(Activity a) { }
    @Override public void onActivitySaveInstanceState(Activity a, Bundle b) { }
    @Override public void onActivityDestroyed(Activity a) { if (dialogOwner == a) dismiss(); }
}
