package com.stone.pintop;

import org.junit.Test;
import static org.junit.Assert.*;
import java.io.ByteArrayInputStream;
import java.io.InputStream;
import java.net.URL;
import javax.net.ssl.HttpsURLConnection;

public class UpdateNetworkTest {
    static class Connection extends HttpsURLConnection {
        final int status;
        boolean closed;
        Connection(int status) throws Exception { super(new URL("https://example.com")); this.status = status; }
        @Override public int getResponseCode() { return status; }
        @Override public String getHeaderField(String name) { return "http://example.com/insecure"; }
        @Override public InputStream getInputStream() { return new ByteArrayInputStream("{}".getBytes()); }
        @Override public void disconnect() { closed = true; }
        @Override public void connect() { }
        @Override public boolean usingProxy() { return false; }
        @Override public String getCipherSuite() { return "TLS"; }
        @Override public java.security.cert.Certificate[] getLocalCertificates() { return null; }
        @Override public java.security.cert.Certificate[] getServerCertificates() { return null; }
    }
    @Test public void apiErrorsAndCleanup() throws Exception {
        for (int status : new int[]{403, 404, 429, 500}) {
            Connection c = new Connection(status);
            Exception error = assertThrows(Exception.class, () -> UpdateChecker.get("https://example.com", u -> c));
            assertFalse(error.getMessage().isEmpty());
            assertTrue(c.closed);
            assertEquals(10000, c.getConnectTimeout());
            assertEquals(10000, c.getReadTimeout());
        }
    }
    @Test public void networkAndTimeout() {
        assertThrows(java.net.UnknownHostException.class, () -> UpdateChecker.get("https://example.com", u -> {
            throw new java.net.UnknownHostException();
        }));
        assertThrows(java.net.SocketTimeoutException.class, () -> UpdateChecker.get("https://example.com", u -> {
            throw new java.net.SocketTimeoutException();
        }));
    }
    @Test public void httpsRedirectAndSuccess() throws Exception {
        Connection redirect = new Connection(302);
        assertThrows(Exception.class, () -> UpdateChecker.get("https://example.com", u -> redirect));
        assertTrue(redirect.closed);
        Connection success = new Connection(200);
        assertEquals("{}", UpdateChecker.get("https://example.com", u -> success));
        assertTrue(success.closed);
    }
}
