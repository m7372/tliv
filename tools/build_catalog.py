#!/usr/bin/env python3
"""Build the compact catalog consumed by the Amir Live app from the ExoTV extraction."""
import argparse
import copy
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_SRC = os.path.join(ROOT, "data", "exotv_extraction.json")
DEFAULT_OUT = os.path.join(ROOT, "app", "src", "main", "assets", "catalog.json")

QUALITY_RE = re.compile(r"(?<!\d)(\d{3,4})(?!\d)")


def quality_from_name(name):
    s = (name or "").upper()
    if "4K" in s or "UHD" in s:
        return 2160
    m = QUALITY_RE.search(s)
    if m:
        n = int(m.group(1))
        if 144 <= n <= 4320:
            return n
    if "FHD" in s:
        return 1080
    if "HD" in s:
        return 720
    if "SD" in s:
        return 480
    if "LQ" in s:
        return 360
    return 0


def label_from_name(name):
    s = (name or "").strip()
    if not s:
        return "أساسي"
    low = s.lower()
    if re.fullmatch(r"\d+", s) or low in ("live", "live 1", "live 2", "live local", "live 1 local"):
        return "أساسي"
    return s


def clean_headers(headers):
    canonical = {
        "user-agent": "User-Agent",
        "referer": "Referer",
        "origin": "Origin",
        "cookie": "Cookie",
        "accept": "Accept",
        "accept-language": "Accept-Language",
        "id": "id",
    }
    out = {}
    for k, v in (headers or {}).items():
        if v is None:
            continue
        lk = str(k).strip().lower()
        if lk not in canonical:
            continue
        val = str(v).replace("\r", " ").replace("\n", " ").strip()
        if val:
            out[canonical[lk]] = val
    return out


def normalize_backup_name(name, index):
    s = (name or "").strip()
    if not s:
        return "احتياطي %d" % (index + 1)
    return s.replace("Backup", "احتياطي")


def gen_options(res):
    raw = res.get("options") or []
    out = []
    for i, o in enumerate(raw):
        kind = o.get("kind")
        name = o.get("server_name") or ""
        q = quality_from_name(name)
        headers = clean_headers(o.get("app_headers") or o.get("headers") or {})
        option = {
            "kind": kind or "direct",
            "label": label_from_name(name),
            "q": q,
            "verified": bool(o.get("verified")),
            "headers": headers,
        }
        if kind == "multi-host":
            src = (o.get("source_url") or "").strip()
            if src.startswith("stream="):
                src = src[len("stream="):]
            if not src:
                urls = o.get("urls") or []
                if urls:
                    from urllib.parse import urlsplit
                    u = urlsplit(urls[0])
                    src = u.path + (("?" + u.query) if u.query else "")
            if not src:
                continue
            if not src.startswith("/"):
                src = "/" + src
            option["path"] = src
        elif kind == "cdn-signed":
            sign = o.get("signing") or {}
            base = sign.get("base") or ""
            sid = sign.get("id") or ""
            key = sign.get("key") or ""
            if not base or not sid or not key:
                urls = o.get("urls") or []
                if not urls:
                    continue
                option["kind"] = "direct"
                option["urls"] = urls
            else:
                option["base"] = base.rstrip("/")
                option["sid"] = str(sid)
                option["key"] = str(key)
                option["ipFallback"] = sign.get("ip") or ""
        else:
            urls = o.get("urls") or ([o.get("url")] if o.get("url") else [])
            urls = [u for u in urls if u]
            if not urls:
                continue
            option["kind"] = "direct"
            option["urls"] = urls
        option["_src"] = i
        out.append(option)
    out.sort(key=lambda x: (x["q"] if x["q"] else 100000, x["_src"]))
    for o in out:
        o.pop("_src", None)
    return out


def backup_options(res):
    out = []
    for i, b in enumerate(res.get("backups") or []):
        url = b.get("url")
        if not url:
            continue
        out.append({
            "kind": "direct",
            "label": normalize_backup_name(b.get("name"), i),
            "q": 0,
            "urls": [url],
            "headers": clean_headers(b.get("headers") or {}),
            "verified": bool(b.get("verified")),
        })
    out.sort(key=lambda x: 0 if x.get("verified") else 1)
    return out


def selected_options(res):
    out = []
    sel = res.get("selected") or {}
    urls = sel.get("urls") or ([sel.get("url")] if sel.get("url") else [])
    urls = [u for u in urls if u]
    if urls:
        out.append({
            "kind": "direct",
            "label": "أساسي",
            "q": 0,
            "urls": urls,
            "headers": clean_headers(sel.get("headers") or {}),
            "verified": bool(sel.get("verified")),
        })
    return out


def source_kind(ch, res):
    rk = res.get("kind") or ""
    if rk.startswith("ytv-"):
        return "ytv"
    if rk in ("gen", "backup", "o"):
        return rk
    return ch.get("resolver_kind_calculated") or "none"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=DEFAULT_SRC)
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args()

    with open(args.src, "r", encoding="utf-8") as f:
        data = json.load(f)

    cfg = data.get("app_config") or {}
    secrets = data.get("secrets") or {}
    meta = data.get("meta") or {}

    categories = []
    channels = []
    gen_map = {}
    pending_ytv = []

    for ci, cat in enumerate(data.get("categories") or []):
        title = cat.get("title") or ("تصنيف %d" % (ci + 1))
        categories.append({"id": "cat%d" % ci, "name": title, "count": 0})
        for ch in cat.get("channels") or []:
            idx = len(channels)
            res = ch.get("resolution") or {}
            rk = res.get("kind") or ""
            entry = {
                "id": "ch%03d" % idx,
                "cid": str(ch.get("id") if ch.get("id") is not None else ""),
                "cat": ci,
                "name": ch.get("name") or "قناة",
                "icon": ch.get("icon") or "",
                "source": source_kind(ch, res),
                "status": "unavailable",
                "options": [],
            }
            if ch.get("reason"):
                entry["reason"] = ch.get("reason")

            if rk == "gen":
                options = gen_options(res)
                entry["options"] = options
                entry["gen"] = {
                    "id_gen": str(ch.get("id_gen") if ch.get("id_gen") is not None else ""),
                    "parent": str(ch.get("parent") if ch.get("parent") is not None else ""),
                    "server": ch.get("server"),
                    "x_cat_info": ch.get("x_cat_info") or "",
                }
                if options:
                    entry["status"] = "ok"
                if entry["gen"]["id_gen"] and entry["gen"]["parent"]:
                    gen_map[(entry["gen"]["id_gen"], entry["gen"]["parent"])] = idx
            elif rk == "backup":
                options = backup_options(res)
                entry["options"] = options
                if options:
                    entry["status"] = "ok"
            elif rk == "ytv->gen_alias":
                pending_ytv.append((idx, res))
                entry["status"] = "ok"
                entry["source"] = "ytv"
            elif rk == "o":
                item = res.get("item") or {}
                sel = res.get("selected") or {}
                source = item.get("source") or ""
                if "<F>" in source:
                    source = source.split("<F>", 1)[1]
                if not source:
                    urls = sel.get("urls") or []
                    source = urls[0] if urls else ""
                headers = clean_headers(sel.get("headers") or {})
                if not headers.get("User-Agent") and item.get("agent"):
                    headers["User-Agent"] = item.get("agent")
                if not headers.get("Referer"):
                    headers["Referer"] = "https://www2.maziika.shop/"
                option = {
                    "kind": "o",
                    "label": "مصدر O",
                    "q": 0,
                    "verified": bool(sel.get("verified")),
                    "headers": headers,
                    "urls": [source] if source else [],
                    "o": {
                        "id": str(ch.get("id_o")),
                        "cat": str(ch.get("cat_o")),
                        "fallback": source,
                        "referer": headers.get("Referer", "https://www2.maziika.shop/"),
                        "agent": headers.get("User-Agent", ""),
                    },
                }
                if source:
                    entry["options"] = [option]
                    entry["status"] = "ok"
            elif rk == "ytv":
                entry["options"] = []
                entry["status"] = "unavailable"
            else:
                entry["options"] = selected_options(res)
                if entry["options"]:
                    entry["status"] = "ok"

            channels.append(entry)
            categories[ci]["count"] += 1

    for idx, res in pending_ytv:
        entry = channels[idx]
        mapped = res.get("mapped_to") or {}
        key = (str(mapped.get("id_gen") or ""), str(mapped.get("parent") or ""))
        target_idx = gen_map.get(key)
        if target_idx is not None and channels[target_idx].get("options"):
            entry["options"] = copy.deepcopy(channels[target_idx]["options"])
            entry["aliasOf"] = target_idx
            entry["status"] = "ok"
        else:
            options = selected_options(res)
            entry["options"] = options
            entry["status"] = "ok" if options else "unavailable"
            if not options and res.get("reason"):
                entry["reason"] = res.get("reason")

    stats = {
        "categories": len(categories),
        "channels": len(channels),
        "withSource": sum(1 for c in channels if c.get("options")),
        "unavailable": sum(1 for c in channels if not c.get("options")),
    }
    by_source = {}
    for c in channels:
        k = c.get("source") or "none"
        by_source[k] = by_source.get(k, 0) + 1
    stats["bySource"] = by_source

    o_headers = clean_headers((cfg.get("ostapihd") or {}).get("headers") or {})
    if not o_headers.get("User-Agent"):
        o_headers["User-Agent"] = (
            "Mozilla/5.0 (Android 15; Mobile; rv:145.0) Gecko/145.0 Firefox/145.0"
        )

    catalog = {
        "schema": 1,
        "name": "الأميري لايف",
        "version": "1.0",
        "generatedAt": meta.get("generated_at_iso") or "",
        "source": "com.exotv.net " + str(meta.get("source_apk_version") or ""),
        "stats": stats,
        "categories": categories,
        "channels": channels,
        "config": {
            "streamKey": secrets.get("stream_key") or "",
            "streamHosts": secrets.get("stream_hosts") or [],
            "remoteAddrUrl": secrets.get("remote_addr_url") or "https://g1.notnowplz.workers.dev/",
            "ipLookupUrl": cfg.get("ipLookupUrl") or "https://api.ipify.org/",
            "ipFallback": meta.get("public_ip_used_for_signing") or "",
            "oApi": cfg.get("ostapi") or "",
            "oHeaders": o_headers,
            "oKeyHex": ((data.get("gen_api_keys") or {}).get("ostv_response_aes") or {}).get("key_hex")
            or "4e5c6d1a8b3fe8137a3b9df26a9c4de195267b8e6f6c0b4e1c3ae1d27f2b4e6f",
            "oIvHex": ((data.get("gen_api_keys") or {}).get("ostv_response_aes") or {}).get("iv_hex")
            or "a9c21f8d7e6b4a9db12e4f9d5c1a7b8e",
            "oReferer": "https://www2.maziika.shop/",
            "defaultUA": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36",
            "package": "com.mh.amirilive",
            "minSdk": 23,
        },
    }

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(catalog, f, ensure_ascii=False, separators=(",", ":"))
    size = os.path.getsize(args.out)
    print("wrote %s (%d bytes)" % (args.out, size))
    print("categories=%d channels=%d withSource=%d unavailable=%d" % (
        stats["categories"], stats["channels"], stats["withSource"], stats["unavailable"]))
    print("bySource=%s" % json.dumps(by_source, ensure_ascii=False))


if __name__ == "__main__":
    main()
