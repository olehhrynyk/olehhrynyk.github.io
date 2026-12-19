#!/usr/bin/env python3
"""Collect this week's notable GitHub repos.

Two passes, merged:
  1. github.com/trending (weekly), overall and per language in sources.toml. Catches
     older repos that spiked this week.
  2. Search API: repos created in the last N days, per topic, sorted by stars.

Drops forks, archived repos, star-farmed repos (100+ stars, 0 forks), repos with no license, names/descriptions matching
[github].exclude, and repos already published. Records each candidate's star count in
state.json so later runs can compute weekly growth.

Writes <out>/github.json and <out>/github.txt (one line per repo, for triage).
Uses GITHUB_TOKEN / GH_TOKEN, or `gh auth token`, when available; runs slower without.

  python3 collect_github.py --out WORKDIR
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import GitHub, fetch, github_token, keyword_regex, load_sources, load_state, norm_url, now, save_state  # noqa: E402

def trending(languages: list[str]) -> dict[str, int]:
    """owner/repo -> stars gained this week."""
    out: dict[str, int] = {}
    for lang in languages:
        url = f"https://github.com/trending/{lang}?since=weekly" if lang else "https://github.com/trending?since=weekly"
        try:
            page = fetch(url).decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            print(f"  trending {lang or 'all'} failed: {e}", file=sys.stderr)
            continue
        for art in page.split('<article class="Box-row">')[1:]:
            m = re.search(r'<h2[^>]*>\s*<a[^>]*href="/([\w.-]+/[\w.-]+)"', art, re.S)
            w = re.search(r"([\d,]+)\s+stars this week", art)
            if m:
                out[m[1]] = max(out.get(m[1], 0), int(w[1].replace(",", "")) if w else 0)
    return out


def slim(r: dict) -> dict:
    lic = (r.get("license") or {}).get("spdx_id")
    return {
        "full_name": r["full_name"],
        "url": r["html_url"],
        "description": html.unescape(r.get("description") or "").strip(),
        "stars": r["stargazers_count"],
        "forks": r["forks_count"],
        "language": r.get("language"),
        "license": lic,
        "topics": r.get("topics", []),
        "created": r["created_at"][:10],
        "pushed": r["pushed_at"][:10],
        "homepage": r.get("homepage") or "",
        "fork": r.get("fork", False),
        "archived": r.get("archived", False),
    }


def collect(out: Path) -> None:
    src = load_sources()
    cfg = src["github"]
    relevant = keyword_regex(src["filter"]["keywords"])
    state = load_state()
    gh = GitHub(github_token())
    today = now().date()
    exclude = re.compile("|".join(re.escape(x) for x in cfg["exclude"]), re.I)
    repos: dict[str, dict] = {}
    via: dict[str, set] = {}

    # 1. trending
    weekly = trending(cfg["trending_languages"])
    print(f"trending: {len(weekly)} repos")
    for full in weekly:
        via.setdefault(full, set()).add("trending")

    # 2. search per topic
    since = (today - timedelta(days=cfg["created_within_days"])).isoformat()
    for i, topic in enumerate(cfg["topics"]):
        q = f"topic:{topic} created:>={since} stars:>={cfg['min_stars']}"
        try:
            res = gh.get("/search/repositories?" + urlencode({"q": q, "sort": "stars", "order": "desc", "per_page": cfg["per_topic"]}))
        except Exception as e:  # noqa: BLE001
            print(f"  search {topic} failed: {e}", file=sys.stderr)
            res = {"items": []}
        for r in res.get("items", []):
            repos[r["full_name"]] = slim(r)
            via.setdefault(r["full_name"], set()).add(f"topic:{topic}")
        if i < len(cfg["topics"]) - 1:
            gh.sleep_search()
    print(f"search: {len(repos)} repos across {len(cfg['topics'])} topics")

    # details for trending repos the search did not return
    missing = [f for f in weekly if f not in repos]
    if not gh.authed:
        missing = missing[:50]          # unauthenticated core API allows 60 requests/hour
    for full in missing:
        try:
            repos[full] = slim(gh.get(f"/repos/{full}"))
        except Exception as e:  # noqa: BLE001
            print(f"  repo {full} failed: {e}", file=sys.stderr)

    # filter, star growth, state
    items, dropped = [], {"off-topic": 0, "star-farm": 0, "fork/archived": 0, "no license": 0, "excluded": 0, "published": 0}
    stamp = today.isoformat()
    for full, r in repos.items():
        searched = any(v.startswith("topic:") for v in via.get(full, ()))
        if not searched and not relevant.search(f"{full} {r['description']} {' '.join(r['topics'])}"):
            dropped["off-topic"] += 1
            continue
        if r["stars"] >= 100 and r["forks"] == 0:      # bought stars: real repos this popular get forked
            dropped["star-farm"] += 1
            continue
        if r["fork"] or r["archived"]:
            dropped["fork/archived"] += 1
            continue
        if not r["license"]:
            dropped["no license"] += 1
            continue
        if exclude.search(f"{full} {r['description']}"):
            dropped["excluded"] += 1
            continue
        if norm_url(r["url"]) in state["published"]:
            dropped["published"] += 1
            continue
        hist = state["stars"].setdefault(full, {})
        prev = [(d, s) for d, s in hist.items() if (today - date.fromisoformat(d)).days >= 5]
        growth = weekly.get(full) or (r["stars"] - max(prev)[1] if prev else None)
        hist[stamp] = r["stars"]
        items.append({
            "id": "g-" + re.sub(r"[^a-z0-9]+", "-", full.lower()).strip("-"),
            "kind": "repo",
            **{k: v for k, v in r.items() if k not in ("fork", "archived")},
            "stars_week": growth,
            "new": r["created"] >= since,
            "via": sorted(via.get(full, [])),
        })

    # keep 120 days of star history
    cutoff = (today - timedelta(days=120)).isoformat()
    state["stars"] = {k: {d: s for d, s in v.items() if d >= cutoff} for k, v in state["stars"].items()}
    state["stars"] = {k: v for k, v in state["stars"].items() if v}
    save_state(state)

    items.sort(key=lambda i: (i["stars_week"] or 0, i["stars"]), reverse=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / "github.json").write_text(json.dumps({
        "generated": now().isoformat(timespec="seconds"),
        "created_since": since,
        "dropped": dropped,
        "items": items,
    }, indent=1))
    with open(out / "github.txt", "w") as f:
        for i in items:
            wk = f"+{i['stars_week']}/wk" if i["stars_week"] else "new" if i["new"] else "-"
            f.write(f"{i['id']} | {i['stars']}★ {wk} | created {i['created']} | {i['language'] or '?'} | "
                    f"{i['full_name']} | {i['description'][:140]}\n")
    print(f"{len(items)} repo candidates (dropped {dropped}) -> {out / 'github.json'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    collect(ap.parse_args().out)
