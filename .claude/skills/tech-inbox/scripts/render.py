#!/usr/bin/env python3
"""Render the Tech Inbox pages from issue JSON.

  python3 render.py                       # validate every issue, then write all pages
  python3 render.py --mark-published DATE  # after approval: record DATE's links so they never repeat

Reads   tech-inbox/data/YYYY-MM-DD.json   (one file per issue)
Writes  tech-inbox/index.html             latest issue + archive
        tech-inbox/YYYY-MM-DD.html        one permanent page per issue
        tech-inbox/feed.xml               Atom feed, one entry per issue
        sitemap.xml                       via sitekit.sitemap (homepage + inbox + Skill Shelf)

Every string from the JSON is HTML-escaped and every link must be http(s), so text
scraped from READMEs or feeds cannot inject markup into the site.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, INBOX, ROOT, SITE, load_state, norm_url, save_state  # noqa: E402
from sitekit import sitemap  # noqa: E402

CATEGORIES = {
    "ai-engineering": "AI engineering",
    "ai-sdlc": "AI SDLC",
    "models-research": "Models & research",
    "data-engineering": "Data engineering",
    "data-architecture": "Data architecture",
    "document-ai": "Document AI",
    "aiops": "AIOps",
}
KINDS = {"repo": "repo", "article": "article", "paper": "paper", "release": "release"}
VERDICTS = {
    "try": "worth a spike now",
    "assess": "evaluate against your context",
    "watch": "promising, not ready yet",
    "read": "the ideas are the value",
}
ISSUE_FILE = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")
INBOX_URL = f"{SITE}/tech-inbox/"


# ------------------------------------------------------------------ validation
class Invalid(Exception):
    pass


def need(cond: bool, msg: str) -> None:
    if not cond:
        raise Invalid(msg)


def text(v, field: str, limit: int, required: bool = True) -> str:
    if v in (None, "") and not required:
        return ""
    need(isinstance(v, str) and v.strip() != "", f"{field}: required text")
    need(len(v) <= limit, f"{field}: {len(v)} chars, limit {limit}")
    return v.strip()


def url(v, field: str) -> str:
    need(isinstance(v, str) and re.match(r"^https?://[^\s\"'<>]+$", v or ""), f"{field}: must be an http(s) URL")
    return v


def validate(issue: dict, name: str) -> dict:
    try:
        d = issue["date"]
        need(f"{d}.json" == name, f"date {d} does not match file name")
        date.fromisoformat(d)
        win = issue["window"]
        date.fromisoformat(win["from"]), date.fromisoformat(win["to"])
        text(issue.get("take"), "take", 600)
        stats = issue["stats"]
        for k in ("feeds", "articles", "repos", "web", "shortlisted", "comparisons"):
            need(isinstance(stats.get(k), int), f"stats.{k}: integer required")
        panel = issue["panel"]
        need(isinstance(panel.get("advocates"), list) and len(panel["advocates"]) >= 2, "panel.advocates: two or more model names")
        for k, name in enumerate(panel["advocates"]):
            text(name, f"panel.advocates[{k}]", 40)
        text(panel.get("judge"), "panel.judge", 40)
        items = issue["items"]
        need(isinstance(items, list) and 1 <= len(items) <= 5, "items: 1 to 5 entries")
        for n, it in enumerate(items, 1):
            f = f"items[{n}]"
            need(it.get("kind") in KINDS, f"{f}.kind: one of {list(KINDS)}")
            need(it.get("category") in CATEGORIES, f"{f}.category: one of {list(CATEGORIES)}")
            need(it.get("verdict") in VERDICTS, f"{f}.verdict: one of {list(VERDICTS)}")
            text(it.get("title"), f"{f}.title", 120)
            url(it.get("url"), f"{f}.url")
            text(it.get("source"), f"{f}.source", 80)
            text(it.get("what"), f"{f}.what", 420)
            text(it.get("why"), f"{f}.why", 420)
            text(it.get("use_when"), f"{f}.use_when", 300)
            text(it.get("watch_out"), f"{f}.watch_out", 300, required=False)
            sig = it.get("signals", [])
            need(isinstance(sig, list) and len(sig) <= 5 and all(isinstance(s, str) and len(s) <= 40 for s in sig),
                 f"{f}.signals: up to 5 short strings")
            for k, link in enumerate(it.get("also", [])):
                text(link.get("label"), f"{f}.also[{k}].label", 60)
                url(link.get("url"), f"{f}.also[{k}].url")
    except (KeyError, TypeError, ValueError) as e:
        raise Invalid(f"missing or malformed field: {e}") from e
    return issue


def load_issues() -> list[dict]:
    issues, errors = [], []
    for p in sorted(DATA.glob("*.json")):
        if not ISSUE_FILE.match(p.name):
            continue
        try:
            issues.append(validate(json.loads(p.read_text()), p.name))
        except (Invalid, json.JSONDecodeError) as e:
            errors.append(f"{p.name}: {e}")
    if errors:
        sys.exit("invalid issue data:\n  " + "\n  ".join(errors))
    for n, issue in enumerate(issues, 1):
        issue["number"] = n
    return issues


# ------------------------------------------------------------------ helpers
def e(s) -> str:
    return escape(str(s), quote=True)


def nice(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{x.day} {x.strftime('%b %Y')}"


def span(win: dict) -> str:
    a, b = date.fromisoformat(win["from"]), date.fromisoformat(win["to"])
    left = f"{a.day} {a.strftime('%b')}" if a.year == b.year else nice(win["from"])
    return f"{left} – {b.day} {b.strftime('%b %Y')}"


def issue_url(issue: dict) -> str:
    return f"{SITE}/tech-inbox/{issue['date']}.html"


def summary_line(issue: dict) -> str:
    return " · ".join(it["title"] for it in issue["items"])


# ------------------------------------------------------------------ page template
from sitekit.page import CSS  # noqa: E402  shared stylesheet


def head(title: str, desc: str, canonical: str, ld: dict, published: str | None) -> str:
    og_type = "article" if published else "website"
    ld_json = json.dumps(ld, indent=1, ensure_ascii=False).replace("</", "<\\/")   # no backslash inside the f-string (Python 3.11)
    extra = f'<meta property="article:published_time" content="{e(published)}" />\n' if published else ""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}" />
<meta name="author" content="Oleh Hrynyk" />
<meta name="robots" content="index, follow, max-image-preview:large" />
<link rel="canonical" href="{e(canonical)}" />
<link rel="alternate" type="application/atom+xml" title="Tech Inbox" href="{SITE}/tech-inbox/feed.xml" />
<meta property="og:type" content="{og_type}" />
<meta property="og:site_name" content="Oleh Hrynyk" />
<meta property="og:url" content="{e(canonical)}" />
<meta property="og:title" content="{e(title)}" />
<meta property="og:description" content="{e(desc)}" />
<meta property="og:image" content="{SITE}/og-image.png" />
<meta property="og:image:width" content="1200" />
<meta property="og:image:height" content="630" />
{extra}<meta name="twitter:card" content="summary_large_image" />
<meta name="twitter:title" content="{e(title)}" />
<meta name="twitter:description" content="{e(desc)}" />
<meta name="twitter:image" content="{SITE}/og-image.png" />
<meta name="theme-color" content="#0b0d10" />
<link rel="icon" href="/favicon.ico" sizes="48x48" />
<link rel="icon" href="/favicon.svg" type="image/svg+xml" />
<link rel="apple-touch-icon" href="/apple-touch-icon.png" />
<script type="application/ld+json">
{ld_json}
</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>{CSS}</style>
</head>
<body>
<nav class="nav">
  <div class="nav-row">
    <a href="/" class="brand"><span class="tilde">~</span><span class="slash">/</span>oleh-hrynyk<span class="slash">/</span><span class="here">tech-inbox</span></a>
    <div class="nav-links">
      <a href="/"><span class="dollar">$</span>cd ~</a>
      <a href="/tech-inbox/#archive"><span class="dollar">$</span>ls archive</a>
      <a href="#method"><span class="dollar">$</span>man inbox</a>
      <a href="/tech-inbox/feed.xml" class="cta">$ subscribe --rss</a>
    </div>
  </div>
</nav>
<main class="wrap">
"""


FOOT = f"""</main>
<footer>
  <div class="wrap row">
    <span>Tech Inbox · curated weekly with AI-assisted research · <a href="/tech-inbox/feed.xml">rss</a></span>
    <span><a href="/">© 2026 Oleh Hrynyk</a></span>
  </div>
</footer>
</body>
</html>
"""


def ld_for(issue: dict | None, canonical: str, title: str, desc: str) -> dict:
    page = {
        "@type": "CollectionPage",
        "@id": canonical + "#page",
        "url": canonical,
        "name": title,
        "description": desc,
        "inLanguage": "en",
        "isPartOf": {"@id": f"{SITE}/#website"},
        "author": {"@id": f"{SITE}/#person"},
    }
    graph = [
        {"@type": "WebSite", "@id": f"{SITE}/#website", "url": f"{SITE}/", "name": "Oleh Hrynyk"},
        {"@type": "Person", "@id": f"{SITE}/#person", "name": "Oleh Hrynyk", "url": f"{SITE}/"},
        page,
    ]
    if issue:
        page["datePublished"] = issue["date"]
        page["mainEntity"] = {
            "@type": "ItemList",
            "numberOfItems": len(issue["items"]),
            "itemListElement": [
                {"@type": "ListItem", "position": i, "url": it["url"], "name": it["title"]}
                for i, it in enumerate(issue["items"], 1)
            ],
        }
    return {"@context": "https://schema.org", "@graph": graph}


# ------------------------------------------------------------------ sections
def header_block(issue: dict | None) -> str:
    if not issue:
        label = "weekly · first issue soon"
        chips = ""
    else:
        s = issue["stats"]
        label = f"weekly · issue #{issue['number']} · {nice(issue['date'])}"
        chips = f"""
  <div class="chips">
    <span class="chip"><span class="k">window</span> {e(span(issue['window']))}</span>
    <span class="chip"><span class="k">screened</span> {s['articles'] + s['web']} posts · {s['repos']} repos · {s['feeds']} feeds</span>
    <span class="chip"><span class="k">arena</span> {s['shortlisted']} finalists · {s['comparisons']} matchups</span>
    <span class="chip"><span class="k">panel</span> {e(" + ".join(issue['panel']['advocates']))} argue · {e(issue['panel']['judge'])} judges</span>
  </div>"""
    return f"""
<header class="top">
  <div class="label">{e(label)}</div>
  <h1><span class="gt" data-p="&gt;" aria-hidden="true"></span>Tech Inbox</h1>
  <p class="lead">Five things worth your time in AI, data engineering and data architecture. Picked each week from GitHub, curated feeds and the web, then ranked head to head by an AI judging panel.</p>{chips}
</header>
"""


def take_block(issue: dict) -> str:
    return f"""
<section class="take" aria-label="This week's take">
  <div class="file">
    <div class="file-head"><span class="lights"><span class="light r"></span><span class="light y"></span><span class="light g"></span></span><span class="name">take<span class="ext">.md</span></span><span class="badge">short take</span></div>
    <div class="file-body"><p>{e(issue['take'])}</p></div>
  </div>
</section>
"""


def pick_block(n: int, it: dict) -> str:
    signals = "".join(f'<span class="s">{e(s)}</span>' for s in [it["source"], *it.get("signals", [])])
    rows = [("what", it["what"]), ("why it matters", it["why"]), ("use it when", it["use_when"])]
    if it.get("watch_out"):
        rows.append(("watch out", it["watch_out"]))
    dl = "".join(f"<dt>{e(k)}</dt><dd>{e(v)}</dd>" for k, v in rows)
    also = ""
    if it.get("also"):
        also = '<div class="also">' + "".join(
            f'<a href="{e(a["url"])}" target="_blank" rel="noopener">↳ {e(a["label"])}</a>' for a in it["also"]) + "</div>"
    return f"""
  <article class="pick" id="pick-{n}">
    <div class="rank" aria-hidden="true">{n:02d}</div>
    <div class="body">
      <div class="tags"><span class="tag cat">{e(CATEGORIES[it['category']])}</span><span class="tag">{e(KINDS[it['kind']])}</span><span class="tag v" title="{e(VERDICTS[it['verdict']])}">{e(it['verdict'])}</span></div>
      <h2><a href="{e(it['url'])}" target="_blank" rel="noopener">{e(it['title'])}<span class="ext" aria-hidden="true">↗</span></a></h2>
      <div class="src">{signals}</div>
      <dl>{dl}</dl>
      {also}
    </div>
  </article>"""


def picks_block(issue: dict) -> str:
    legend = "".join(f"<span><b>{e(k)}</b> {e(v)}</span>" for k, v in VERDICTS.items())
    body = "".join(pick_block(n, it) for n, it in enumerate(issue["items"], 1))
    return f"""
<section aria-label="Top picks">
  <div class="picks">{body}
  </div>
  <div class="legend">{legend}</div>
</section>
"""


METHOD = """
<section id="method">
  <div class="file">
    <div class="file-head"><span class="lights"><span class="light r"></span><span class="light y"></span><span class="light g"></span></span><span class="name">method<span class="ext">.md</span></span><span class="badge">how each issue is made</span></div>
    <div class="file-body">
      <ol class="steps">
        <li><span><b>Collect.</b> The week's most-starred new repos and GitHub's weekly trending list, about 70 engineering, research and vendor feeds, and targeted web searches for sources without a feed.</span></li>
        <li><span><b>Filter.</b> Drop anything already featured, off-topic, unlicensed, or a list of links rather than a thing.</span></li>
        <li><span><b>Shortlist.</b> Read the candidates and score them for novelty, practical use, evidence and momentum. The best ten become finalists.</span></li>
        <li><span><b>Argue.</b> Two advocates, models from different AI labs, each write the strongest case for and against every finalist.</span></li>
        <li><span><b>Judge.</b> A model from a third lab compares every pair of finalists without knowing which advocate wrote what. Each pair is judged twice, in separate runs with the order swapped, and a Bradley-Terry model turns the verdicts into one ranking.</span></li>
        <li><span><b>Mix.</b> The top five, with at least one repo, at least one article, and no more than two from any one category.</span></li>
        <li><span><b>Review.</b> Summaries are drafted by AI and checked by a human before the issue is published.</span></li>
      </ol>
      <p class="note"># links go to the original sources · nothing here is sponsored · vendor posts are judged on substance, not announcements</p>
    </div>
  </div>
</section>
"""


def archive_block(issues: list[dict], current: dict | None) -> str:
    if not issues:
        return ""
    rows = []
    for i in reversed(issues):
        cls = ' class="current"' if current and i["date"] == current["date"] else ""
        rows.append(f'<li{cls}><a class="d" href="/tech-inbox/{e(i["date"])}.html"><span>#{i["number"]}</span>{e(i["date"])}</a>'
                    f'<a href="/tech-inbox/{e(i["date"])}.html"><span class="t">{e(summary_line(i))}</span></a></li>')
    return f"""
<section id="archive">
  <h3 class="sec"><span class="dollar">$</span>ls -r archive/</h3>
  <ul class="archive">{"".join(rows)}</ul>
</section>
"""


# ------------------------------------------------------------------ pages
def page(issue: dict | None, issues: list[dict], canonical: str) -> str:
    if issue:
        title = f"Tech Inbox #{issue['number']}, {nice(issue['date'])}: AI & data picks of the week"
        desc = f"This week's top 5 in AI, data engineering and data architecture: {summary_line(issue)}."
        if len(desc) > 300:
            desc = desc[:297].rsplit(" ", 1)[0] + "…"
        body = header_block(issue) + take_block(issue) + picks_block(issue)
    else:
        title = "Tech Inbox: weekly AI & data engineering picks"
        desc = "Five things worth your time in AI, data engineering and data architecture, every week."
        body = header_block(None) + '<section><div class="file"><div class="empty">$ ls inbox/<br/># empty. The first issue lands soon.</div></div></section>'
    if canonical == INBOX_URL and issue:
        title = "Tech Inbox: weekly AI & data engineering picks"
    published = issue["date"] if issue and canonical != INBOX_URL else None
    ld = ld_for(issue, canonical, title, desc)
    return head(title, desc, canonical, ld, published) + body + METHOD + archive_block(issues, issue) + FOOT


def feed(issues: list[dict]) -> str:
    updated = (issues[-1]["date"] if issues else date.today().isoformat()) + "T08:00:00Z"
    entries = []
    for i in reversed(issues[-20:]):
        items = "".join(
            f'<li><a href="{e(it["url"])}">{e(it["title"])}</a> ({e(CATEGORIES[it["category"]])}, {e(it["verdict"])}): {e(it["why"])}</li>'
            for it in i["items"])
        content = f"<p>{e(i['take'])}</p><ol>{items}</ol>"
        entries.append(f"""  <entry>
    <title>{e(f"Tech Inbox #{i['number']}, {nice(i['date'])}")}</title>
    <link href="{e(issue_url(i))}" />
    <id>{e(issue_url(i))}</id>
    <updated>{i['date']}T08:00:00Z</updated>
    <summary>{e(summary_line(i))}</summary>
    <content type="html">{e(content)}</content>
  </entry>""")
    return f"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Tech Inbox</title>
  <subtitle>Five things worth your time in AI, data engineering and data architecture, every week.</subtitle>
  <link href="{SITE}/tech-inbox/feed.xml" rel="self" />
  <link href="{INBOX_URL}" />
  <id>{INBOX_URL}</id>
  <updated>{updated}</updated>
  <author><name>Oleh Hrynyk</name><uri>{SITE}/</uri></author>
{chr(10).join(entries)}
</feed>
"""


def main() -> None:
    issues = load_issues()
    INBOX.mkdir(exist_ok=True)
    written = []
    for i in issues:
        p = INBOX / f"{i['date']}.html"
        p.write_text(page(i, issues, issue_url(i)))
        written.append(p)
    (INBOX / "index.html").write_text(page(issues[-1] if issues else None, issues, INBOX_URL))
    (INBOX / "feed.xml").write_text(feed(issues))
    sitemap.write()
    written += [INBOX / "index.html", INBOX / "feed.xml", ROOT / "sitemap.xml"]
    print(f"{len(issues)} issue(s) rendered:")
    for p in written:
        print(f"  {p.relative_to(ROOT)}")


def mark_published(day: str) -> None:
    issue = next((i for i in load_issues() if i["date"] == day), None)
    if not issue:
        sys.exit(f"no issue for {day}")
    state = load_state()
    for it in issue["items"]:
        for link in [it["url"], *(a["url"] for a in it.get("also", []))]:
            state["published"][norm_url(link)] = day
    save_state(state)
    print(f"recorded {len(issue['items'])} picks from {day} in {(DATA / 'state.json').relative_to(ROOT)}")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--mark-published":
        mark_published(sys.argv[2])
    elif len(sys.argv) == 1:
        main()
    else:
        sys.exit(__doc__)
