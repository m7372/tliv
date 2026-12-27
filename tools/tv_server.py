#!/usr/bin/env python3
"""الأميري لايف - TV/PWA server (stdlib only).

Serves the same offline UI and the same resolver/proxy API as the Android app.
Includes a pure-Python AES-256-CBC implementation for the O source refresh.

Usage:
  python3 tools/tv_server.py --host 0.0.0.0 --port 8080
  python3 tools/tv_server.py --selftest
"""
import argparse
import base64
import hashlib
import json
import mimetypes
import os
import random
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ASSETS = os.path.join(ROOT, "app", "src", "main", "assets")

DEFAULT_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36"
O_KEY_FALLBACK = "4e5c6d1a8b3fe8137a3b9df26a9c4de195267b8e6f6c0b4e1c3ae1d27f2b4e6f"
O_IV_FALLBACK = "a9c21f8d7e6b4a9db12e4f9d5c1a7b8e"
MAX_PLAYLIST = 8 * 1024 * 1024
MAX_JSON = 2 * 1024 * 1024
SSL_CTX = ssl._create_unverified_context()

CATALOG_LOCK = threading.Lock()
CATALOG = None
IP_LOCK = threading.Lock()
IP_CACHE = {"ip": "", "at": 0.0}
O_LOCK = threading.Lock()
O_CACHE = {}

FORWARD_HEADERS = {"user-agent", "referer", "origin", "cookie", "accept", "accept-language"}
UA_FALLBACKS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Linux; Android 15; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Mobile Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:145.0) Gecko/20100101 Firefox/145.0",
    "okhttp/5.4.0",
    "Lavf/60.16.100",
]


def load_catalog():
    global CATALOG
    if CATALOG is None:
        with CATALOG_LOCK:
            if CATALOG is None:
                p = os.path.join(ASSETS, "catalog.json")
                with open(p, "r", encoding="utf-8") as f:
                    CATALOG = json.load(f)
    return CATALOG


def b64url(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def b64url_decode(text):
    text = (text or "").strip()
    pad = (-len(text)) % 4
    return base64.urlsafe_b64decode((text + "=" * pad).encode("ascii"))


def sha1_hex(text):
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()


def md5_hex(text):
    return hashlib.md5((text or "").encode("utf-8")).hexdigest()


def is_http(url):
    u = (url or "").strip().lower()
    return u.startswith("http://") or u.startswith("https://")


def parse_expires(url):
    m = re.search(r"[?&]expires=(\d+)", url or "")
    try:
        return int(m.group(1)) if m else 0
    except Exception:
        return 0


# ------------------------------------------------------------------ AES-256


def _gmul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _rotl8(x, n):
    return ((x << n) | (x >> (8 - n))) & 0xFF


def _build_sboxes():
    invs = [0] * 256
    for x in range(1, 256):
        r = 1
        base = x
        e = 254
        while e:
            if e & 1:
                r = _gmul(r, base)
            base = _gmul(base, base)
            e >>= 1
        invs[x] = r
    sbox = [0] * 256
    for x in range(256):
        v = invs[x]
        sbox[x] = v ^ _rotl8(v, 1) ^ _rotl8(v, 2) ^ _rotl8(v, 3) ^ _rotl8(v, 4) ^ 0x63
    inv = [0] * 256
    for x in range(256):
        inv[sbox[x]] = x
    return sbox, inv


SBOX, INV_SBOX = _build_sboxes()
RCON = [0] * 16
_r = 1
for _i in range(1, 16):
    RCON[_i] = _r
    _r = _gmul(_r, 2)


def _key_expansion(key):
    nk = len(key) // 4
    if nk not in (4, 6, 8):
        raise ValueError("AES key must be 16/24/32 bytes")
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        temp = w[i - 1][:]
        if i % nk == 0:
            temp = temp[1:] + temp[:1]
            temp = [SBOX[b] for b in temp]
            temp[0] ^= RCON[i // nk]
        elif nk > 6 and i % nk == 4:
            temp = [SBOX[b] for b in temp]
        w.append([w[i - nk][j] ^ temp[j] for j in range(4)])
    rks = []
    for r in range(nr + 1):
        rk = []
        for c in range(4):
            rk.extend(w[4 * r + c])
        rks.append(rk)
    return rks, nr


def _add_rk(s, rk):
    for i in range(16):
        s[i] ^= rk[i]


def _inv_shift_rows(s):
    for r in range(1, 4):
        row = [s[r + 4 * c] for c in range(4)]
        row = row[-r:] + row[:-r]
        for c in range(4):
            s[r + 4 * c] = row[c]


def _inv_sub_bytes(s):
    for i in range(16):
        s[i] = INV_SBOX[s[i]]


def _inv_mix_columns(s):
    for c in range(4):
        i = 4 * c
        a0, a1, a2, a3 = s[i], s[i + 1], s[i + 2], s[i + 3]
        s[i] = _gmul(a0, 14) ^ _gmul(a1, 11) ^ _gmul(a2, 13) ^ _gmul(a3, 9)
        s[i + 1] = _gmul(a0, 9) ^ _gmul(a1, 14) ^ _gmul(a2, 11) ^ _gmul(a3, 13)
        s[i + 2] = _gmul(a0, 13) ^ _gmul(a1, 9) ^ _gmul(a2, 14) ^ _gmul(a3, 11)
        s[i + 3] = _gmul(a0, 11) ^ _gmul(a1, 13) ^ _gmul(a2, 9) ^ _gmul(a3, 14)


def aes_decrypt_block(block, rks, nr):
    s = list(block)
    _add_rk(s, rks[nr])
    for rnd in range(nr - 1, 0, -1):
        _inv_shift_rows(s)
        _inv_sub_bytes(s)
        _add_rk(s, rks[rnd])
        _inv_mix_columns(s)
    _inv_shift_rows(s)
    _inv_sub_bytes(s)
    _add_rk(s, rks[0])
    return bytes(s)


def aes_cbc_decrypt(key, iv, data):
    if len(data) == 0 or len(data) % 16:
        raise ValueError("bad ciphertext length")
    rks, nr = _key_expansion(key)
    prev = iv
    out = bytearray()
    for off in range(0, len(data), 16):
        block = data[off:off + 16]
        dec = aes_decrypt_block(block, rks, nr)
        out.extend(bytes(a ^ b for a, b in zip(dec, prev)))
        prev = block
    pad = out[-1]
    if pad < 1 or pad > 16 or out[-pad:] != bytes([pad]) * pad:
        raise ValueError("bad PKCS7 padding")
    return bytes(out[:-pad])


# --------------------------------------------------------------- upstream


def http_request(url, headers=None, timeout=20, range_header=None, method="GET"):
    h = {}
    if headers:
        for k, v in headers.items():
            if v:
                h[str(k)] = str(v)
    if not any(k.lower() == "user-agent" for k in h):
        h["User-Agent"] = DEFAULT_UA
    if range_header:
        h["Range"] = range_header
    req = urllib.request.Request(url, headers=h, method=method)
    return urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX)


def fetch_with_fallback(url, headers, range_header=None, timeout=20):
    headers = dict(headers or {})
    tries = [headers]
    base_ua = ""
    for k, v in headers.items():
        if k.lower() == "user-agent":
            base_ua = v
            break
    for ua in UA_FALLBACKS:
        if ua == base_ua:
            continue
        hh = dict(headers)
        hh["User-Agent"] = ua
        tries.append(hh)
    last_err = None
    for hh in tries[:5]:
        try:
            return http_request(url, hh, timeout=timeout, range_header=range_header)
        except urllib.error.HTTPError as e:
            last_err = e
            if e.code in (401, 403, 404, 406, 410, 429, 500, 502, 503):
                try:
                    e.close()
                except Exception:
                    pass
                continue
            raise
        except Exception as e:
            last_err = e
            continue
    if last_err is not None:
        raise last_err
    raise RuntimeError("upstream failed")


def fetch_text(url, headers, max_bytes=MAX_JSON, timeout=15):
    resp = fetch_with_fallback(url, headers, timeout=timeout)
    try:
        data = resp.read(max_bytes + 1)
    finally:
        try:
            resp.close()
        except Exception:
            pass
    return data[:max_bytes].decode("utf-8", "replace")


def read_head(resp, n=64):
    head = resp.read(n)
    return head or b""


def looks_like_m3u8(head):
    if not head:
        return False
    try:
        s = head.decode("utf-8", "ignore")
    except Exception:
        return False
    s = s.lstrip("\ufeff \t\r\n")
    return s.startswith("#EXTM3U") or s.startswith("#EXT-X")


def _fix_data_uri(raw):
    try:
        pos = raw.lower().find(";base64,")
        if pos < 0:
            return raw
        outer = base64.b64decode(raw[pos + 8:])
        if not outer.startswith(b"ENC:"):
            return raw
        inner = base64.b64decode(outer[4:])
        if len(inner) not in (16, 24, 32):
            return raw
        return "data:application/octet-stream;base64," + base64.b64encode(inner).decode("ascii")
    except Exception:
        return raw


def rewrite_m3u8(text, base_url, token):
    suffix = "&h=" + urllib.parse.quote(token, safe="")

    def repl_uri(m):
        raw = m.group(1)
        low = raw.lower()
        if not raw or low.startswith("skd:") or low.startswith("blob:"):
            return 'URI="' + raw + '"'
        if low.startswith("data:"):
            return 'URI="' + _fix_data_uri(raw) + '"'
        absolute = urllib.parse.urljoin(base_url, raw)
        if is_http(absolute):
            return 'URI="/proxy?u=' + urllib.parse.quote(absolute, safe="") + suffix + '"'
        return 'URI="' + raw + '"'

    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            out.append(line)
            continue
        if s.startswith("#"):
            if 'URI="' in s:
                out.append(re.sub(r'URI="([^"]*)"', repl_uri, line))
            else:
                out.append(line)
        else:
            absolute = urllib.parse.urljoin(base_url, s)
            if is_http(absolute):
                out.append("/proxy?u=" + urllib.parse.quote(absolute, safe="") + suffix)
            else:
                out.append(line)
    return "\n".join(out) + "\n"


def guess_mime(url):
    p = (url or "").lower().split("?")[0]
    if p.endswith(".mp3"):
        return "audio/mpeg"
    if p.endswith(".mp4") or p.endswith(".m4s"):
        return "video/mp4"
    if p.endswith(".ts"):
        return "video/mp2t"
    if p.endswith(".m3u8"):
        return "application/vnd.apple.mpegurl"
    if p.endswith(".vtt"):
        return "text/vtt"
    if p.endswith(".key"):
        return "application/octet-stream"
    return "application/octet-stream"


# ------------------------------------------------------------ resolution


def get_config():
    return load_catalog().get("config") or {}


def get_option(cat, c, o):
    channels = cat.get("channels") or []
    if c < 0 or c >= len(channels):
        raise ValueError("قناة غير صالحة")
    ch = channels[c]
    opts = ch.get("options") or []
    if not opts:
        raise ValueError("لا يوجد مصدر متاح لهذه القناة حالياً")
    if o < 0 or o >= len(opts):
        raise ValueError("جودة غير صالحة")
    return ch, opts[o], opts


def validate_ip(raw):
    s = (raw or "").strip()
    if len(s) < 3 or len(s) > 64:
        return ""
    for ch in s:
        if ch not in "0123456789abcdefABCDEF.:":
            return ""
    return s


def get_ip(force=False):
    now = time.time()
    with IP_LOCK:
        if not force and IP_CACHE["ip"] and now - IP_CACHE["at"] < 300:
            return IP_CACHE["ip"]
    cfg = get_config()
    ip = ""
    for url in (cfg.get("remoteAddrUrl") or "", cfg.get("ipLookupUrl") or ""):
        if not url:
            continue
        try:
            text = fetch_text(url, {"User-Agent": "Mozilla/5.0", "Accept": "text/plain"}, max_bytes=256, timeout=6)
            ip = validate_ip(text)
            if ip:
                break
        except Exception:
            continue
    if not ip:
        with IP_LOCK:
            cached = IP_CACHE["ip"]
        ip = validate_ip(cached) or validate_ip(cfg.get("ipFallback") or "")
    if ip:
        with IP_LOCK:
            IP_CACHE["ip"] = ip
            IP_CACHE["at"] = now
    return ip


def refresh_o(oid, cat_id):
    cfg = get_config()
    api = cfg.get("oApi") or ""
    if not api:
        return None
    url = api + str(cat_id) if api.endswith("/") else api + "/" + str(cat_id)
    headers = {}
    for k, v in (cfg.get("oHeaders") or {}).items():
        if str(k).lower() == "host":
            continue
        if v:
            headers[str(k)] = str(v)
    if not any(k.lower() == "user-agent" for k in headers):
        headers["User-Agent"] = "Mozilla/5.0 (Android 15; Mobile; rv:145.0) Gecko/145.0 Firefox/145.0"
    headers["Accept"] = "application/json,text/plain,*/*"
    raw = fetch_text(url, headers, max_bytes=MAX_JSON, timeout=15)
    trimmed = (raw or "").strip()
    if not trimmed:
        return None
    if trimmed.startswith("{"):
        plain = trimmed
    else:
        b64 = re.sub(r"\s+", "", trimmed)
        enc = base64.b64decode(b64)
        key_hex = cfg.get("oKeyHex") or O_KEY_FALLBACK
        iv_hex = cfg.get("oIvHex") or O_IV_FALLBACK
        key = bytes.fromhex(key_hex)
        iv = bytes.fromhex(iv_hex)
        plain = aes_cbc_decrypt(key, iv, enc).decode("utf-8", "replace")
    root = json.loads(plain)
    data = root.get("data") if isinstance(root, dict) else None
    if not isinstance(data, dict):
        return None
    items = data.get("items") or []
    source = ""
    agent = ""
    for item in items:
        if not isinstance(item, dict):
            continue
        if str(item.get("id", "")) != str(oid):
            continue
        source = item.get("source") or ""
        agent = item.get("agent") or ""
        if "<F>" in source:
            source = source.split("<F>", 1)[1]
        break
    if not is_http(source):
        return None
    exp = parse_expires(source)
    with O_LOCK:
        O_CACHE[str(oid)] = {"source": source, "agent": agent, "expires": exp}
    return {"source": source, "agent": agent, "expires": exp}


def resolve_option(opt, fresh=False):
    cfg = get_config()
    kind = opt.get("kind") or "direct"
    headers = dict(opt.get("headers") or {})
    urls = []
    expires = 0
    refreshed = False
    if kind == "multi-host":
        ip = get_ip(False)
        path = opt.get("path") or ""
        hosts = cfg.get("streamHosts") or []
        key = cfg.get("streamKey") or ""
        if not ip or not path or not hosts:
            raise ValueError("تعذر تجهيز رابط متعدد المضيفين")
        token = md5_hex(ip + ":" + key)
        sep = "&" if "?" in path else "?"
        for host in hosts:
            if not host:
                continue
            host = host.rstrip("/")
            urls.append(host + path + sep + "token=" + token + "&ip=" + urllib.parse.quote(ip, safe=""))
    elif kind == "cdn-signed":
        ip = get_ip(False) or opt.get("ipFallback") or ""
        base = opt.get("base") or ""
        sid = opt.get("sid") or ""
        key = opt.get("key") or ""
        if not base or not sid or not key or not ip:
            raise ValueError("تعذر تجهيز توقيع CDN")
        now = int(time.time())
        a = now - 1062
        b = now + 9738
        rnd = os.urandom(8).hex()
        sig = sha1_hex(str(sid) + str(ip) + str(a) + str(b) + str(key) + rnd)
        url = "%s/%s/index.m3u8?token=%s-%s-%d-%d&remote=%s" % (
            base.rstrip("/"), sid, sig, rnd, b, a, urllib.parse.quote(ip, safe=""))
        urls.append(url)
    elif kind == "o":
        o = opt.get("o") or {}
        oid = str(o.get("id") or "")
        cat_id = str(o.get("cat") or "")
        now = int(time.time())
        with O_LOCK:
            cached = dict(O_CACHE.get(oid) or {})
        source = cached.get("source") or ""
        agent = cached.get("agent") or ""
        exp = int(cached.get("expires") or 0)
        need = fresh or not source or exp <= 0 or now > exp - 300
        if need:
            try:
                nr = refresh_o(oid, cat_id)
                if nr:
                    source = nr.get("source") or source
                    agent = nr.get("agent") or agent
                    exp = int(nr.get("expires") or exp)
                    refreshed = True
            except Exception:
                pass
        if not source:
            source = o.get("fallback") or ""
        if is_http(source):
            urls.append(source)
        expires = exp
        if agent:
            headers["User-Agent"] = agent
        ref = o.get("referer") or ""
        if ref:
            headers["Referer"] = ref
    else:
        raw_urls = opt.get("urls")
        if isinstance(raw_urls, list):
            for u in raw_urls:
                if is_http(u):
                    urls.append(u)
        else:
            one = opt.get("url") or ""
            if is_http(one):
                urls.append(one)
    if not any(k.lower() == "user-agent" for k in headers):
        headers["User-Agent"] = cfg.get("defaultUA") or DEFAULT_UA
    return {"urls": urls, "headers": headers, "expires": expires, "refreshed": refreshed}


def handle_resolve(query):
    cat = load_catalog()
    try:
        c = int((query.get("c") or ["-1"])[0])
    except Exception:
        c = -1
    try:
        o = int((query.get("o") or ["0"])[0])
    except Exception:
        o = 0
    fresh = (query.get("fresh") or ["0"])[0] == "1"
    try:
        ch, opt, opts = get_option(cat, c, o)
        r = resolve_option(opt, fresh)
        if not r["urls"]:
            raise ValueError("تعذر تجهيز رابط البث")
        headers = r["headers"]
        h = b64url(json.dumps(headers, ensure_ascii=False, separators=(",", ":")))
        return {
            "ok": True,
            "channel": ch.get("name") or "",
            "icon": ch.get("icon") or "",
            "channelIndex": c,
            "optionIndex": o,
            "optionLabel": opt.get("label") or "",
            "quality": int(opt.get("q") or 0),
            "kind": opt.get("kind") or "",
            "source": ch.get("source") or "",
            "urls": r["urls"],
            "headers": headers,
            "h": h,
            "expires": r["expires"],
            "refreshed": r["refreshed"],
        }
    except Exception as e:
        return {"ok": False, "error": str(e) or e.__class__.__name__}


# ---------------------------------------------------------------- handler


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "AmirLiveTV/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Range, Content-Type, Accept, Origin")
        self.send_header("Access-Control-Expose-Headers", "Content-Length, Content-Range, Accept-Ranges, Content-Type")

    def _send_bytes(self, code, body, mime, extra=None, reason=None):
        body = body or b""
        self.send_response(code, reason)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(body)
            except Exception:
                pass

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._send_bytes(code, body, "application/json; charset=utf-8")

    def _error_json(self, code, msg):
        self._json(code, {"ok": False, "error": msg})

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            u = urllib.parse.urlsplit(self.path)
            path = urllib.parse.unquote(u.path or "/")
            query = urllib.parse.parse_qs(u.query or "", keep_blank_values=True)
            if path == "/api/ping":
                return self._json(200, {"ok": True, "app": "amirilive", "version": "1.0", "server": "tv"})
            if path == "/api/catalog":
                try:
                    cat = load_catalog()
                    body = json.dumps(cat, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                    return self._send_bytes(200, body, "application/json; charset=utf-8")
                except Exception as e:
                    return self._error_json(500, str(e))
            if path == "/api/resolve":
                return self._json(200, handle_resolve(query))
            if path == "/proxy":
                return self.proxy(query)
            return self.static(path)
        except BrokenPipeError:
            return
        except Exception as e:
            try:
                if (urllib.parse.urlsplit(self.path).path or "").startswith("/api/"):
                    self._error_json(500, str(e) or e.__class__.__name__)
                else:
                    self._send_bytes(500, ("خطأ: " + str(e)).encode("utf-8"), "text/plain; charset=utf-8")
            except Exception:
                pass

    def static(self, path):
        if path in ("/", ""):
            rel = "index.html"
        else:
            rel = path.lstrip("/")
        rel = os.path.normpath(rel).replace("\\", "/")
        if rel.startswith("..") or rel.startswith("/") or ".." in rel.split("/"):
            return self._send_bytes(404, b"not found", "text/plain", reason="Not Found")
        if rel.startswith("assets/"):
            rel = rel[len("assets/"):]
        full = os.path.join(ASSETS, rel)
        if not os.path.isfile(full):
            return self._send_bytes(404, b"not found", "text/plain", reason="Not Found")
        mime = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if rel.endswith(".webmanifest"):
            mime = "application/manifest+json"
        if rel.endswith(".js"):
            mime = "application/javascript; charset=utf-8"
        elif rel.endswith(".html"):
            mime = "text/html; charset=utf-8"
        elif rel.endswith(".json"):
            mime = "application/json; charset=utf-8"
        with open(full, "rb") as f:
            data = f.read()
        extra = {}
        if rel in ("index.html", "sw.js"):
            extra["Cache-Control"] = "no-cache"
        if rel == "sw.js":
            extra["Service-Worker-Allowed"] = "/"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self._cors()
        self.send_header("Cache-Control", "no-cache")
        for k, v in extra.items():
            if k == "Cache-Control":
                continue
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(data)
            except Exception:
                pass

    def proxy(self, query):
        target = (query.get("u") or [""])[0]
        if not is_http(target):
            return self._send_bytes(400, "رابط غير صالح".encode("utf-8"), "text/plain; charset=utf-8", reason="Bad Request")
        token = (query.get("h") or [""])[0]
        headers = {}
        if token:
            try:
                raw = json.loads(b64url_decode(token).decode("utf-8", "replace"))
                if isinstance(raw, dict):
                    for k, v in raw.items():
                        if str(k).lower() in FORWARD_HEADERS and v:
                            val = str(v).replace("\r", " ").replace("\n", " ").strip()
                            if val:
                                headers[str(k)] = val
            except Exception:
                pass
        if not token:
            ua = (query.get("ua") or [""])[0]
            ref = (query.get("ref") or [""])[0]
            if ua:
                headers["User-Agent"] = ua.replace("\r", " ").replace("\n", " ").strip()
            if ref:
                headers["Referer"] = ref.replace("\r", " ").replace("\n", " ").strip()
            token = b64url(json.dumps(headers, ensure_ascii=False, separators=(",", ":")))
        if not any(k.lower() == "user-agent" for k in headers):
            headers["User-Agent"] = DEFAULT_UA
        headers["Accept"] = "*/*"
        range_header = self.headers.get("Range")
        suffix = "&h=" + urllib.parse.quote(token, safe="")
        try:
            resp = fetch_with_fallback(target, headers, range_header=range_header, timeout=20)
        except urllib.error.HTTPError as e:
            try:
                err_body = e.read(2048)
            except Exception:
                err_body = b""
            try:
                e.close()
            except Exception:
                pass
            code = e.code if e.code else 502
            return self._send_bytes(code, err_body, "text/plain; charset=utf-8", reason=e.reason or "Upstream Error")
        except Exception as e:
            return self._send_bytes(502, str(e).encode("utf-8"), "text/plain; charset=utf-8", reason="Bad Gateway")
        try:
            final_url = resp.geturl()
            ctype = (resp.headers.get("Content-Type") or "").strip()
            low_type = ctype.lower()
            head = read_head(resp, 64)
            hls = ("mpegurl" in low_type) or ("m3u8" in low_type) or (resp.status < 400 and looks_like_m3u8(head))
            if hls:
                rest = resp.read(MAX_PLAYLIST)
                text = (head + rest).decode("utf-8", "replace")
                rewritten = rewrite_m3u8(text, final_url, token)
                body = rewritten.encode("utf-8")
                extra = {"Cache-Control": "no-store"}
                self.send_response(200, "OK")
                self.send_header("Content-Type", "application/vnd.apple.mpegurl; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self._cors()
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if self.command != "HEAD":
                    try:
                        self.wfile.write(body)
                    except Exception:
                        pass
                return
            status = resp.status
            reason = resp.reason or "OK"
            raw_ctype = resp.headers.get("Content-Type") or ""
            mime = raw_ctype or guess_mime(final_url)
            if head:
                if head[0] == 0x47:
                    mime = "video/mp2t"
                elif len(head) >= 8 and head[4:8] == b"ftyp":
                    mime = "video/mp4"
                elif mime.lower().startswith("text/html") or mime.lower().startswith("image/png"):
                    mime = "video/mp2t"
            length = resp.headers.get("Content-Length")
            content_range = resp.headers.get("Content-Range")
            accept_ranges = resp.headers.get("Accept-Ranges") or "bytes"
            self.send_response(status, reason)
            self.send_header("Content-Type", mime)
            if length is not None:
                self.send_header("Content-Length", length)
            if content_range:
                self.send_header("Content-Range", content_range)
            self.send_header("Accept-Ranges", accept_ranges)
            self._cors()
            self.send_header("Cache-Control", "no-store")
            if length is None:
                self.send_header("Connection", "close")
                self.close_connection = True
            self.end_headers()
            if self.command == "HEAD":
                return
            try:
                if head:
                    self.wfile.write(head)
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                try:
                    self.wfile.flush()
                except Exception:
                    pass
            except (BrokenPipeError, ConnectionResetError):
                pass
        finally:
            try:
                resp.close()
            except Exception:
                pass


# ---------------------------------------------------------------- selftest


def selftest():
    key = bytes(range(32))
    ct = bytes.fromhex("8ea2b7ca516745bfeafc49904b496089")
    rks, nr = _key_expansion(key)
    dec = aes_decrypt_block(ct, rks, nr)
    if dec.hex() != "00112233445566778899aabbccddeeff":
        raise SystemExit("AES self-test failed: " + dec.hex())
    cat = load_catalog()
    if not cat.get("channels"):
        raise SystemExit("catalog has no channels")
    m3u8 = "#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI=\"key.bin\"\nseg1.ts\n"
    rw = rewrite_m3u8(m3u8, "https://example.com/live/index.m3u8", "abc")
    if "/proxy?u=" not in rw or "h=abc" not in rw:
        raise SystemExit("m3u8 rewrite self-test failed")
    outer = base64.b64encode(b"ENC:" + base64.b64encode(bytes(range(32)))).decode()
    rw2 = rewrite_m3u8('#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="data:text/plain;base64,' + outer + '",IV=0x00\nseg.ts\n', "https://example.com/index.m3u8", "abc")
    if "data:application/octet-stream;base64," not in rw2 or base64.b64encode(bytes(range(32))).decode() not in rw2:
        raise SystemExit("data key rewrite self-test failed")
    c0 = cat["channels"][0]
    res = resolve_option(c0["options"][0], False)
    if not res["urls"] or "token=" not in res["urls"][0]:
        raise SystemExit("resolver self-test failed")
    print("selftest OK: AES-256, catalog (%d channels), resolver, m3u8 rewrite" % len(cat["channels"]))


def main():
    ap = argparse.ArgumentParser(description="الأميري لايف TV/PWA server")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
        return
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    httpd.daemon_threads = True
    print("الأميري لايف TV server: http://%s:%d/" % (args.host, args.port))
    print("Assets: %s" % ASSETS)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
