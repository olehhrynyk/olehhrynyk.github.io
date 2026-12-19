#!/usr/bin/env python3
"""Cross-lab pairwise arena, shared by Tech Inbox and Skill Shelf.

Two advocates (models from different labs) write a case for and against every item;
`blind` hides who wrote what; a judge from a third lab rules on every pair in two separate
runs, one per order; `fit` turns the verdicts into a Bradley-Terry ranking.

  python3 arena.py pairs WORKDIR   shortlist.json -> pairs.json, pairs-a.json, pairs-b.json
  python3 arena.py blind WORKDIR   shortlist.json + advocate-*.json -> dossier.json, blind-key.json
  python3 arena.py fit WORKDIR     shortlist.json + pairs.json + judge-*.json -> fit.json

shortlist.json     [{"id", "title", ...}, ...]
advocate-<n>.json  {"advocate": "<n>", "items": [{"id", "for", "against"}]}
judge-<run>.json   {"judge": "<name>", "verdicts": [{"pair": "p001", "winner": "A"|"B"|"tie", "why": "..."}]}

`fit` is strict: every verdict must name a known pair and a valid winner, and each judge must
rule on every pair exactly once across its runs. Re-running a judge overwrites its file.
"""
from __future__ import annotations

import itertools
import json
import random
import sys
from collections import defaultdict
from pathlib import Path


class ArenaError(Exception):
    pass


def load(p: Path):
    return json.loads(p.read_text())


def make_pairs(work: Path) -> None:
    ids = [s["id"] for s in load(work / "shortlist.json")]
    if len(set(ids)) != len(ids):
        raise ArenaError("shortlist ids must be unique")
    rng = random.Random(work.name)
    first, second = [], []
    for x, y in itertools.combinations(ids, 2):
        a, b = (x, y) if rng.random() < 0.5 else (y, x)
        first.append((a, b))
        second.append((b, a))
    rng.shuffle(first)
    rng.shuffle(second)
    out_a = [{"pair": f"p{i:03d}", "a": a, "b": b} for i, (a, b) in enumerate(first, 1)]
    out_b = [{"pair": f"p{i:03d}", "a": a, "b": b} for i, (a, b) in enumerate(second, len(first) + 1)]
    (work / "pairs.json").write_text(json.dumps(out_a + out_b, indent=1))
    (work / "pairs-a.json").write_text(json.dumps(out_a, indent=1))
    (work / "pairs-b.json").write_text(json.dumps(out_b, indent=1))
    print(f"{len(ids)} items -> {len(out_a) + len(out_b)} ordered pairs "
          f"({len(out_a)} in pairs-a.json, {len(out_b)} reversed in pairs-b.json)")


def blind(work: Path) -> None:
    items = load(work / "shortlist.json")
    ids = {s["id"] for s in items}
    advocates = {}
    for f in sorted(work.glob("advocate-*.json")):
        a = load(f)
        cases = {c["id"]: c for c in a["items"]}
        missing = ids - set(cases)
        if missing:
            raise ArenaError(f"{f.name}: no case for {sorted(missing)}")
        advocates[a["advocate"]] = cases
    if len(advocates) < 2:
        raise ArenaError("need at least two advocate-*.json files")
    rng = random.Random(work.name + "/blind")
    dossier, key = [], {}
    for s in items:
        names = list(advocates)
        rng.shuffle(names)
        key[s["id"]] = {f"Advocate {n}": name for n, name in enumerate(names, 1)}
        dossier.append({**s, "cases": [
            {"label": f"Advocate {n}", "for": advocates[name][s["id"]]["for"], "against": advocates[name][s["id"]]["against"]}
            for n, name in enumerate(names, 1)]})
    (work / "dossier.json").write_text(json.dumps(dossier, indent=1))
    (work / "blind-key.json").write_text(json.dumps(key, indent=1))
    print(f"{len(items)} items x {len(advocates)} advocates ({', '.join(advocates)}) -> {work / 'dossier.json'}")


def bradley_terry(ids: list[str], games: list[tuple[str, str, float]], iters: int = 500) -> dict[str, float]:
    """games: (a, b, score_a) with score_a in {1, 0.5, 0}. One virtual draw per item keeps zero-win items finite."""
    wins = defaultdict(float)
    n = defaultdict(float)
    for a, b, s in games:
        wins[a] += s
        wins[b] += 1 - s
        n[a, b] += 1
        n[b, a] += 1
    p = {i: 1.0 for i in ids}
    for _ in range(iters):
        new = {}
        for i in ids:
            denom = sum(n[i, j] / (p[i] + p[j]) for j in ids if j != i and n[i, j]) + 2 / (p[i] + 1)
            new[i] = (wins[i] + 1) / denom
        total = sum(new.values())
        p = {i: v * len(ids) / total for i, v in new.items()}
    return p


def fit(work: Path) -> dict:
    """Validate all judge files, fit Bradley-Terry and return ranking, head-to-head and consistency."""
    items = {s["id"]: s for s in load(work / "shortlist.json")}
    pairs = {p["pair"]: p for p in load(work / "pairs.json")}
    judges = sorted(work.glob("judge-*.json"))
    if not judges:
        raise ArenaError(f"no judge-*.json files in {work}")

    seen: dict[str, dict[str, str]] = defaultdict(dict)      # judge -> pair -> file
    games, errors = [], []
    oriented: dict[str, dict[tuple, list]] = defaultdict(dict)
    for jf in judges:
        j = load(jf)
        name = j.get("judge") or jf.stem
        for v in j.get("verdicts", []):
            pid, w = v.get("pair"), v.get("winner")
            if pid not in pairs:
                errors.append(f"{jf.name}: unknown pair {pid!r}")
                continue
            if w not in ("A", "B", "tie"):
                errors.append(f"{jf.name}: {pid} has invalid winner {w!r}")
                continue
            if pid in seen[name]:
                errors.append(f"{jf.name}: {pid} already judged in {seen[name][pid]}")
                continue
            seen[name][pid] = jf.name
            a, b = pairs[pid]["a"], pairs[pid]["b"]
            s = {"A": 1.0, "B": 0.0, "tie": 0.5}[w]
            games.append((a, b, s))
            key = tuple(sorted((a, b)))
            oriented[name].setdefault(key, []).append(s if a == key[0] else 1 - s)
    for name, got in seen.items():
        missing = sorted(set(pairs) - set(got))
        if missing:
            errors.append(f"judge {name}: no verdict for {len(missing)} pairs ({', '.join(missing[:5])}...)")
    if errors:
        raise ArenaError("invalid verdicts:\n  " + "\n  ".join(errors))

    consistency = {}
    for name, o in oriented.items():
        both = [v for v in o.values() if len(v) == 2]
        consistency[name] = round(sum(v[0] == v[1] for v in both) / len(both), 2) if both else None
    # head-to-head: for each unordered pair, the first id's score in every ruling (all judges)
    h2h = defaultdict(list)
    for o in oriented.values():
        for key, scores in o.items():
            h2h[key].extend(scores)

    p = bradley_terry(list(items), games)
    ranked = sorted(items.values(), key=lambda s: (-p[s["id"]], s["id"]))
    result = {
        "comparisons": len(games),
        "judges": {n: len(v) for n, v in seen.items()},
        "order_consistency": consistency,
        "ranking": [{"rank": r, "id": s["id"], "score": round(p[s["id"]], 3), **{k: s[k] for k in ("kind", "category", "title") if k in s}}
                    for r, s in enumerate(ranked, 1)],
        "h2h": [{"x": k[0], "y": k[1], "x_scores": v} for k, v in sorted(h2h.items())],
    }
    (work / "fit.json").write_text(json.dumps(result, indent=1))
    return result


def beats_both_ways(fit_result: dict, x: str, y: str) -> bool:
    """True if x won every ruling against y (both orders)."""
    for row in fit_result["h2h"]:
        if {row["x"], row["y"]} == {x, y}:
            scores = row["x_scores"] if row["x"] == x else [1 - s for s in row["x_scores"]]
            return len(scores) >= 2 and all(s == 1.0 for s in scores)
    return False


def main() -> None:
    commands = {"pairs": make_pairs, "blind": blind, "fit": fit}
    if len(sys.argv) != 3 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    try:
        commands[sys.argv[1]](Path(sys.argv[2]))
    except ArenaError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
