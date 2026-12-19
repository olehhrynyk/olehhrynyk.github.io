#!/usr/bin/env python3
"""Collect recent posts from the feeds in sources.toml.

Writes <out>/feeds.json (full candidates) and <out>/feeds.txt (one line per
candidate, for triage). Posts already published in an earlier issue are dropped.

  python3 collect_feeds.py --out WORKDIR [--days 7]
  python3 collect_feeds.py --opml feeds.opml      # export the feed list for a reader app
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import timedelta
from pathlib import Path
from xml.sax.saxutils import quoteattr

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import fetch, keyword_regex, load_sources, load_state, norm_url, now, parse_date, strip_html  # noqa: E402


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def child_text(el, *names: str) -> str:
    for c in el:
        if local(c.tag) in names and (c.text or "").strip():
            return c.text
    return ""


def parse_feed(raw: bytes) -> list[dict]:
    raw = re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", raw)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return parse_feed_loose(raw.decode("utf-8", "replace"))
    out = []
    for el in root.iter():
        kind = local(el.tag)
        if kind not in ("item", "entry"):
            continue
        link = ""
        for c in el:
            if local(c.tag) == "link":
                href = c.get("href")
                if href and c.get("rel", "alternate") == "alternate":
                    link = href
                    break
                if not href and (c.text or "").strip():
                    link = c.text.strip()
                    break
        if not link:
            link = child_text(el, "guid", "id").strip()
        out.append({
            "title": strip_html(child_text(el, "title"), 200),
            "url": link,
            "date": child_text(el, "pubdate", "published", "date", "updated", "issued"),
            "summary": strip_html(child_text(el, "description", "summary", "encoded", "content"), 360),
        })
    return out


def parse_feed_loose(text: str) -> list[dict]:
    """Regex fallback for feeds that are not well-formed XML."""
    def tag(block: str, *names: str) -> str:
        for n in names:
            m = re.search(rf"<{n}\b[^>]*>(.*?)</{n}>", block, re.S | re.I)
            if m:
                return re.sub(r"^<!\[CDATA\[|\]\]>$", "", m[1].strip())
        return ""
    out = []
    for block in re.findall(r"<(?:item|entry)\b.*?</(?:item|entry)>", text, re.S | re.I):
        href = re.search(r'<link\b[^>]*href="([^"]+)"', block)
        out.append({
            "title": strip_html(tag(block, "title"), 200),
            "url": href[1] if href else tag(block, "link", "guid", "id"),
            "date": tag(block, "pubDate", "published", "dc:date", "updated"),
            "summary": strip_html(tag(block, "description", "summary", "content:encoded", "content"), 360),
        })
    return out


def collect(days: int, out: Path) -> None:
    src = load_sources()
    published = load_state()["published"]
    match = keyword_regex(src["filter"]["keywords"])
    since = now() - timedelta(days=days)

    def one(feed: dict):
        try:
            try:
                raw = fetch(feed["url"])
            except TimeoutError:
                raw = fetch(feed["url"], timeout=40)
            return feed, parse_feed(raw), None
        except Exception as e:  # noqa: BLE001 - any failure just marks the feed as down
            return feed, [], f"{type(e).__name__}: {str(e)[:80]}"

    items, seen, failed, per_feed = [], set(), [], {}
    with cf.ThreadPoolExecutor(16) as ex:
        for feed, posts, err in ex.map(one, src["feed"]):
            if err:
                failed.append({"name": feed["name"], "url": feed["url"], "error": err})
                continue
            kept = 0
            for p in posts:
                d = parse_date(p["date"])
                if not p["url"].startswith("http") or not d or d < since:
                    continue
                if feed["tier"] == "filtered" and not match.search(f"{p['title']} {p['summary']}"):
                    continue
                key = norm_url(p["url"])
                if key in seen or key in published:
                    continue
                seen.add(key)
                kept += 1
                items.append({
                    "id": "f-" + hashlib.sha1(key.encode()).hexdigest()[:8],
                    "kind": "article",
                    "source": feed["name"],
                    "area": feed["area"],
                    "vendor": feed.get("vendor", False),
                    "title": p["title"],
                    "url": p["url"],
                    "date": d.date().isoformat(),
                    "summary": p["summary"],
                })
            per_feed[feed["name"]] = kept

    items.sort(key=lambda i: (i["area"], i["source"], i["date"]))
    out.mkdir(parents=True, exist_ok=True)
    (out / "feeds.json").write_text(json.dumps({
        "generated": now().isoformat(timespec="seconds"),
        "window_days": days,
        "feeds_total": len(src["feed"]),
        "feeds_failed": failed,
        "per_feed": per_feed,
        "items": items,
    }, indent=1))
    with open(out / "feeds.txt", "w") as f:
        for i in items:
            v = " [vendor]" if i["vendor"] else ""
            f.write(f"{i['id']} | {i['area']} | {i['source']}{v} | {i['date']} | {i['title']}\n")

    print(f"{len(items)} candidates from {len(src['feed']) - len(failed)}/{len(src['feed'])} feeds "
          f"(last {days} days) -> {out / 'feeds.json'}")
    for f in failed:
        print(f"  DOWN  {f['name']}: {f['error']}", file=sys.stderr)


def export_opml(path: Path) -> None:
    src = load_sources()
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<opml version="2.0">',
             "<head><title>Tech Inbox sources</title></head>", "<body>"]
    for area in sorted({f["area"] for f in src["feed"]}):
        lines.append(f"<outline text={quoteattr(area)} title={quoteattr(area)}>")
        for f in (f for f in src["feed"] if f["area"] == area):
            lines.append(f'  <outline type="rss" text={quoteattr(f["name"])} title={quoteattr(f["name"])} xmlUrl={quoteattr(f["url"])}/>')
        lines.append("</outline>")
    lines += ["</body>", "</opml>"]
    path.write_text("\n".join(lines) + "\n")
    print(f"wrote {len(src['feed'])} feeds to {path}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--opml", type=Path)
    a = ap.parse_args()
    if a.opml:
        export_opml(a.opml)
    elif a.out:
        collect(a.days, a.out)
    else:
        ap.error("pass --out WORKDIR or --opml FILE")
