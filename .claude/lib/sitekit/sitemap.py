"""One sitemap for the whole site: homepage, Tech Inbox issues and Skill Shelf.

Every renderer calls write(), so no renderer can drop another's pages.
"""
from __future__ import annotations

import json
import re
from datetime import date

from .common import ROOT, SITE

ISSUE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.json$")


def write() -> None:
    path = ROOT / "sitemap.xml"
    old = path.read_text() if path.exists() else ""
    m = re.search(rf"<loc>{re.escape(SITE)}/</loc>\s*<lastmod>([^<]+)</lastmod>", old)
    urls = [(f"{SITE}/", m[1] if m else date.today().isoformat())]

    inbox = sorted(ISSUE.match(p.name)[1] for p in (ROOT / "tech-inbox" / "data").glob("*.json") if ISSUE.match(p.name)) \
        if (ROOT / "tech-inbox" / "data").exists() else []
    if inbox:
        urls.append((f"{SITE}/tech-inbox/", inbox[-1]))
        urls += [(f"{SITE}/tech-inbox/{d}.html", d) for d in reversed(inbox)]

    shelf = ROOT / "skill-shelf" / "data" / "shelf.json"
    if shelf.exists():
        urls.append((f"{SITE}/skill-shelf/", json.loads(shelf.read_text())["updated"]))

    body = "".join(f"  <url>\n    <loc>{u}</loc>\n    <lastmod>{d}</lastmod>\n  </url>\n" for u, d in urls)
    path.write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{body}</urlset>\n')
