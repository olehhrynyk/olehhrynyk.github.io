#!/usr/bin/env python3
"""Render Skill Shelf from skill-shelf/data/shelf.json into skill-shelf/index.html, and refresh the sitemap.

Every string is HTML-escaped and every link is built from validated repo/commit/path fields,
so text taken from skills cannot inject markup. Caps apply to community skills only.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shelf_common import AGENTS, PAGE_DIR, ROOT, SHELF, SITE, load_sources  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
from sitekit import sitemap  # noqa: E402
from sitekit.page import CSS  # noqa: E402

URL = f"{SITE}/skill-shelf/"
CAPS = {"instructions-only": "instructions only", "runs-scripts": "runs scripts", "network": "network",
        "writes-outside-project": "writes outside project"}
COMPAT = {"documented": "documented", "portable": "portable", "partial": "partial", "unknown": "unknown"}
AGENT_LABEL = {"claude-code": "Claude Code", "codex": "Codex", "gemini-cli": "Gemini CLI", "antigravity": "Antigravity",
               "cursor": "Cursor", "copilot": "Copilot"}
STATUS = {"listed", "new", "updated"}
REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
SHA = re.compile(r"^[0-9a-f]{40}$")
PATH = re.compile(r"^(\.|[A-Za-z0-9_.@+-]+(/[A-Za-z0-9_.@+-]+)*)$")


class Invalid(Exception):
    pass


def need(cond, msg):
    if not cond:
        raise Invalid(msg)


def text(v, field, limit, required=True):
    if v in (None, "") and not required:
        return ""
    need(isinstance(v, str) and v.strip(), f"{field}: required text")
    need(len(v) <= limit, f"{field}: {len(v)} chars, limit {limit}")
    return v


def validate_skill(s: dict, f: str, cats: dict, mine: bool) -> None:
    need(REPO.match(s.get("repo", "")), f"{f}.repo: owner/name")
    need(PATH.match(s.get("path", "")) and ".." not in s["path"].split("/"), f"{f}.path: a folder path")
    need(SHA.match(s.get("commit", "")), f"{f}.commit: full 40-char commit sha")
    need(s.get("id") == f"{s['repo']}:{s['path']}", f"{f}.id: must be repo:path")
    need(s.get("category") in cats, f"{f}.category: one of {list(cats)}")
    text(s.get("name"), f"{f}.name", 60)
    text(s.get("what"), f"{f}.what", 300)
    text(s.get("why"), f"{f}.why", 300)
    text(s.get("use_when"), f"{f}.use_when", 240)
    text(s.get("watch_out"), f"{f}.watch_out", 240, required=False)
    compat = s.get("compat", {})
    need(set(compat) == set(AGENTS) and all(v in COMPAT for v in compat.values()), f"{f}.compat: {AGENTS} -> {list(COMPAT)}")
    need(s.get("capabilities") and all(c in CAPS for c in s["capabilities"]), f"{f}.capabilities: from {list(CAPS)}")
    sig = s.get("signals", [])
    need(isinstance(sig, list) and len(sig) <= 4 and all(isinstance(x, str) and len(x) <= 40 for x in sig), f"{f}.signals: up to 4 short strings")
    rv = s.get("review", {})
    need(rv.get("level") == "read-in-full", f"{f}.review.level: read-in-full")
    date.fromisoformat(rv.get("date", ""))
    if mine:
        need(all(a in AGENTS for a in s.get("tested_on", [])), f"{f}.tested_on: agents from {AGENTS}")
    else:
        need(isinstance(s.get("rank"), int) and s["rank"] >= 1, f"{f}.rank: positive integer")
        need(s.get("status") in STATUS, f"{f}.status: one of {sorted(STATUS)}")


def validate(shelf: dict, src: dict) -> None:
    cats = src["categories"]
    cap = src["shelf"]["per_category"]
    date.fromisoformat(shelf["updated"])
    text(shelf.get("note"), "note", 400, required=False)
    for i, s in enumerate(shelf["skills"]):
        validate_skill(s, f"skills[{i}]", cats, mine=False)
    for i, s in enumerate(shelf.get("mine", [])):
        validate_skill(s, f"mine[{i}]", cats, mine=True)
    for cat in cats:
        n = sum(s["category"] == cat for s in shelf["skills"])
        need(n <= cap, f"{cat}: {n} skills, cap {cap}")
    ids = [s["id"] for s in shelf["skills"]]
    need(len(ids) == len(set(ids)), "duplicate skill ids")
    for c in shelf.get("changes", []):
        need(c.get("type") in ("added", "removed", "updated", "moved"), "changes[].type")
        text(c.get("reason"), "changes[].reason", 140)
    for r in shelf.get("removed", []):
        text(r.get("reason"), "removed[].reason", 140)
        date.fromisoformat(r["date"])


# ------------------------------------------------------------------ html
def e(s) -> str:
    return escape(str(s), quote=True)


def nice(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{x.day} {x.strftime('%b %Y')}"


def pinned(s: dict) -> str:
    path = "" if s["path"] == "." else "/" + s["path"]
    return f"https://github.com/{s['repo']}/tree/{s['commit']}{path}"


EXTRA_CSS = """
  .cats { display:flex; flex-wrap:wrap; gap:6px; margin-top:14px; }
  .cats a { font-family:var(--mono); font-size:12px; color:var(--fg-2); padding:4px 10px; border:1px solid var(--border); border-radius:999px; background:var(--bg-elev); }
  .cats a:hover { color:#fff; border-color:#2c333c; }
  .cats a .n { color:var(--fg-4); margin-left:4px; }
  section.cat h2.sec, section.mine h2.sec { font-family:var(--mono); font-size:14px; font-weight:500; color:var(--fg-2); margin:0 0 14px; letter-spacing:0; }
  h2.sec .dollar { color:var(--accent); margin-right:6px; }
  h2.sec .count { color:var(--fg-4); margin-left:8px; }
  .tag.owner { color:#0b0d10; background:var(--cyan); border-color:var(--cyan); font-weight:600; }
  .tag.cap { color:var(--fg-2); }
  .tag.st { color:var(--accent); border-color:rgba(182,243,106,0.4); }
  .compat { grid-column:2; margin-top:14px; display:flex; flex-wrap:wrap; gap:6px 16px; font-family:var(--mono); font-size:12px; color:var(--fg-3); }
  .compat .a { color:var(--fg-2); }
  .compat .v-documented { color:var(--accent); }
  .compat .v-portable { color:var(--cyan); }
  .compat .v-partial { color:var(--fg-3); }
  .compat .v-unknown { color:var(--fg-4); }
  .compat .tested { color:#0b0d10; background:var(--accent); border-radius:4px; padding:0 4px; margin-left:4px; font-size:10px; }
  .stamp { grid-column:2; margin-top:12px; font-family:var(--mono); font-size:12px; color:var(--fg-4); }
  .stamp a { color:var(--fg-3); }
  .stamp a:hover { color:var(--fg); }
  .empty-cat { font-family:var(--mono); font-size:13px; color:var(--fg-4); padding:18px 22px; border:1px dashed var(--border); border-radius:var(--radius); }
  .changes { list-style:none; margin:0; padding:0; font-family:var(--mono); font-size:13px; display:flex; flex-direction:column; gap:6px; }
  .changes li { color:var(--fg-2); }
  .changes .op { display:inline-block; width:18px; font-weight:600; }
  .changes .added { color:var(--accent); } .changes .removed { color:#ff7b72; } .changes .updated, .changes .moved { color:var(--cyan); }
  .changes .why { color:var(--fg-4); }
  .removed-list { list-style:none; margin:0; padding:0; font-family:var(--mono); font-size:13px; }
  .removed-list li { padding:8px 0; border-bottom:1px dashed var(--border); color:var(--fg-3); }
  .removed-list li:last-child { border-bottom:0; }
  .removed-list .sec-flag { color:#ff7b72; }
  @media (max-width:640px) { .compat, .stamp { grid-column:1; } }
"""


def card(s: dict, src: dict, n: int | None, mine: bool) -> str:
    cat = src["categories"][s["category"]]["label"]
    tags = [f'<span class="tag cat">{e(cat)}</span>']
    if mine:
        tags.append('<span class="tag owner">by Oleh</span>')
    tags += [f'<span class="tag cap">{e(CAPS[c])}</span>' for c in s["capabilities"]]
    if not mine and s.get("status") in ("new", "updated"):
        tags.append(f'<span class="tag st">{e(s["status"])}</span>')
    where = s["repo"] + ("" if s["path"] == "." else " › " + s["path"])
    sig = "".join(f'<span class="s">{e(x)}</span>' for x in [where, s.get("license") or "no licence detected", *s.get("signals", [])])
    rows = [("what", s["what"]), ("why it's good", s["why"]), ("use it when", s["use_when"])]
    if s.get("watch_out"):
        rows.append(("watch out", s["watch_out"]))
    dl = "".join(f"<dt>{e(k)}</dt><dd>{e(v)}</dd>" for k, v in rows)
    tested = set(s.get("tested_on", []))
    compat = "".join(
        f'<span><span class="a">{e(AGENT_LABEL[a])}</span> <span class="v-{e(s["compat"][a])}">{e(s["compat"][a])}</span>'
        f'{"<span class=tested>tested</span>" if a in tested else ""}</span>' for a in AGENTS)
    rv = s["review"]
    second = " · second review: Codex" if rv.get("second") == "codex" else ""
    stamp = (f'read in full at <a href="{e(pinned(s))}" target="_blank" rel="noopener">commit {e(s["commit"][:7])}</a>'
             f' · {e(nice(rv["date"]))}{second}')
    rank = f'{n:02d}' if n else "◆"
    return f"""
  <article class="pick" id="{e(re.sub(r'[^a-z0-9-]+', '-', s['id'].lower()))}">
    <div class="rank" aria-hidden="true">{rank}</div>
    <div class="body">
      <div class="tags">{"".join(tags)}</div>
      <h2><a href="{e(pinned(s))}" target="_blank" rel="noopener">{e(s['name'])}<span class="ext" aria-hidden="true">↗</span></a></h2>
      <div class="src">{sig}</div>
      <dl>{dl}</dl>
    </div>
    <div class="compat" aria-label="Agent compatibility">{compat}</div>
    <div class="stamp">{stamp}</div>
  </article>"""


def page(shelf: dict, src: dict) -> str:
    cats = src["categories"]
    skills = shelf["skills"]
    mine = shelf.get("mine", [])
    st = shelf.get("stats", {})
    title = "Skill Shelf: agent skills for AI, data engineering & architecture"
    desc = ("A living list of agent skills for AI, data engineering and data architecture work, each read in full at a "
            "pinned commit and ranked head to head by models from three AI labs.")
    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "WebSite", "@id": f"{SITE}/#website", "url": f"{SITE}/", "name": "Oleh Hrynyk"},
        {"@type": "Person", "@id": f"{SITE}/#person", "name": "Oleh Hrynyk", "url": f"{SITE}/"},
        {"@type": "CollectionPage", "@id": URL + "#page", "url": URL, "name": title, "description": desc, "inLanguage": "en",
         "dateModified": shelf["updated"], "isPartOf": {"@id": f"{SITE}/#website"}, "author": {"@id": f"{SITE}/#person"},
         "mainEntity": {"@type": "ItemList", "numberOfItems": len(skills) + len(mine), "itemListElement": [
             {"@type": "ListItem", "position": i, "url": pinned(s), "name": s["name"]} for i, s in enumerate(mine + skills, 1)]}},
    ]}
    ld_json = json.dumps(ld, indent=1, ensure_ascii=False).replace("</", "<\\/")
    panel = shelf.get("panel") or {}
    chips = [f'<span class="chip"><span class="k">updated</span> {e(nice(shelf["updated"]))}</span>',
             f'<span class="chip"><span class="k">shelf</span> {len(skills)} skills' + (f' · {len(mine)} by Oleh' if mine else '') + '</span>']
    if st.get("candidates"):
        chips.append(f'<span class="chip"><span class="k">screened</span> {st["candidates"]} candidates from {st.get("repos_scanned", "?")} repos · {st.get("deep_read", "?")} read in full</span>')
    if panel.get("advocates"):
        chips.append(f'<span class="chip"><span class="k">panel</span> {e(" + ".join(panel["advocates"]))} argue · {e(panel["judge"])} judges</span>')

    changes = shelf.get("changes", [])
    ops = {"added": "+", "removed": "−", "updated": "~", "moved": "↕"}
    change_items = "".join(f'<li><span class="op {e(c["type"])}">{ops[c["type"]]}</span>{e(c["name"])} <span class="why">· {e(c["reason"])}</span></li>' for c in changes)
    note = f'<p class="take-note" style="margin:0 0 14px;color:var(--fg)">{e(shelf["note"])}</p>' if shelf.get("note") else ""
    changes_block = f"""
<section aria-label="What changed">
  <div class="file">
    <div class="file-head"><span class="lights"><span class="light r"></span><span class="light y"></span><span class="light g"></span></span><span class="name">changes<span class="ext">.md</span></span><span class="badge">since the last update</span></div>
    <div class="file-body">{note}<ul class="changes">{change_items or '<li class="why"># no changes</li>'}</ul></div>
  </div>
</section>"""

    anchors = "".join(f'<a href="#{e(c)}">{e(v["label"])}<span class="n">{sum(s["category"] == c for s in skills)}</span></a>' for c, v in cats.items())
    mine_block = ""
    if mine:
        mine_block = f"""
<section class="mine" id="mine">
  <h2 class="sec"><span class="dollar">$</span>ls ~/built-by-oleh/<span class="count">{len(mine)}</span></h2>
  <div class="picks">{"".join(card(s, src, None, True) for s in mine)}
  </div>
  <p class="note"># the owner's own skills: same security review, never ranked, not counted against the caps</p>
</section>"""
    cat_blocks = []
    for c, v in cats.items():
        items = sorted([s for s in skills if s["category"] == c], key=lambda s: s["rank"])
        body = "".join(card(s, src, s["rank"], False) for s in items) or '<div class="empty-cat"># no skill has earned a seat yet</div>'
        cat_blocks.append(f"""
<section class="cat" id="{e(c)}">
  <h2 class="sec"><span class="dollar">$</span>ls {e(c)}/<span class="count">{len(items)}/{src['shelf']['per_category']}</span></h2>
  <div class="picks">{body}
  </div>
</section>""")
    removed = shelf.get("removed", [])
    removed_block = ""
    if removed:
        rows = "".join(f'<li>{e(r["date"])} · {e(r["name"])} · <span class="{"sec-flag" if r.get("security") else ""}">{e(r["reason"])}</span></li>' for r in removed)
        removed_block = f"""
<section aria-label="Recently removed">
  <h3 class="sec"><span class="dollar">$</span>cat removed.log</h3>
  <ul class="removed-list">{rows}</ul>
  <p class="note"># if you installed one of these, check your copy. Security removals are marked in red.</p>
</section>"""
    legend = " · ".join(f"<b>{k}</b> {v}" for k, v in [
        ("documented", "the author says it supports that agent"),
        ("portable", "uses only the standard skill format"),
        ("partial", "relies on another agent's features"),
        ("unknown", "not enough to tell")])
    review_block = f"""
<section id="review">
  <div class="file">
    <div class="file-head"><span class="lights"><span class="light r"></span><span class="light y"></span><span class="light g"></span></span><span class="name">review<span class="ext">.md</span></span><span class="badge">how skills are chosen</span></div>
    <div class="file-body">
      <ol class="steps">
        <li><span><b>Discover.</b> Known skill collections, GitHub topic and code searches for <code>SKILL.md</code> files, and skill directories as pointers. One entry per skill folder; copies collapse to the original.</span></li>
        <li><span><b>Gate.</b> Every file in the folder is fetched at a pinned commit and checked for binaries, hidden characters, piping downloads into a shell, permission bypasses, credential access and hidden instructions. Nothing is ever run.</span></li>
        <li><span><b>Read in full.</b> Every file is read; each warning must be explained by what the skill does, or it is out. Skills that run scripts or touch the network get a second, independent review by a model from another lab, then a human signs off.</span></li>
        <li><span><b>Score.</b> Domain depth, actionability, context discipline, portability, evidence and maintenance. A skill needs 17 of 25, and at least 3 on depth and actionability.</span></li>
        <li><span><b>Arena.</b> Per category, new skills and listed ones go head to head: two advocates from different AI labs argue for and against each, and a judge from a third lab rules on every pair, blind and in both orders. A newcomer takes a full category's seat only by ranking higher and winning that matchup both ways.</span></li>
        <li><span><b>Re-check weekly.</b> A changed folder is re-reviewed before its pin moves; failures are removed at once. Every listed skill is read again at least every 12 weeks.</span></li>
      </ol>
      <p class="legend" style="margin-top:14px">{legend}</p>
      <p class="note"># a static review of one commit, not a security audit or a guarantee. Links open the reviewed commit; the latest version may differ.
# install by copying the folder into .claude/skills/, .agents/skills/ or .gemini/skills/ after reading it yourself.</p>
    </div>
  </div>
</section>"""

    cta = ('<a href="#review"><span class="dollar">$</span>man shelf</a>\n      <a href="#mine" class="cta">$ ls built-by-oleh</a>'
           if mine else '<a href="#review" class="cta">$ man shelf</a>')
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}" />
<meta name="author" content="Oleh Hrynyk" />
<meta name="robots" content="index, follow, max-image-preview:large" />
<link rel="canonical" href="{URL}" />
<meta property="og:type" content="website" />
<meta property="og:site_name" content="Oleh Hrynyk" />
<meta property="og:url" content="{URL}" />
<meta property="og:title" content="{e(title)}" />
<meta property="og:description" content="{e(desc)}" />
<meta property="og:image" content="{SITE}/og-image.png" />
<meta property="og:image:width" content="1200" />
<meta property="og:image:height" content="630" />
<meta name="twitter:card" content="summary_large_image" />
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
<style>{CSS}{EXTRA_CSS}</style>
</head>
<body>
<nav class="nav">
  <div class="nav-row">
    <a href="/" class="brand"><span class="tilde">~</span><span class="slash">/</span>oleh-hrynyk<span class="slash">/</span><span class="here">skill-shelf</span></a>
    <div class="nav-links">
      <a href="/"><span class="dollar">$</span>cd ~</a>
      <a href="/tech-inbox/"><span class="dollar">$</span>cd/tech-inbox</a>
      {cta}
    </div>
  </div>
</nav>
<main class="wrap">
<header class="top">
  <div class="label">living list · updated {e(nice(shelf['updated']))}</div>
  <h1><span class="gt" data-p="&gt;" aria-hidden="true"></span>Skill Shelf</h1>
  <p class="lead">Agent skills worth installing for AI, data engineering and data architecture work. Every skill is read in full at a pinned commit, never run, and ranked head to head by models from three AI labs.</p>
  <div class="chips">{"".join(chips)}</div>
  <nav class="cats" aria-label="Categories">{anchors}</nav>
</header>
{changes_block}
{mine_block}
{"".join(cat_blocks)}
{removed_block}
{review_block}
</main>
<footer>
  <div class="wrap row">
    <span>Skill Shelf · curated weekly with AI-assisted review · <a href="#review">how skills are chosen</a></span>
    <span><a href="/">© 2026 Oleh Hrynyk</a></span>
  </div>
</footer>
</body>
</html>
"""


def main() -> None:
    src = load_sources()
    if not SHELF.exists():
        sys.exit(f"no {SHELF.relative_to(ROOT)} yet")
    shelf = json.loads(SHELF.read_text())
    try:
        validate(shelf, src)
    except (Invalid, KeyError, TypeError, ValueError) as ex:
        sys.exit(f"invalid shelf.json: {ex}")
    PAGE_DIR.mkdir(exist_ok=True)
    (PAGE_DIR / "index.html").write_text(page(shelf, src))
    sitemap.write()
    print(f"rendered {len(shelf['skills'])} skills + {len(shelf.get('mine', []))} owner skills -> skill-shelf/index.html; sitemap updated")


if __name__ == "__main__":
    main()
