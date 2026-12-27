package com.mh.amirilive;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.FilterInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.SecureRandom;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import javax.crypto.Cipher;
import javax.crypto.spec.IvParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSession;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

public class Engine {
    private static final int MAX_PLAYLIST = 8 * 1024 * 1024;
    private static final int MAX_JSON = 2 * 1024 * 1024;
    private static final int MAX_IP = 256;
    private static final long IP_TTL = 5 * 60 * 1000L;
    private static final Pattern EXPIRES_RE = Pattern.compile("[?&]expires=(\\d+)");

    private static SSLContext trustAllCtx;

    private final Context ctx;
    private final SharedPreferences prefs;
    private JSONObject catalog;
    private String ipCache;
    private long ipCacheAt;

    private static class Upstream {
        HttpURLConnection conn;
        int code;
        String finalUrl;
        String contentType;
        InputStream stream;
    }

    public Engine(Context context) {
        this.ctx = context.getApplicationContext();
        this.prefs = ctx.getSharedPreferences("amirilive", Context.MODE_PRIVATE);
    }

    // ------------------------------------------------------------- assets

    public WebResourceResponse asset(String name, String mime) {
        try {
            InputStream in = ctx.getAssets().open(name);
            Map<String, String> h = new HashMap<>();
            h.put("Access-Control-Allow-Origin", "*");
            h.put("Cache-Control", "no-cache");
            return new WebResourceResponse(mime, null, 200, "OK", h, in);
        } catch (Exception e) {
            return simple(404, "Not Found", "text/plain", "missing asset");
        }
    }

    public WebResourceResponse json(String body) {
        try {
            byte[] b = (body == null ? "{}" : body).getBytes("UTF-8");
            Map<String, String> h = new HashMap<>();
            h.put("Content-Type", "application/json; charset=utf-8");
            h.put("Content-Length", String.valueOf(b.length));
            h.put("Cache-Control", "no-store");
            h.put("Access-Control-Allow-Origin", "*");
            return new WebResourceResponse("application/json", "utf-8", 200, "OK", h, new ByteArrayInputStream(b));
        } catch (Exception e) {
            return simple(500, "Internal Server Error", "application/json", Core.errorJson("خطأ داخلي"));
        }
    }

    public WebResourceResponse simple(int code, String reason, String mime, String body) {
        try {
            byte[] b = body == null ? new byte[0] : body.getBytes("UTF-8");
            Map<String, String> h = new HashMap<>();
            h.put("Content-Type", mime + "; charset=utf-8");
            h.put("Content-Length", String.valueOf(b.length));
            h.put("Access-Control-Allow-Origin", "*");
            h.put("Cache-Control", "no-store");
            return new WebResourceResponse(mime, "utf-8", code, reason, h, new ByteArrayInputStream(b));
        } catch (Exception e) {
            return new WebResourceResponse("text/plain", "utf-8", 500, "Error", new HashMap<String, String>(), new ByteArrayInputStream(new byte[0]));
        }
    }

    // ------------------------------------------------------------ catalog

    private String readAsset(String name, int max) throws Exception {
        InputStream in = ctx.getAssets().open(name);
        try {
            ByteArrayOutputStream bos = new ByteArrayOutputStream();
            byte[] buf = new byte[16384];
            int n;
            int total = 0;
            while ((n = in.read(buf)) > 0) {
                total += n;
                if (total > max) break;
                bos.write(buf, 0, n);
            }
            return new String(bos.toByteArray(), "UTF-8");
        } finally {
            try { in.close(); } catch (Exception ignored) { }
        }
    }

    private JSONObject catalog() throws Exception {
        if (catalog == null) {
            synchronized (this) {
                if (catalog == null) {
                    catalog = new JSONObject(readAsset("catalog.json", 8 * 1024 * 1024));
                }
            }
        }
        return catalog;
    }

    private JSONObject config() throws Exception {
        return catalog().optJSONObject("config");
    }

    // ------------------------------------------------------------- api

    public WebResourceResponse handleApi(String path, Uri u) {
        try {
            if (path.equals("/api/ping")) return json("{\"ok\":true,\"app\":\"amirilive\",\"version\":\"1.0\"}");
            if (path.equals("/api/catalog")) return json(catalog().toString());
            if (path.equals("/api/resolve")) return json(apiResolve(u).toString());
            return json(Core.errorJson("مسار غير معروف"));
        } catch (Exception e) {
            String msg = e.getMessage();
            if (msg == null || msg.isEmpty()) msg = e.getClass().getSimpleName();
            return json(Core.errorJson(msg));
        }
    }

    private JSONObject apiResolve(Uri u) throws Exception {
        int ci = parseInt(u.getQueryParameter("c"), -1);
        int oi = parseInt(u.getQueryParameter("o"), 0);
        boolean fresh = "1".equals(u.getQueryParameter("fresh"));
        JSONObject cat = catalog();
        JSONArray channels = cat.getJSONArray("channels");
        if (ci < 0 || ci >= channels.length()) throw new IOException("قناة غير صالحة");
        JSONObject ch = channels.getJSONObject(ci);
        JSONArray opts = ch.optJSONArray("options");
        if (opts == null || opts.length() == 0) throw new IOException("لا يوجد مصدر متاح لهذه القناة حالياً");
        if (oi < 0 || oi >= opts.length()) throw new IOException("جودة غير صالحة");
        JSONObject opt = opts.getJSONObject(oi);
        JSONObject resolved = resolveOption(opt, fresh);
        JSONArray urls = resolved.getJSONArray("urls");
        if (urls.length() == 0) throw new IOException("تعذر تجهيز رابط البث");
        JSONObject headers = resolved.optJSONObject("headers");
        if (headers == null) headers = new JSONObject();
        JSONObject out = new JSONObject();
        out.put("ok", true);
        out.put("channel", ch.optString("name"));
        out.put("icon", ch.optString("icon"));
        out.put("channelIndex", ci);
        out.put("optionIndex", oi);
        out.put("optionLabel", opt.optString("label"));
        out.put("quality", opt.optInt("q", 0));
        out.put("kind", opt.optString("kind"));
        out.put("source", ch.optString("source"));
        out.put("urls", urls);
        out.put("headers", headers);
        out.put("h", Core.b64Url(headers.toString()));
        out.put("expires", resolved.optLong("expires", 0L));
        out.put("refreshed", resolved.optBoolean("refreshed", false));
        return out;
    }

    private JSONObject resolveOption(JSONObject opt, boolean fresh) throws Exception {
        String kind = opt.optString("kind", "direct");
        JSONObject headers = cloneHeaders(opt.optJSONObject("headers"));
        JSONArray urls = new JSONArray();
        JSONObject out = new JSONObject();
        long expires = 0L;
        boolean refreshed = false;

        if ("multi-host".equals(kind)) {
            String ip = getIp(false);
            String path = opt.optString("path", "");
            JSONObject cfg = config();
            String key = cfg.optString("streamKey", "");
            JSONArray hosts = cfg.optJSONArray("streamHosts");
            if (ip.isEmpty() || path.isEmpty() || hosts == null) throw new IOException("تعذر تجهيز رابط متعدد المضيفين");
            String token = Core.md5Hex(ip + ":" + key);
            String sep = path.contains("?") ? "&" : "?";
            for (int i = 0; i < hosts.length(); i++) {
                String host = hosts.optString(i, "");
                if (host.isEmpty()) continue;
                while (host.endsWith("/")) host = host.substring(0, host.length() - 1);
                urls.put(host + path + sep + "token=" + token + "&ip=" + Core.enc(ip));
            }
        } else if ("cdn-signed".equals(kind)) {
            String ip = getIp(false);
            if (ip.isEmpty()) ip = opt.optString("ipFallback", "");
            String base = opt.optString("base", "");
            String sid = opt.optString("sid", "");
            String key = opt.optString("key", "");
            if (base.isEmpty() || sid.isEmpty() || key.isEmpty() || ip.isEmpty()) {
                throw new IOException("تعذر تجهيز توقيع CDN");
            }
            long now = System.currentTimeMillis() / 1000L;
            long a = now - 1062L;
            long b = now + 9738L;
            String rnd = Core.randomHex(8);
            String sig = Core.sha1Hex(sid + ip + a + b + key + rnd);
            String url = base + "/" + sid + "/index.m3u8?token=" + sig + "-" + rnd + "-" + b + "-" + a + "&remote=" + Core.enc(ip);
            urls.put(url);
        } else if ("o".equals(kind)) {
            JSONObject o = opt.optJSONObject("o");
            if (o != null) {
                String id = o.optString("id", "");
                String cat = o.optString("cat", "");
                String source = prefs.getString("o_src_" + id, "");
                String agent = prefs.getString("o_agent_" + id, "");
                long exp = prefs.getLong("o_exp_" + id, 0L);
                long now = System.currentTimeMillis() / 1000L;
                boolean need = fresh || source.isEmpty() || exp <= 0L || now > exp - 300L;
                if (need) {
                    try {
                        JSONObject nr = refreshO(id, cat);
                        if (nr != null) {
                            source = nr.optString("source", source);
                            agent = nr.optString("agent", agent);
                            exp = nr.optLong("expires", exp);
                            refreshed = true;
                        }
                    } catch (Exception ignored) { }
                }
                if (source.isEmpty()) {
                    source = prefString("o_src_" + id, o.optString("fallback", ""));
                }
                if (!source.isEmpty() && Core.isHttp(source)) urls.put(source);
                expires = exp;
                if (!agent.isEmpty()) headers.put("User-Agent", agent);
                String ref = o.optString("referer", "");
                if (!ref.isEmpty()) headers.put("Referer", ref);
            }
        } else {
            JSONArray rawUrls = opt.optJSONArray("urls");
            if (rawUrls != null) {
                for (int i = 0; i < rawUrls.length(); i++) {
                    String s = rawUrls.optString(i, "");
                    if (Core.isHttp(s)) urls.put(s);
                }
            } else {
                String one = opt.optString("url", "");
                if (Core.isHttp(one)) urls.put(one);
            }
        }

        // keep the primary User-Agent present for every upstream
        if (headers.optString("User-Agent", "").isEmpty()) {
            headers.put("User-Agent", config().optString("defaultUA", Core.DEFAULT_UA));
        }
        out.put("urls", urls);
        out.put("headers", headers);
        out.put("expires", expires);
        out.put("refreshed", refreshed);
        return out;
    }

    private String prefString(String key, String fallback) {
        String v = prefs.getString(key, null);
        if (v != null && !v.isEmpty()) return v;
        return fallback == null ? "" : fallback;
    }

    private JSONObject cloneHeaders(JSONObject src) {
        JSONObject out = new JSONObject();
        if (src == null) return out;
        Iterator<String> it = src.keys();
        while (it.hasNext()) {
            String k = it.next();
            try { out.put(k, src.optString(k, "")); } catch (Exception ignored) { }
        }
        return out;
    }

    // ----------------------------------------------------------- gen / o

    private static String validateIp(String raw) {
        if (raw == null) return "";
        String s = raw.trim();
        if (s.length() < 3 || s.length() > 64) return "";
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            boolean ok = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F') || c == '.' || c == ':';
            if (!ok) return "";
        }
        return s;
    }

    private String getIp(boolean force) throws Exception {
        long now = System.currentTimeMillis();
        if (!force && ipCache != null && now - ipCacheAt < IP_TTL) return ipCache;
        String cached = validateIp(prefs.getString("pub_ip", ""));
        JSONObject cfg = config();
        String first = cfg.optString("remoteAddrUrl", "");
        String second = cfg.optString("ipLookupUrl", "");
        String ip = fetchIp(first);
        if (ip.isEmpty()) ip = fetchIp(second);
        if (ip.isEmpty()) ip = cached;
        if (ip.isEmpty()) ip = validateIp(cfg.optString("ipFallback", ""));
        if (!ip.isEmpty()) {
            ipCache = ip;
            ipCacheAt = now;
            prefs.edit().putString("pub_ip", ip).apply();
        }
        return ip;
    }

    private String fetchIp(String url) {
        if (url == null || url.isEmpty()) return "";
        try {
            Map<String, String> h = new TreeMap<>(String.CASE_INSENSITIVE_ORDER);
            h.put("User-Agent", "Mozilla/5.0");
            h.put("Accept", "text/plain");
            Upstream up = fetch(url, h, null);
            try {
                if (up.code >= 400) return "";
                String text = readAllText(up.stream, MAX_IP);
                return validateIp(text);
            } finally {
                try { up.stream.close(); } catch (Exception ignored) { }
                try { up.conn.disconnect(); } catch (Exception ignored) { }
            }
        } catch (Exception e) {
            return "";
        }
    }

    private static final String O_KEY_FALLBACK = "4e5c6d1a8b3fe8137a3b9df26a9c4de195267b8e6f6c0b4e1c3ae1d27f2b4e6f";
    private static final String O_IV_FALLBACK = "a9c21f8d7e6b4a9db12e4f9d5c1a7b8e";

    private JSONObject refreshO(String id, String cat) throws Exception {
        JSONObject cfg = config();
        String api = cfg.optString("oApi", "");
        if (api.isEmpty()) return null;
        String url = api.endsWith("/") ? api + cat : api + "/" + cat;
        Map<String, String> h = new TreeMap<>(String.CASE_INSENSITIVE_ORDER);
        JSONObject oh = cfg.optJSONObject("oHeaders");
        if (oh != null) {
            Iterator<String> it = oh.keys();
            while (it.hasNext()) {
                String k = it.next();
                if (k.equalsIgnoreCase("Host")) continue;
                h.put(k, oh.optString(k, ""));
            }
        }
        if (!h.containsKey("User-Agent")) h.put("User-Agent", "Mozilla/5.0 (Android 15; Mobile; rv:145.0) Gecko/145.0 Firefox/145.0");
        h.put("Accept", "application/json,text/plain,*/*");
        String raw = httpGetText(url, h, MAX_JSON);
        String trimmed = raw == null ? "" : raw.trim();
        if (trimmed.isEmpty()) return null;
        String plain;
        if (trimmed.startsWith("{")) {
            plain = trimmed;
        } else {
            String b64 = trimmed.replaceAll("\\s+", "");
            byte[] enc = android.util.Base64.decode(b64, android.util.Base64.DEFAULT);
            String keyHex = cfg.optString("oKeyHex", O_KEY_FALLBACK);
            String ivHex = cfg.optString("oIvHex", O_IV_FALLBACK);
            Cipher c = Cipher.getInstance("AES/CBC/PKCS5Padding");
            c.init(Cipher.DECRYPT_MODE,
                    new SecretKeySpec(Core.hexBytes(keyHex), "AES"),
                    new IvParameterSpec(Core.hexBytes(ivHex)));
            plain = new String(c.doFinal(enc), "UTF-8");
        }
        JSONObject root = new JSONObject(plain);
        JSONObject data = root.optJSONObject("data");
        if (data == null) return null;
        JSONArray items = data.optJSONArray("items");
        if (items == null) return null;
        String source = "";
        String agent = "";
        for (int i = 0; i < items.length(); i++) {
            JSONObject item = items.optJSONObject(i);
            if (item == null) continue;
            if (!id.equals(item.optString("id", ""))) continue;
            source = item.optString("source", "");
            agent = item.optString("agent", "");
            if (source.contains("<F>")) source = source.substring(source.indexOf("<F>") + 3);
            break;
        }
        if (!Core.isHttp(source)) return null;
        long exp = parseExpires(source);
        if (!agent.isEmpty()) {
            try { prefs.edit().putString("o_agent_" + id, agent).apply(); } catch (Exception ignored) { }
        }
        try {
            prefs.edit()
                    .putString("o_src_" + id, source)
                    .putLong("o_exp_" + id, exp)
                    .putString("o_agent_" + id, agent)
                    .apply();
        } catch (Exception ignored) { }
        JSONObject out = new JSONObject();
        out.put("source", source);
        out.put("agent", agent);
        out.put("expires", exp);
        return out;
    }

    private static long parseExpires(String url) {
        try {
            Matcher m = EXPIRES_RE.matcher(url == null ? "" : url);
            if (m.find()) return Long.parseLong(m.group(1));
        } catch (Exception ignored) { }
        return 0L;
    }

    // ---------------------------------------------------------- http

    private static synchronized SSLContext trustAll() {
        if (trustAllCtx == null) {
            try {
                TrustManager[] tm = new TrustManager[]{new X509TrustManager() {
                    public void checkClientTrusted(X509Certificate[] chain, String authType) throws CertificateException { }
                    public void checkServerTrusted(X509Certificate[] chain, String authType) throws CertificateException { }
                    public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
                }};
                SSLContext sc = SSLContext.getInstance("TLS");
                sc.init(null, tm, new SecureRandom());
                trustAllCtx = sc;
            } catch (Exception e) {
                trustAllCtx = null;
            }
        }
        return trustAllCtx;
    }

    private static final HostnameVerifier ALLOW_HOSTS = new HostnameVerifier() {
        public boolean verify(String hostname, SSLSession session) { return true; }
    };

    private static String safeHeaderValue(String v) {
        if (v == null) return "";
        return v.replace("\r", " ").replace("\n", " ");
    }

    private static Upstream fetch(String target, Map<String, String> headers, String range) throws Exception {
        String cur = target;
        Exception lastErr = null;
        for (int hop = 0; hop < 7; hop++) {
            HttpURLConnection c = null;
            try {
                c = (HttpURLConnection) new URL(cur).openConnection();
                if (c instanceof HttpsURLConnection) {
                    SSLContext sc = trustAll();
                    if (sc != null) ((HttpsURLConnection) c).setSSLSocketFactory(sc.getSocketFactory());
                    ((HttpsURLConnection) c).setHostnameVerifier(ALLOW_HOSTS);
                }
                c.setInstanceFollowRedirects(false);
                c.setConnectTimeout(12000);
                c.setReadTimeout(25000);
                c.setUseCaches(false);
                if (headers != null) {
                    for (Map.Entry<String, String> e : headers.entrySet()) {
                        String k = e.getKey();
                        if (k == null || e.getValue() == null) continue;
                        if (k.equalsIgnoreCase("Host") || k.equalsIgnoreCase("Content-Length")
                                || k.equalsIgnoreCase("Connection") || k.equalsIgnoreCase("Accept-Encoding")) continue;
                        try { c.setRequestProperty(k, safeHeaderValue(e.getValue())); } catch (Exception ignored) { }
                    }
                }
                c.setRequestProperty("Accept-Encoding", "identity");
                if (range != null && !range.isEmpty()) c.setRequestProperty("Range", range);
                c.setRequestProperty("Connection", "close");
                int code = c.getResponseCode();
                if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                    String loc = c.getHeaderField("Location");
                    if (loc != null && !loc.isEmpty()) {
                        String next = Core.resolve(cur, loc);
                        c.disconnect();
                        cur = next;
                        continue;
                    }
                }
                Upstream up = new Upstream();
                up.conn = c;
                up.code = code;
                up.finalUrl = cur;
                String ct = c.getContentType();
                up.contentType = ct == null ? "" : ct;
                InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
                if (in == null) in = new ByteArrayInputStream(new byte[0]);
                up.stream = in;
                return up;
            } catch (Exception e) {
                lastErr = e;
                if (c != null) {
                    try { c.disconnect(); } catch (Exception ignored) { }
                }
                if (hop >= 1) break;
            }
        }
        throw lastErr == null ? new IOException("فشل الاتصال") : lastErr;
    }

    private static void closeUpstream(Upstream up) {
        if (up == null) return;
        try { if (up.stream != null) up.stream.close(); } catch (Exception ignored) { }
        try { if (up.conn != null) up.conn.disconnect(); } catch (Exception ignored) { }
    }

    private static Upstream fetchWithFallback(String url, Map<String, String> headers, String range) throws Exception {
        Set<String> uas = new LinkedHashSet<>();
        String primary = headers.get("User-Agent");
        if (primary != null && !primary.isEmpty()) uas.add(primary);
        uas.add("okhttp/5.4.0");
        uas.add("Mozilla/5.0");
        uas.add(Core.DEFAULT_UA);
        Upstream lastUp = null;
        Exception lastErr = null;
        for (String ua : uas) {
            Map<String, String> h = new TreeMap<>(String.CASE_INSENSITIVE_ORDER);
            h.putAll(headers);
            h.put("User-Agent", ua);
            try {
                Upstream up = fetch(url, h, range);
                if (up.code < 400) {
                    closeUpstream(lastUp);
                    return up;
                }
                closeUpstream(lastUp);
                lastUp = up;
            } catch (Exception e) {
                lastErr = e;
            }
        }
        if (lastUp != null) return lastUp;
        throw lastErr == null ? new IOException("فشل الاتصال") : lastErr;
    }

    private static String httpGetText(String url, Map<String, String> headers, int max) throws Exception {
        Upstream up = fetch(url, headers, null);
        try {
            if (up.code >= 400) throw new IOException("HTTP " + up.code);
            return readAllText(up.stream, max);
        } finally {
            try { up.stream.close(); } catch (Exception ignored) { }
            try { up.conn.disconnect(); } catch (Exception ignored) { }
        }
    }

    private static boolean looksLikeM3u8(byte[] head, int n) {
        if (n <= 0) return false;
        try {
            String s = new String(head, 0, n, "UTF-8");
            int i = 0;
            while (i < s.length() && (s.charAt(i) == '\uFEFF' || s.charAt(i) == ' ' || s.charAt(i) == '\n'
                    || s.charAt(i) == '\r' || s.charAt(i) == '\t')) i++;
            String rest = s.substring(i);
            return rest.startsWith("#EXTM3U") || rest.startsWith("#EXT-X");
        } catch (Exception e) {
            return false;
        }
    }

    private static int readHead(InputStream in, byte[] buf) throws IOException {
        int total = 0;
        while (total < buf.length) {
            int n = in.read(buf, total, buf.length - total);
            if (n < 0) break;
            total += n;
        }
        return total;
    }

    private static String readAllText(InputStream in, int max) throws IOException {
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        byte[] buf = new byte[16384];
        int n;
        int total = 0;
        while ((n = in.read(buf)) > 0) {
            total += n;
            if (total > max) break;
            bos.write(buf, 0, n);
        }
        return new String(bos.toByteArray(), "UTF-8");
    }

    private static String reason(int code) {
        switch (code) {
            case 200: return "OK";
            case 206: return "Partial Content";
            case 301: return "Moved Permanently";
            case 302: return "Found";
            case 304: return "Not Modified";
            case 400: return "Bad Request";
            case 401: return "Unauthorized";
            case 403: return "Forbidden";
            case 404: return "Not Found";
            case 405: return "Method Not Allowed";
            case 416: return "Range Not Satisfiable";
            case 429: return "Too Many Requests";
            case 500: return "Internal Server Error";
            case 502: return "Bad Gateway";
            case 503: return "Service Unavailable";
            case 504: return "Gateway Timeout";
            default: return "Status " + code;
        }
    }

    private static String guessMime(String url) {
        String p = url == null ? "" : url.toLowerCase(Locale.ROOT);
        int q = p.indexOf('?');
        if (q >= 0) p = p.substring(0, q);
        if (p.endsWith(".mp3")) return "audio/mpeg";
        if (p.endsWith(".mp4")) return "video/mp4";
        if (p.endsWith(".ts")) return "video/mp2t";
        if (p.endsWith(".m4s")) return "video/iso.segment";
        if (p.endsWith(".m3u8")) return "application/vnd.apple.mpegurl";
        if (p.endsWith(".vtt")) return "text/vtt";
        if (p.endsWith(".key")) return "application/octet-stream";
        return "application/octet-stream";
    }

    // --------------------------------------------------------------- proxy

    private static final Set<String> FORWARD_HEADERS = new LinkedHashSet<>();
    static {
        FORWARD_HEADERS.add("user-agent");
        FORWARD_HEADERS.add("referer");
        FORWARD_HEADERS.add("origin");
        FORWARD_HEADERS.add("cookie");
        FORWARD_HEADERS.add("accept");
        FORWARD_HEADERS.add("accept-language");
    }

    private Map<String, String> headersFromToken(String token) {
        Map<String, String> out = new TreeMap<>(String.CASE_INSENSITIVE_ORDER);
        if (token == null || token.isEmpty()) return out;
        try {
            JSONObject h = new JSONObject(Core.b64UrlDecode(token));
            Iterator<String> it = h.keys();
            while (it.hasNext()) {
                String k = it.next();
                String lk = k.toLowerCase(Locale.ROOT);
                if (!FORWARD_HEADERS.contains(lk)) continue;
                String v = safeHeaderValue(h.optString(k, ""));
                if (!v.isEmpty()) out.put(k, v);
            }
        } catch (Exception ignored) { }
        return out;
    }

    public WebResourceResponse handleProxy(WebResourceRequest request, Uri u) {
        String uParam = u.getQueryParameter("u");
        if (!Core.isHttp(uParam)) return simple(400, "Bad Request", "text/plain", "رابط غير صالح");
        String token = u.getQueryParameter("h");
        Map<String, String> headers = headersFromToken(token);
        if (token == null || token.isEmpty()) {
            JSONObject tmp = new JSONObject();
            String ua = u.getQueryParameter("ua");
            String ref = u.getQueryParameter("ref");
            try {
                if (ua != null && !ua.isEmpty()) { headers.put("User-Agent", safeHeaderValue(ua)); tmp.put("User-Agent", safeHeaderValue(ua)); }
                if (ref != null && !ref.isEmpty()) { headers.put("Referer", safeHeaderValue(ref)); tmp.put("Referer", safeHeaderValue(ref)); }
            } catch (Exception ignored) { }
            token = Core.b64Url(tmp.toString());
        }
        if (!headers.containsKey("User-Agent")) headers.put("User-Agent", Core.DEFAULT_UA);
        headers.put("Accept", "*/*");
        String suffix = "&h=" + Core.enc(token);

        String range = null;
        Map<String, String> reqH = request == null ? null : request.getRequestHeaders();
        if (reqH != null) {
            for (Map.Entry<String, String> e : reqH.entrySet()) {
                if (e.getKey() != null && e.getKey().equalsIgnoreCase("range")) { range = e.getValue(); break; }
            }
        }

        Upstream up = null;
        try {
            up = fetchWithFallback(uParam, headers, range);
            String lowType = up.contentType.toLowerCase(Locale.ROOT);
            BufferedInputStream bin = new BufferedInputStream(up.stream, 16384);
            bin.mark(128);
            byte[] head = new byte[64];
            int hn = readHead(bin, head);
            bin.reset();
            boolean hls = up.code < 400 && (lowType.contains("mpegurl") || lowType.contains("m3u8") || looksLikeM3u8(head, hn));

            if (hls) {
                String text = readAllText(bin, MAX_PLAYLIST);
                try { bin.close(); } catch (Exception ignored) { }
                try { up.conn.disconnect(); } catch (Exception ignored) { }
                String rewritten = Core.rewriteM3u8(text, up.finalUrl, suffix);
                byte[] b = rewritten.getBytes("UTF-8");
                Map<String, String> h = new HashMap<>();
                h.put("Content-Type", "application/vnd.apple.mpegurl; charset=utf-8");
                h.put("Content-Length", String.valueOf(b.length));
                h.put("Cache-Control", "no-store");
                h.put("Access-Control-Allow-Origin", "*");
                return new WebResourceResponse("application/vnd.apple.mpegurl", "utf-8", 200, "OK", h, new ByteArrayInputStream(b));
            }

            String mime = up.contentType;
            if (mime == null || mime.isEmpty() || mime.contains(";")) {
                String baseMime = mime == null ? "" : mime;
                int semi = baseMime.indexOf(';');
                if (semi >= 0) baseMime = baseMime.substring(0, semi);
                mime = baseMime.trim();
            }
            if (hn > 0 && (head[0] & 0xFF) == 0x47) {
                mime = "video/mp2t";
            } else if (hn >= 8 && head[4] == 'f' && head[5] == 't' && head[6] == 'y' && head[7] == 'p') {
                mime = "video/mp4";
            } else if (mime.toLowerCase(Locale.ROOT).startsWith("text/html") || mime.toLowerCase(Locale.ROOT).startsWith("image/png")) {
                mime = "video/mp2t";
            } else if (mime.isEmpty() || "application/octet-stream".equalsIgnoreCase(mime)) {
                mime = guessMime(uParam);
            }
            Map<String, String> h = new HashMap<>();
            h.put("Content-Type", mime);
            String len = up.conn.getHeaderField("Content-Length");
            if (len != null) h.put("Content-Length", len);
            String cr = up.conn.getHeaderField("Content-Range");
            if (cr != null) h.put("Content-Range", cr);
            String ar = up.conn.getHeaderField("Accept-Ranges");
            h.put("Accept-Ranges", ar != null ? ar : "bytes");
            String etag = up.conn.getHeaderField("ETag");
            if (etag != null) h.put("ETag", etag);
            String lm = up.conn.getHeaderField("Last-Modified");
            if (lm != null) h.put("Last-Modified", lm);
            h.put("Access-Control-Allow-Origin", "*");
            if (up.code == 200 || up.code == 206) h.put("Cache-Control", "no-store");
            final HttpURLConnection connRef = up.conn;
            InputStream wrapped = new FilterInputStream(bin) {
                public void close() throws IOException {
                    try { super.close(); } catch (Exception ignored) { }
                    try { connRef.disconnect(); } catch (Exception ignored) { }
                }
            };
            return new WebResourceResponse(mime, null, up.code, reason(up.code), h, wrapped);
        } catch (Exception e) {
            closeUpstream(up);
            String msg = e.getMessage();
            if (msg == null) msg = e.getClass().getSimpleName();
            return simple(502, "Bad Gateway", "text/plain", "تعذر الوصول إلى المصدر: " + msg);
        }
    }

    private static int parseInt(String s, int d) {
        if (s == null) return d;
        try { return Integer.parseInt(s.trim()); } catch (Exception e) { return d; }
    }
}
