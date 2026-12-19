#!/usr/bin/env python3
"""Tech Inbox arena: the shared cross-lab arena (.claude/lib/sitekit/arena.py) plus the issue's mix rule.

  python3 arena.py pairs WORKDIR    every pair in both orders, split into pairs-a.json / pairs-b.json
  python3 arena.py blind WORKDIR    advocates' cases shuffled into dossier.json
  python3 arena.py score WORKDIR    validate verdicts, fit Bradley-Terry, pick the top 5 -> ranking.json

Mix rule: top 5 with >=1 repo, >=1 non-repo and <=2 per category.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
from sitekit.arena import ArenaError, blind, fit, load, make_pairs  # noqa: E402

PICKS, PER_CATEGORY = 5, 2


def select(ranked: list[dict]) -> list[dict]:
    def ok(chosen: list[dict], item: dict) -> bool:
        return sum(c["category"] == item["category"] for c in chosen) < PER_CATEGORY

    chosen: list[dict] = []
    for item in ranked:
        if ok(chosen, item):
            chosen.append(item)
        if len(chosen) == PICKS:
            break

    for want_repo in (True, False):
        if any((c["kind"] == "repo") == want_repo for c in chosen):
            continue
        for victim in reversed(chosen):                     # lowest-ranked of the over-represented kind
            rest = [c for c in chosen if c is not victim]
            pick = next((r for r in ranked if r not in chosen and (r["kind"] == "repo") == want_repo and ok(rest, r)), None)
            if pick:
                chosen = sorted(rest + [pick], key=ranked.index)
                break
    return chosen


def score(work: Path) -> None:
    result = fit(work)
    items = {s["id"]: s for s in load(work / "shortlist.json")}
    ranked = [items[r["id"]] for r in result["ranking"]]
    result["selected"] = [s["id"] for s in select(ranked)]
    (work / "ranking.json").write_text(json.dumps(result, indent=1))
    for row in result["ranking"]:
        mark = "*" if row["id"] in result["selected"] else " "
        print(f"{mark} {row['rank']:>2}  {row['score']:6.3f}  {row['kind']:<7} {row['category']:<18} {row['title'][:70]}")
    print(f"{result['comparisons']} comparisons, order consistency {result['order_consistency']} -> {work / 'ranking.json'}")


if __name__ == "__main__":
    commands = {"pairs": make_pairs, "blind": blind, "score": score}
    if len(sys.argv) != 3 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    try:
        commands[sys.argv[1]](Path(sys.argv[2]))
    except ArenaError as e:
        sys.exit(str(e))
