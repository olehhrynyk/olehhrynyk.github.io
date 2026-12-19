#!/usr/bin/env python3
"""Skill Shelf lifecycle: verify listed skills, set up contests, admit winners, record what changed.

  python3 shelf.py verify WORKDIR    re-check every listed and owner skill -> WORKDIR/verify.json
  python3 shelf.py apply WORKDIR     apply verify.json + WORKDIR/reverify.json decisions to shelf.json
  python3 shelf.py contest WORKDIR   WORKDIR/qualified.json + shelf -> WORKDIR/arena/<category>/shortlist.json
  python3 shelf.py admit WORKDIR     arena fits + admission rules -> shelf.json (new entries, ranks, removals)
  python3 shelf.py diff WORKDIR      compare shelf.json with the last committed version -> shelf.json "changes"
  python3 shelf.py reject WORKDIR ID REASON   remember a failed review (skipped until the folder changes)

reverify.json  {"<id>": {"decision": "pass"|"fail", "reason": "..."}} for skills whose folder changed
qualified.json [ <full skill entry, see SKILL.md>, ... ]  challengers that passed the gate and the scorecard
mine.json      [ <full skill entry + tested_on>, ... ]   the owner's skills that passed the gate
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shelf_common import (  # noqa: E402
    ROOT, SHELF, GitHub, Snapshot, github_token, load_shelf, load_sources, load_state, safe_name, save_shelf,
    save_state, skill_id,
)
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
from sitekit.arena import ArenaError, beats_both_ways, fit  # noqa: E402

TODAY = date.today().isoformat()


def load(p: Path):
    return json.loads(p.read_text())


# ------------------------------------------------------------------ verify
def verify(work: Path) -> None:
    src, shelf = load_sources(), load_shelf()
    gh = GitHub(github_token())
    reread = src["shelf"]["reread_days"]
    rows, snaps = [], {}
    entries = [("listed", s) for s in shelf["skills"]] + [("mine", m) for m in shelf.get("mine", [])]
    known_mine = {m["id"] for m in shelf.get("mine", [])}
    for m in src.get("mine", []):
        sid = skill_id(m["repo"], m["path"])
        if sid not in known_mine:
            entries.append(("mine-new", {"id": sid, "repo": m["repo"], "path": m["path"], "tree": None}))
    for kind, s in entries:
        row = {"id": s["id"], "kind": kind, "repo": s["repo"], "path": s["path"], "pinned_tree": s.get("tree")}
        try:
            snap = snaps.get(s["repo"]) or Snapshot(gh, s["repo"])
            snaps[s["repo"]] = snap
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            row["status"] = "missing" if "404" in msg else "error"
            row["detail"] = msg[:120]
            rows.append(row)
            continue
        tree = snap.subtree(s["path"])
        row.update({"commit": snap.commit, "tree": tree, "license": snap.license, "stars": snap.meta["stargazers_count"]})
        if snap.meta["archived"]:
            row["status"] = "archived"
        elif snap.meta.get("private"):
            row["status"] = "missing"
        elif tree is None:
            row["status"] = "missing"
            row["detail"] = "folder no longer exists"
        elif not snap.license and kind == "listed":
            row["status"] = "unlicensed"
        elif kind == "mine-new":
            row["status"] = "new"
        elif tree != s.get("tree"):
            row["status"] = "changed"
        else:
            row["status"] = "unchanged"
        last = (s.get("review") or {}).get("date")
        row["reread_due"] = bool(last and date.fromisoformat(last) <= date.today() - timedelta(days=reread))
        if kind.startswith("mine") and not snap.license:
            row["warning"] = "no licence detected in the repo"
        rows.append(row)
    (work / "verify.json").write_text(json.dumps(rows, indent=1))
    for r in rows:
        extra = " (re-read due)" if r.get("reread_due") else ""
        warn = f"  ! {r['warning']}" if r.get("warning") else ""
        print(f"{r['status']:<10} {r['kind']:<8} {r['id']}{extra}{warn}")
    print(f"{len(rows)} checked -> {work / 'verify.json'}")


def apply(work: Path) -> None:
    """Fold verify results into shelf.json. Changed folders need a reverify.json decision first."""
    shelf, rows = load_shelf(), {r["id"]: r for r in load(work / "verify.json")}
    decisions = load(work / "reverify.json") if (work / "reverify.json").exists() else {}
    keep, removed = [], shelf.get("removed", [])
    for s in shelf["skills"]:
        r = rows.get(s["id"])
        if not r or r["status"] == "error":
            keep.append(s)                      # transient failure: change nothing, review date untouched
            continue
        if r["status"] in ("missing", "archived", "unlicensed"):
            removed.append({"id": s["id"], "name": s["name"], "date": TODAY, "reason": f"repo or folder {r['status']}", "security": False})
            continue
        if r["status"] == "changed" or r.get("reread_due"):
            d = decisions.get(s["id"])
            if not d:
                sys.exit(f"{s['id']} is {r['status']}{' (re-read due)' if r.get('reread_due') else ''}: "
                         "audit it, read it in full, and record a decision in reverify.json")
            if d["decision"] == "fail":
                removed.append({"id": s["id"], "name": s["name"], "date": TODAY, "reason": d["reason"][:140], "security": True})
                continue
            if r["status"] == "changed":
                s["status"] = "updated"
            s.update({"commit": r["commit"], "tree": r["tree"]})
            s["review"] = {**s.get("review", {}), "date": TODAY}
        s["last_checked"] = TODAY
        s["stars"] = r.get("stars", s.get("stars"))
        keep.append(s)
    shelf["skills"], shelf["removed"] = keep, removed
    save_shelf(shelf)
    print(f"{len(keep)} listed after verification; {len(removed)} in removed")


# ------------------------------------------------------------------ contest
def contest(work: Path) -> None:
    src, shelf = load_sources(), load_shelf()
    cap, weekly = src["shelf"]["per_category"], src["shelf"]["challengers_per_week"]
    qualified = load(work / "qualified.json")
    launch = subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", f"HEAD:{SHELF.relative_to(ROOT).as_posix()}"],
                            capture_output=True).returncode != 0
    if launch:
        print("first run: no published shelf, so every qualifier competes for the seats")
    plan = {}
    for cat in src["categories"]:
        incumbents = sorted([s for s in shelf["skills"] if s["category"] == cat], key=lambda s: s.get("rank", 99))
        listed_ids = {s["id"] for s in shelf["skills"]}
        challengers = sorted([q for q in qualified if q["category"] == cat and q["id"] not in listed_ids],
                             key=lambda q: -q.get("score", 0))
        # while seats are empty, admit enough challengers that seats are still contested;
        # on the first run (nothing published yet) every qualifier competes
        take = len(challengers) if launch else max(weekly, cap - len(incumbents) + weekly)
        challengers = challengers[:take]
        entrants = incumbents + challengers
        if not challengers:
            plan[cat] = {"mode": "no-challengers", "incumbents": [s["id"] for s in incumbents]}
            continue
        if len(entrants) <= cap and len(challengers) == 1 and not incumbents:
            plan[cat] = {"mode": "admit-all", "incumbents": [], "challengers": [c["id"] for c in challengers]}
            continue
        d = work / "arena" / cat
        d.mkdir(parents=True, exist_ok=True)
        short = [{"id": s["id"], "kind": "skill", "category": cat, "title": f"{s['name']} ({s['repo']})",
                  "url": f"https://github.com/{s['repo']}/tree/{s['commit']}/{s['path']}",
                  "brief": s.get("brief") or f"{s['what']} {s['why']} Caveat: {s.get('watch_out', 'none')}",
                  "incumbent": s in incumbents} for s in entrants]
        (d / "shortlist.json").write_text(json.dumps(short, indent=1))
        plan[cat] = {"mode": "arena", "incumbents": [s["id"] for s in incumbents], "challengers": [c["id"] for c in challengers]}
    (work / "contest.json").write_text(json.dumps(plan, indent=1))
    for cat, p in plan.items():
        n = len(p.get("incumbents", [])) + len(p.get("challengers", []))
        pairs = n * (n - 1) if p["mode"] == "arena" else 0
        print(f"{cat:<18} {p['mode']:<15} {len(p.get('incumbents', []))} listed + {len(p.get('challengers', []))} new  {pairs} ordered pairs")


# ------------------------------------------------------------------ admit
def admit(work: Path) -> None:
    src, shelf = load_sources(), load_shelf()
    cap = src["shelf"]["per_category"]
    plan = load(work / "contest.json")
    qualified = {q["id"]: q for q in load(work / "qualified.json")}
    listed = {s["id"]: s for s in shelf["skills"]}
    new_skills, removed, panel_used, comparisons, consistency = [], shelf.get("removed", []), False, 0, {}

    for cat, p in plan.items():
        incumbents = [listed[i] for i in p.get("incumbents", [])]
        challengers = [qualified[i] for i in p.get("challengers", [])]
        if p["mode"] in ("no-challengers", "admit-all"):
            order = incumbents + challengers
        else:
            try:
                f = fit(work / "arena" / cat)
            except ArenaError as e:
                sys.exit(f"{cat}: {e}")
            panel_used = True
            comparisons += f["comparisons"]
            consistency[cat] = f["order_consistency"]
            score = {r["id"]: r["score"] for r in f["ranking"]}
            seats = list(incumbents)
            ranked_ch = sorted(challengers, key=lambda c: -score[c["id"]])
            # 1. fill empty seats in rank order
            while len(seats) < cap and ranked_ch:
                seats.append(ranked_ch.pop(0))
            # 2. remaining challengers, strongest first, against the weakest remaining original incumbent
            originals = sorted([s for s in seats if s in incumbents], key=lambda s: score[s["id"]])
            for ch in ranked_ch:
                if not originals:
                    break
                weakest = originals[0]
                if score[ch["id"]] > score[weakest["id"]] and beats_both_ways(f, ch["id"], weakest["id"]):
                    seats[seats.index(weakest)] = ch
                    originals.pop(0)
                    removed.append({"id": weakest["id"], "name": weakest["name"], "date": TODAY,
                                    "reason": f"lost its seat to {ch['name']} in the arena", "security": False})
            order = sorted(seats, key=lambda s: (-score[s["id"]], s["id"]))
        for rank, s in enumerate(order, 1):
            s = dict(s)
            s["rank"] = rank
            if s["id"] in qualified and s["id"] not in listed:
                s.update({"status": "new", "since": TODAY})
            s["last_checked"] = TODAY
            s.pop("score", None)
            s.pop("brief", None)
            new_skills.append(s)

    shelf["skills"] = new_skills
    shelf["removed"] = removed
    if (work / "mine.json").exists():           # the owner's entries, written after their full read
        shelf["mine"] = load(work / "mine.json")
    if panel_used:
        shelf["panel"] = {**(shelf.get("panel") or {}), "consistency": consistency}
    shelf["stats"] = {**shelf.get("stats", {}), "comparisons": comparisons}
    save_shelf(shelf)
    print(f"{len(new_skills)} skills on the shelf; {comparisons} comparisons; consistency {consistency}")


# ------------------------------------------------------------------ diff
def diff(work: Path) -> None:
    src, shelf = load_sources(), load_shelf()
    rel = SHELF.relative_to(ROOT).as_posix()
    r = subprocess.run(["git", "-C", str(ROOT), "show", f"HEAD:{rel}"], capture_output=True, text=True)
    base = json.loads(r.stdout) if r.returncode == 0 else {"skills": [], "mine": []}
    old = {s["id"]: s for s in base.get("skills", [])}
    new = {s["id"]: s for s in shelf["skills"]}
    changes = []
    for sid, s in new.items():
        if sid not in old:
            changes.append({"type": "added", "id": sid, "name": s["name"], "reason": f"joined {src['categories'][s['category']]['label']}"})
        elif s.get("tree") != old[sid].get("tree"):
            changes.append({"type": "updated", "id": sid, "name": s["name"], "reason": "re-reviewed after an upstream change"})
        elif s.get("rank") != old[sid].get("rank"):
            changes.append({"type": "moved", "id": sid, "name": s["name"], "reason": f"rank {old[sid].get('rank')} → {s.get('rank')}"})
    removed_today = {x["id"]: x for x in shelf.get("removed", []) if x["date"] == TODAY}
    for sid, s in old.items():
        if sid not in new:
            x = removed_today.get(sid, {})
            changes.append({"type": "removed", "id": sid, "name": s["name"], "reason": x.get("reason", "removed")})
    cutoff = (date.today() - timedelta(days=src["shelf"]["removed_days"])).isoformat()
    shelf["removed"] = [x for x in shelf.get("removed", []) if x["date"] >= cutoff]
    shelf["changes"] = changes
    shelf["updated"] = TODAY
    save_shelf(shelf)
    print(f"{len(changes)} changes vs last commit ({'no baseline: first run' if r.returncode else 'HEAD'})")
    for c in changes:
        print(f"  {c['type']:<8} {c['name']}: {c['reason']}")


def reject(work: Path, sid: str, reason: str) -> None:
    audit = work / "audit" / f"{safe_name(sid)}.json"
    if not audit.exists():
        sys.exit(f"no audit for {sid}; run audit.py first")
    a = load(audit)
    state = load_state()
    state["rejected"][sid] = {"tree": a["tree"], "commit": a["commit"], "reason": reason[:200], "date": TODAY}
    save_state(state)
    print(f"remembered rejection of {sid} @ {a['tree'][:12]}")


if __name__ == "__main__":
    commands = {"verify": verify, "apply": apply, "contest": contest, "admit": admit, "diff": diff}
    if len(sys.argv) == 5 and sys.argv[1] == "reject":
        reject(Path(sys.argv[2]), sys.argv[3], sys.argv[4])
    elif len(sys.argv) == 3 and sys.argv[1] in commands:
        commands[sys.argv[1]](Path(sys.argv[2]))
    else:
        sys.exit(__doc__)
