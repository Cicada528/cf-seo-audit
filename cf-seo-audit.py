#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cf-seo-audit —— 网站搜索引擎收录体检

不依赖第三方库，只用标准库。

用法:
  python3 cf-seo-audit.py example.com
  python3 cf-seo-audit.py https://example.com --json
  python3 cf-seo-audit.py example.com --no-bots   # 跳过爬虫可达性测试
"""
import argparse
import gzip
import json
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

UA = {
    "browser": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Googlebot": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
    "Baiduspider": "Mozilla/5.0 (compatible; Baiduspider/2.0; "
                   "+http://www.baidu.com/search/spider.html)",
    "bingbot": "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)",
}

C = {"g": "\033[32m", "y": "\033[33m", "r": "\033[31m", "b": "\033[36m",
     "d": "\033[2m", "0": "\033[0m"}


def color(s, k, on=True):
    return (C[k] + s + C["0"]) if on else s


class Result:
    def __init__(self):
        self.items = []

    def add(self, name, level, detail, weight=1):
        self.items.append({"check": name, "level": level,
                           "detail": detail, "weight": weight})

    def score(self):
        total = sum(i["weight"] for i in self.items)
        if not total:
            return 0
        got = sum(i["weight"] for i in self.items if i["level"] == "ok")
        got += sum(i["weight"] * 0.5 for i in self.items if i["level"] == "warn")
        return round(got / total * 100)

    def counts(self):
        c = {"ok": 0, "warn": 0, "fail": 0, "skip": 0}
        for i in self.items:
            c[i["level"]] = c.get(i["level"], 0) + 1
        return c


def fetch(url, ua=None, timeout=20, want_headers=False):
    req = urllib.request.Request(url, headers={
        "User-Agent": ua or UA["browser"],
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip",
    })
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        raw = r.read(3 * 1024 * 1024)
        dt = time.time() - t0
        hdrs = dict(r.headers)
        if hdrs.get("Content-Encoding", "").lower() == "gzip":
            try:
                raw = gzip.decompress(raw)
            except Exception:
                pass
        info = {"status": r.status, "url": r.geturl(), "headers": hdrs,
                "seconds": dt, "bytes": len(raw), "version": getattr(r, "version", 11)}
        if want_headers:
            return info
        return raw.decode("utf-8", "replace"), info


def head_of_html(html):
    m = re.search(r"<head[^>]*>(.*?)</head>", html, re.S | re.I)
    return m.group(1) if m else html[:8000]


def meta(html, name=None, prop=None):
    head = head_of_html(html)
    if name:
        m = re.search(r'<meta[^>]+name=["\']%s["\'][^>]+content=["\']([^"\']*)' % re.escape(name),
                      head, re.I)
        if m:
            return m.group(1).strip()
        m = re.search(r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+name=["\']%s["\']' % re.escape(name),
                      head, re.I)
        if m:
            return m.group(1).strip()
    if prop:
        m = re.search(r'<meta[^>]+property=["\']%s["\'][^>]+content=["\']([^"\']*)' % re.escape(prop),
                      head, re.I)
        if m:
            return m.group(1).strip()
    return None


def audit(domain, check_bots=True, debug=False):
    res = Result()
    base = domain if domain.startswith(("http://", "https://")) else "https://" + domain
    base = base.rstrip("/")
    host = urllib.parse.urlparse(base).hostname or ""

    # 1. 首页可达性
    try:
        html, info = fetch(base + "/")
        res.add("首页可访问", "ok", "%s %.2fs · %s" % (info["status"], info["seconds"],
                                                    info["headers"].get("Content-Type", "")[:30]), 3)
        ttfb = info["seconds"]
    except Exception as e:
        res.add("首页可访问", "fail", str(e)[:80], 3)
        return res, {"domain": host, "base": base, "ttfb": None}

    hdrs = {k.lower(): v for k, v in info["headers"].items()}

    # 2. 压缩
    enc = hdrs.get("content-encoding", "")
    res.add("压缩", "ok" if enc else "warn",
            ("启用 " + enc) if enc else "未启用 gzip/br/zstd", 2)

    # 3. 缓存
    cc = hdrs.get("cache-control", "")
    res.add("缓存头", "ok" if ("max-age" in cc or "s-maxage" in cc) else "warn",
            cc[:60] or "缺失 Cache-Control", 2)

    # 4. TTFB
    if ttfb is not None:
        if ttfb < 0.8:
            res.add("首字节时间", "ok", "%.2fs" % ttfb, 2)
        elif ttfb < 1.5:
            res.add("首字节时间", "warn", "%.2fs（偏慢，建议 <0.8s）" % ttfb, 2)
        else:
            res.add("首字节时间", "fail", "%.2fs（过慢）" % ttfb, 2)

    # 5. robots.txt
    try:
        txt, ri = fetch(base + "/robots.txt", timeout=15)
        dis = [l for l in txt.splitlines() if l.lower().startswith("disallow") and l.split(":", 1)[1].strip() == "/"]
        if dis:
            res.add("robots.txt", "fail", "存在 Disallow: /，整站被禁止抓取", 3)
        else:
            has_sm = "sitemap" in txt.lower()
            res.add("robots.txt", "ok", "可访问%s" % ("，已声明 sitemap" if has_sm else "，未声明 sitemap"), 2)
    except Exception:
        res.add("robots.txt", "warn", "404 或不可访问（不影响收录，但建议提供）", 1)

    # 6. sitemap
    sm_urls = []
    for cand in ("/sitemap.xml", "/sitemap_index.xml"):
        try:
            raw, si = fetch(base + cand, timeout=15)
            if raw.lstrip().startswith("<?xml"):
                root = ET.fromstring(raw.encode("utf-8", "replace"))
                ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
                sm_urls = [e.text for e in root.findall(".//s:url/s:loc", ns)]
                if not sm_urls:
                    sm_urls = [e.text for e in root.findall(".//{*}url/{*}loc")]
                res.add("sitemap.xml", "ok" if sm_urls else "warn",
                        "%s：%d 条 URL" % (cand, len(sm_urls)) if sm_urls else "%s 无有效 URL" % cand, 3)
                break
        except Exception:
            continue
    else:
        res.add("sitemap.xml", "warn", "未找到 sitemap（建议提供，便于收录）", 2)

    # 7. favicon
    icon_ok = False
    try:
        ic, ii = fetch(base + "/favicon.ico", timeout=15, want_headers=True)
        ct = ii["headers"].get("Content-Type", "")
        size = ii["bytes"]
        if ii["status"] == 200 and ("image" in ct) and size > 100:
            res.add("favicon", "ok", "/favicon.ico %s %.1fKB" % (ct.split(";")[0], size / 1024), 2)
            icon_ok = True
        else:
            res.add("favicon", "warn", "/favicon.ico 返回 %s %s" % (ii["status"], ct[:20]), 1)
    except Exception:
        pass
    head = head_of_html(html)
    link_icon = re.search(r'<link[^>]+rel=["\'](?:shortcut )?icon["\'][^>]*>', head, re.I)
    if link_icon and not icon_ok:
        m = re.search(r'href=["\']([^"\']+)', link_icon.group(0), re.I)
        href = m.group(1) if m else ""
        warn = ""
        if href.lower().endswith((".webp", ".svg")) and 'type="image/webp"' not in link_icon.group(0):
            warn = "（声明为 WebP，部分搜索爬虫不识别，建议 PNG/ICO）"
        res.add("favicon 声明", "warn" if warn else "ok", href[:60] + warn, 1)
    elif not icon_ok and not link_icon:
        res.add("favicon", "warn", "既没有 /favicon.ico 也没有 <link rel=icon>", 2)

    # 8. title
    m = re.search(r"<title[^>]*>(.*?)</title>", head, re.S | re.I)
    title = (m.group(1).strip() if m else "")
    if not title:
        res.add("title", "fail", "缺失", 3)
    elif len(title) > 60:
        res.add("title", "warn", "过长 %d 字，搜索结果会被截断" % len(title), 2)
    else:
        res.add("title", "ok", "%s（%d 字）" % (title[:40], len(title)), 2)

    # 9. description
    desc = meta(html, name="description") or ""
    if not desc:
        res.add("meta description", "fail", "缺失，搜索结果无摘要可用", 3)
    elif len(desc) < 30:
        res.add("meta description", "warn", "过短（%d 字）：%s" % (len(desc), desc[:30]), 2)
    else:
        res.add("meta description", "ok", "%d 字" % len(desc), 2)

    # 10. canonical
    can = re.search(r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)', head, re.I)
    res.add("canonical", "ok" if can else "warn",
            can.group(1)[:60] if can else "缺失（多域名/参数时可能重复收录）", 2)

    # 11. OG
    ogs = re.findall(r'<meta[^>]+property=["\']og:([a-z:]+)["\']', head, re.I)
    res.add("Open Graph", "ok" if len(set(ogs)) >= 3 else "warn",
            "%d 项：%s" % (len(set(ogs)), ",".join(sorted(set(ogs)))[:60]) if ogs else "缺失，分享无卡片", 1)

    # 12. JSON-LD
    ld = re.search(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', head, re.S | re.I)
    if ld:
        try:
            data = json.loads(ld.group(1))
            t = data.get("@type") if isinstance(data, dict) else "?"
            res.add("结构化数据", "ok", "JSON-LD @type=%s" % t, 2)
        except Exception:
            res.add("结构化数据", "warn", "JSON-LD 解析失败（格式错误）", 1)
    else:
        res.add("结构化数据", "warn", "无 JSON-LD（可提升搜索结果展现）", 1)

    # 13. viewport
    vp = meta(html, name="viewport") or ""
    if not vp:
        res.add("viewport", "fail", "缺失，手机端会按桌面宽度渲染", 3)
    elif re.search(r"width\s*=\s*\d+", vp) and "device-width" not in vp:
        w = re.search(r"width\s*=\s*(\d+)", vp).group(1)
        res.add("viewport", "fail", "写死 width=%s，手机端会被缩放，媒体查询失效" % w, 3)
    else:
        res.add("viewport", "ok", vp[:50], 2)

    # 14. lang
    lang = re.search(r"<html[^>]+lang=[\"']([^\"']+)", html, re.I)
    res.add("html lang", "ok" if lang else "warn", lang.group(1) if lang else "缺失", 1)

    # 15. h1
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S | re.I)
    if h1 and re.sub(r"<[^>]+>", "", h1.group(1)).strip():
        res.add("h1", "ok", re.sub(r"<[^>]+>", "", h1.group(1)).strip()[:30], 1)
    elif "client" in html[:200].lower():
        res.add("h1", "skip", "首页为客户端渲染，静态 HTML 中无 h1", 1)
    else:
        res.add("h1", "warn", "静态 HTML 中无 h1", 1)

    # 16. 爬虫可达性
    if check_bots:
        for name in ("Googlebot", "Baiduspider", "bingbot"):
            try:
                _, bi = fetch(base + "/", ua=UA[name], timeout=20)
                if bi["status"] == 200:
                    res.add("%s 抓取" % name, "ok", "200", 3)
                else:
                    res.add("%s 抓取" % name, "fail",
                            "%s（可能被人机验证/WAF 拦截）" % bi["status"], 3)
            except urllib.error.HTTPError as e:
                res.add("%s 抓取" % name, "fail",
                        "%s（被拦截：多数收录失败都出在这里）" % e.code, 3)
            except Exception as e:
                res.add("%s 抓取" % name, "fail", str(e)[:60], 3)

    # 17. sitemap 抽样
    if sm_urls:
        sample = sm_urls[:3]
        fails = []
        for u in sample:
            try:
                _, si = fetch(u, timeout=15)
                if si["status"] >= 400:
                    fails.append("%s→%s" % (u[:30], si["status"]))
            except Exception as e:
                fails.append(u[:20] + "→" + str(e)[:20])
        res.add("sitemap 抽样", "ok" if not fails else "warn",
                "抽样 %d 条均正常" % len(sample) if not fails else "异常：" + "; ".join(fails[:2]), 2)

    # 18. 内页 SSR 检查（SPA 站最常翻车的地方）
    if sm_urls:
        inner = next((u for u in sm_urls if u.rstrip("/") != base.rstrip("/")), None)
        if inner:
            try:
                ihtml, ii = fetch(inner, timeout=20)
                ih1 = re.search(r"<h1[^>]*>(.*?)</h1>", ihtml, re.S | re.I)
                ih1_text = re.sub(r"<[^>]+>", "", ih1.group(1)).strip() if ih1 else ""
                ititle = re.search(r"<title[^>]*>(.*?)</title>", ihtml, re.S | re.I)
                ititle = ititle.group(1).strip() if ititle else ""
                text_len = len(re.sub(r"<[^>]+>", " ", ihtml))
                ok_html = bool(ih1_text) and text_len > 400 and ititle and ititle != title
                res.add("内页 SSR", "ok" if ok_html else "fail",
                        ("%s → h1=%s，正文 %d 字符" % (inner[:44], ih1_text[:16], text_len))
                        if ok_html else
                        ("%s 的 HTML 里没有独立标题/正文，内容是 JS 渲染的，搜索引擎抓不到" % inner[:44]), 3)
            except Exception as e:
                res.add("内页 SSR", "warn", "抽样内页失败：%s" % str(e)[:50], 2)

    return res, {"domain": host, "base": base, "ttfb": ttfb, "sitemap": len(sm_urls)}


def render(res, meta_info, use_color=True):
    icon = {"ok": "[OK]", "warn": "[!!]", "fail": "[XX]", "skip": "[--]"}
    col = {"ok": "g", "warn": "y", "fail": "r", "skip": "d"}
    print()
    print(color("站点体检  " + meta_info["base"], "b", use_color))
    print("─" * 62)
    for it in res.items:
        tag = color(icon[it["level"]], col[it["level"]], use_color)
        print("%s %-16s %s" % (tag, it["check"], it["detail"]))
    c = res.counts()
    s = res.score()
    print("─" * 62)
    k = "g" if s >= 85 else "y" if s >= 60 else "r"
    print(color("得分 %d/100" % s, k, use_color),
          color("通过 %d · 警告 %d · 失败 %d" % (c["ok"], c["warn"], c["fail"]), "d", use_color))
    fails = [i for i in res.items if i["level"] == "fail"]
    if fails:
        print()
        print("需要优先处理：")
        for i in fails:
            print("  · %s：%s" % (i["check"], i["detail"]))
    print()


def main():
    ap = argparse.ArgumentParser(description="网站搜索引擎收录体检")
    ap.add_argument("domain", help="域名或完整 URL")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--no-bots", action="store_true", help="跳过爬虫可达性测试")
    ap.add_argument("--no-color", action="store_true", help="关闭颜色")
    args = ap.parse_args()

    res, meta = audit(args.domain, check_bots=not args.no_bots)
    if args.json:
        print(json.dumps({"domain": meta["domain"], "score": res.score(),
                          "counts": res.counts(), "checks": res.items},
                         ensure_ascii=False, indent=2))
    else:
        render(res, meta, use_color=not args.no_color and sys.stdout.isatty())
    return 0 if res.score() >= 60 else 1


if __name__ == "__main__":
    sys.exit(main())
