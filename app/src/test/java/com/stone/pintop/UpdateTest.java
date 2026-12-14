package com.stone.pintop;

import org.json.JSONArray;
import org.json.JSONObject;
import org.junit.Test;
import static org.junit.Assert.*;

public class UpdateTest {
    @Test public void codeAndSkipPolicy() {
        assertTrue(UpdatePolicy.offer(6, 5, 0, false)); // same display version is irrelevant
        assertFalse(UpdatePolicy.offer(5, 5, 0, true));
        assertFalse(UpdatePolicy.offer(4, 5, 0, true));
        assertFalse(UpdatePolicy.offer(6, 5, 6, false));
        assertTrue(UpdatePolicy.offer(6, 5, 6, true));
        assertTrue(UpdatePolicy.offer(7, 5, 6, false));
    }
    @Test public void throttle() {
        assertTrue(UpdatePolicy.due(100, 0));
        assertFalse(UpdatePolicy.due(101, 100));
        assertFalse(UpdatePolicy.due(100 + UpdatePolicy.INTERVAL - 1, 100));
        assertTrue(UpdatePolicy.due(100 + UpdatePolicy.INTERVAL, 100));
        assertFalse(UpdatePolicy.due(90, 100)); // clock moved backwards
        assertFalse(UpdatePolicy.request(false, 101, 100));
        assertTrue(UpdatePolicy.request(true, 101, 100));
    }
    private JSONObject asset(String name) throws Exception {
        return new JSONObject().put("name", name).put("state", "uploaded").put("size", 123)
                .put("browser_download_url", "https://github.com/" + BuildConfig.UPDATE_REPO + "/releases/download/0.1.0/" + name);
    }
    private JSONObject release() throws Exception {
        return new JSONObject().put("html_url", "https://github.com/" + BuildConfig.UPDATE_REPO + "/releases/tag/0.1.0")
                .put("body", "修复说明").put("assets", new JSONArray().put(asset("fix.apk")));
    }
    private JSONObject meta() throws Exception {
        return new JSONObject().put("versionCode", 6).put("versionName", "1.5.1").put("minSdk", 30)
                .put("apkName", "fix.apk").put("sha256", "a".repeat(64)).put("commit", "b".repeat(40));
    }
    @Test public void sameNameHigherCodeAndReleaseNotes() throws Exception {
        JSONObject data = UpdateChecker.parse(release(), meta(), 30, 5);
        assertEquals(6, data.getInt("versionCode"));
        assertEquals("修复说明", data.getString("notes"));
    }
    @Test public void invalidMetadataAndApk() throws Exception {
        assertThrows(Exception.class, () -> UpdateChecker.parse(release(), meta().put("versionCode", "6"), 30, 5));
        assertThrows(Exception.class, () -> UpdateChecker.parse(release(), meta().put("minSdk", 31), 30, 5));
        assertThrows(Exception.class, () -> UpdateChecker.parse(release(), meta().put("sha256", "bad"), 30, 5));
        assertThrows(Exception.class, () -> UpdateChecker.parse(release(), meta().put("apkName", "missing.apk"), 30, 5));
        JSONObject r = release();
        r.getJSONArray("assets").getJSONObject(0).put("state", "new");
        assertThrows(Exception.class, () -> UpdateChecker.parse(r, meta(), 30, 5));
        JSONObject hash = release();
        hash.getJSONArray("assets").getJSONObject(0).put("digest", "sha256:" + "c".repeat(64));
        assertThrows(Exception.class, () -> UpdateChecker.parse(hash, meta(), 30, 5));
    }
}
