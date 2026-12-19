#!/usr/bin/env python3
"""Discover candidate skills: one candidate per folder containing SKILL.md.

Sources (sources.toml [discovery]): known collections walked in full, repo searches, and
`filename:SKILL.md` code searches. Every repo is pinned to its default-branch commit and read
through the tree API; nothing is cloned or run.

Drops: forks, archived or unlicensed repos, star-farmed repos, excluded names, skills outside
the six categories, skills already on the shelf or listed as the owner's, and skills rejected
earlier whose folder has not changed. Exact copies (same folder tree id) collapse to one,
preferring collections, then stars. Same-name skills are flagged as possible copies for review.

  python3 collect_skills.py --out WORKDIR
writes WORKDIR/candidates.json, WORKDIR/candidates.txt and WORKDIR/trees/*.json (pinned trees for audit.py)
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shelf_common import (  # noqa: E402
    GitHub, Snapshot, Truncated, category_matchers, github_token, guess_category, load_shelf, load_sources,
    load_state, now, parse_frontmatter, safe_name, skill_id,
)


def search_repos(gh: GitHub, queries: list[str]) -> dict[str, set]:
    found: dict[str, set] = defaultdict(set)
    for q in queries:
        try:
            res = gh.get("/search/repositories?" + urlencode({"q": q, "sort": "stars", "order": "desc", "per_page": 30}))
            for r in res.get("items", []):
                found[r["full_name"]].add(f"repo:{q}")
        except Exception as e:  # noqa: BLE001
            print(f"  repo search {q!r} failed: {e}", file=sys.stderr)
        gh.sleep_search()
    return found


def search_code(gh: GitHub, terms: list[str]) -> dict[str, dict[str, set]]:
    """repo -> skill folder -> query labels."""
    found: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    for term in terms:
        q = f"filename:SKILL.md {term}"
        try:
            res = gh.get("/search/code?" + urlencode({"q": q, "per_page": 100}))
            for it in res.get("items", []):
                p = it["path"]
                folder = p.rsplit("/", 1)[0] if "/" in p else "."
                found[it["repository"]["full_name"]][folder].add(f"code:{term}")
        except Exception as e:  # noqa: BLE001
            print(f"  code search {term!r} failed: {e}", file=sys.stderr)
        time.sleep(gh.code_search_pause)
    return found


def collect(out: Path) -> None:
    src = load_sources()
    disc = src["discovery"]
    gh = GitHub(github_token())
    if not gh.authed:
        sys.exit("collect_skills.py needs a GitHub token (GITHUB_TOKEN, GH_TOKEN or `gh auth login`): code search requires it")
    shelf, state = load_shelf(), load_state()
    listed = {s["id"] for s in shelf["skills"]}
    mine = {skill_id(m["repo"], m["path"]) for m in src.get("mine", [])}
    exclude = re.compile("|".join(re.escape(x) for x in disc["exclude"]), re.I)
    matchers = category_matchers(src)

    cache = out / "search.json"
    if cache.exists():                       # resume: searches are the slow, rate-limited part
        c = json.loads(cache.read_text())
        repo_hits = {k: set(v) for k, v in c["repo"].items()}
        code_hits = {r: {f: set(q) for f, q in d.items()} for r, d in c["code"].items()}
        print("using cached searches", flush=True)
    else:
        print("searching…", flush=True)
        repo_hits = search_repos(gh, disc["repo_queries"])
        code_hits = search_code(gh, disc["code_terms"])
        out.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"repo": {k: sorted(v) for k, v in repo_hits.items()},
                                     "code": {r: {f: sorted(q) for f, q in d.items()} for r, d in code_hits.items()}}))
    collections = list(dict.fromkeys(disc["collections"]))
    others = sorted({r for r in (set(repo_hits) | set(code_hits)) - set(collections) if not exclude.search(r)},
                    key=lambda r: (-(len(repo_hits.get(r, ())) + sum(len(v) for v in code_hits.get(r, {}).values())), r))
    order = collections + others[: max(0, disc["max_repos"] - len(collections))]
    print(f"{len(repo_hits)} repos from repo search, {len(code_hits)} from code search; walking {len(order)}", flush=True)

    (out / "trees").mkdir(parents=True, exist_ok=True)
    cands, dropped, problems = [], defaultdict(int), []
    stats = {"repos_scanned": 0, "skills_found": 0}
    for n_repo, repo in enumerate(order, 1):
        is_collection = repo in collections
        if n_repo % 10 == 0:
            print(f"  {n_repo}/{len(order)} repos, {len(cands)} candidates so far", flush=True)
        try:
            snap = Snapshot(gh, repo)
        except Exception as e:  # noqa: BLE001
            problems.append(f"{repo}: {type(e).__name__}: {str(e)[:80]}")
            continue
        s = snap.summary()
        if s["fork"] or s["archived"]:
            dropped["fork/archived"] += 1
            continue
        if s["stars"] >= 100 and s["forks"] == 0:
            dropped["star-farm"] += 1
            continue
        if not is_collection and s["stars"] < disc["min_stars"]:
            dropped["below min stars"] += 1
            continue
        if s["truncated"]:
            problems.append(f"{repo}: tree truncated by GitHub; some skills may be missing")
        stats["repos_scanned"] += 1
        (out / "trees" / f"{safe_name(snap.repo)}.json").write_text(json.dumps(
            {"repo": snap.repo, "commit": snap.commit, "root_tree": snap.root_tree, "summary": s, "entries": snap.entries}))

        folders = snap.skill_paths()
        stats["skills_found"] += len(folders)
        wanted = set(code_hits.get(repo, {}))
        if not is_collection and (len(folders) > disc.get("aggregator_threshold", 200) or (repo in code_hits and repo not in repo_hits)):
            if len(folders) > disc.get("aggregator_threshold", 200):
                dropped["aggregator folders skipped"] += len([f for f in folders if f not in wanted])
            folders = [f for f in folders if f in wanted]
        if len(folders) > 40:                # big collection: only folders whose path looks in scope
            folders = [f for f in folders if f in wanted or guess_category(f.replace("-", " ").replace("_", " "), matchers)[0]]

        def read_md(folder: str):
            try:
                return folder, gh.raw(snap.repo, snap.commit, ("" if folder == "." else folder + "/") + "SKILL.md", limit=400_000).decode("utf-8", "replace"), None
            except Exception as e:  # noqa: BLE001
                return folder, None, e

        todo = []
        for folder in folders:
            sid = skill_id(snap.repo, folder)
            tree = snap.subtree(folder)
            if sid in listed or sid in mine:
                dropped["already listed / owner's"] += 1
                continue
            rej = state["rejected"].get(sid)
            if rej and rej.get("tree") == tree:
                dropped["rejected earlier, unchanged"] += 1
                continue
            todo.append((folder, sid, tree))
        with cf.ThreadPoolExecutor(16) as ex:
            mds = {f: (md, err) for f, md, err in ex.map(read_md, [t[0] for t in todo])}
        for folder, sid, tree in todo:
            md, err = mds[folder]
            if isinstance(err, Truncated):
                dropped["SKILL.md too large"] += 1
                continue
            if err:
                problems.append(f"{sid}: SKILL.md unreadable ({err})")
                continue
            fm, complex_fm = parse_frontmatter(md)
            lic = snap.folder_license(folder, fm)
            if not lic:
                dropped["no license"] += 1
                continue
            name = fm.get("name") or folder.rsplit("/", 1)[-1]
            desc = re.sub(r"\s+", " ", fm.get("description", ""))[:400]
            if exclude.search(f"{snap.repo} {name} {desc}"):
                dropped["excluded name"] += 1
                continue
            cat, hits = guess_category(f"{name} {desc} {folder}", matchers)
            if not cat:
                dropped["out of scope"] += 1
                continue
            cands.append({
                "id": sid, "repo": snap.repo, "path": folder, "commit": snap.commit, "tree": tree,
                "name": name, "description": desc, "frontmatter_complex": complex_fm,
                "category": cat, "category_hits": hits, "stars": s["stars"], "license": lic,
                "repo_pushed": s["pushed"], "collection": is_collection,
                "via": sorted(repo_hits.get(repo, set()) | code_hits.get(repo, {}).get(folder, set())) or ["collection"],
                "skill_md_lines": md.count("\n") + 1,
            })

    # exact copies: same folder tree id
    by_tree: dict[str, list] = defaultdict(list)
    for c in cands:
        by_tree[c["tree"]].append(c)
    unique = []
    for group in by_tree.values():
        group.sort(key=lambda c: (not c["collection"], -c["stars"], c["id"]))
        keep = group[0]
        keep["copies"] = [g["id"] for g in group[1:]]
        dropped["exact copy"] += len(group) - 1
        unique.append(keep)
    # possible copies: same normalized name in different repos
    by_name: dict[str, list] = defaultdict(list)
    for c in unique:
        by_name[re.sub(r"[^a-z0-9]", "", c["name"].lower())].append(c["id"])
    for c in unique:
        others_ = [i for i in by_name[re.sub(r"[^a-z0-9]", "", c["name"].lower())] if i != c["id"]]
        c["possible_copies"] = others_

    unique.sort(key=lambda c: (c["category"], -c["stars"], c["id"]))
    stats.update({"candidates": len(unique), "dropped": dict(dropped)})
    (out / "candidates.json").write_text(json.dumps({"generated": now().isoformat(timespec="seconds"), "stats": stats,
                                                     "problems": problems, "items": unique}, indent=1))
    with open(out / "candidates.txt", "w") as f:
        for c in unique:
            flag = " [copy?]" if c["possible_copies"] else ""
            f.write(f"{c['id']} | {c['category']} | {c['stars']}★ | {c['name']}{flag} | {c['description'][:150]}\n")
    print(f"{stats['repos_scanned']} repos, {stats['skills_found']} skill folders -> {len(unique)} candidates "
          f"(dropped {dict(dropped)}) -> {out / 'candidates.json'}", flush=True)
    for p in problems:
        print(f"  PROBLEM {p}", file=sys.stderr)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    collect(ap.parse_args().out)
