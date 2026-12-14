package com.stone.pintop;

final class UpdatePolicy {
    static final long INTERVAL = 24 * 60 * 60 * 1000L;
    static boolean due(long now, long last) {
        return last == 0 || now >= last && now - last >= INTERVAL;
    }
    static boolean request(boolean manual, long now, long last) {
        return manual || due(now, last);
    }
    static boolean offer(int remote, int local, int skipped, boolean manual) {
        return remote > local && (manual || remote != skipped);
    }
}
