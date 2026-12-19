"""Skill Shelf paths, config and GitHub snapshot helpers. Generic helpers live in .claude/lib/sitekit."""
from __future__ import annotations

import json
import os
import re
import sys
import tomllib
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
from sitekit.common import ROOT, SITE, GitHub, Truncated, fetch, github_token, keyword_regex, now  # noqa: E402,F401

PAGE_DIR = ROOT / "skill-shelf"                     # published page
SHELF = PAGE_DIR / "data" / "shelf.json"            # the renderer's only input (public)
# Private state (rejections, cached reviews) stays out of the public repo.
STATE_DIR = Path(os.environ.get("SKILL_SHELF_STATE", Path.home() / ".local" / "state" / "skill-shelf"))
STATE = STATE_DIR / "state.json"
AGENTS = ["claude-code", "codex", "gemini-cli", "antigravity", "cursor", "copilot"]


def load_sources() -> dict:
    with open(SKILL / "sources.toml", "rb") as f:
        return tomllib.load(f)


def load_shelf() -> dict:
    if SHELF.exists():
        return json.loads(SHELF.read_text())
    return {"updated": None, "note": "", "panel": None, "stats": {}, "changes": [], "skills": [], "mine": [], "removed": []}


def save_shelf(shelf: dict) -> None:
    SHELF.parent.mkdir(parents=True, exist_ok=True)
    SHELF.write_text(json.dumps(shelf, indent=1, ensure_ascii=False) + "\n")


def load_state() -> dict:
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    state.setdefault("rejected", {})     # skill id -> {tree, reason, date}
    return state


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")


def skill_id(repo: str, path: str) -> str:
    return f"{repo}:{path}"


def safe_name(sid: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "__", sid)


def category_matchers(src: dict) -> dict[str, re.Pattern]:
    return {cat: keyword_regex(c["keywords"]) for cat, c in src["categories"].items()}


def guess_category(text: str, matchers: dict[str, re.Pattern]) -> tuple[str | None, dict[str, int]]:
    hits = {cat: len(set(m.findall(text.lower()))) for cat, m in matchers.items()}
    best = max(hits, key=hits.get)
    return (best if hits[best] else None), {k: v for k, v in hits.items() if v}


# ------------------------------------------------------------------ GitHub snapshots
class Snapshot:
    """One repo pinned to one commit: metadata plus the full recursive tree."""

    def __init__(self, gh: GitHub, repo: str):
        meta = gh.get(f"/repos/{repo}")
        self.repo = meta["full_name"]
        self.meta = meta
        branch = meta["default_branch"]
        c = gh.get(f"/repos/{self.repo}/commits/{branch}")
        self.commit = c["sha"]
        self.root_tree = c["commit"]["tree"]["sha"]
        t = gh.get(f"/repos/{self.repo}/git/trees/{self.commit}?recursive=1")
        self.truncated = bool(t.get("truncated"))
        self.entries = t["tree"]
        self.by_path = {e["path"]: e for e in self.entries}

    @property
    def license(self) -> str | None:
        lic = self.meta.get("license") or {}
        return lic.get("spdx_id") if lic.get("spdx_id") not in (None, "NOASSERTION") else (lic.get("name") or None)

    def folder_license(self, path: str, frontmatter: dict | None = None) -> str | None:
        """Licence for one skill folder: frontmatter `license`, else the nearest LICENSE file from the folder
        up to the repo root (plugin repos license per plugin), else the repo's detected licence."""
        fm = (frontmatter or {}).get("license", "").strip()
        if fm and len(fm) <= 40 and " " not in fm:
            return fm
        parts = [] if path == "." else path.split("/")
        for depth in range(len(parts), -1, -1):
            prefix = "/".join(parts[:depth])
            prefix = prefix + "/" if prefix else ""
            for e in self.entries:
                if e["type"] == "blob" and re.match(re.escape(prefix) + r"(LICEN[CS]E|COPYING)(\.\w+)?$", e["path"], re.I):
                    if depth == 0 and self.license:
                        return self.license
                    return "see LICENSE in folder" if depth == len(parts) else f"see {e['path']}"
        if fm:
            return "see licence terms in SKILL.md"
        return self.license

    def skill_paths(self) -> list[str]:
        out = []
        for e in self.entries:
            if e["type"] == "blob" and (e["path"] == "SKILL.md" or e["path"].endswith("/SKILL.md")):
                out.append(e["path"].rsplit("/", 1)[0] if "/" in e["path"] else ".")
        return out

    def subtree(self, path: str) -> str | None:
        if path == ".":
            return self.root_tree
        e = self.by_path.get(path)
        return e["sha"] if e and e["type"] == "tree" else None

    def files(self, path: str) -> list[dict]:
        prefix = "" if path == "." else path + "/"
        return [e for e in self.entries if e["type"] != "tree" and e["path"].startswith(prefix)]

    def summary(self) -> dict:
        m = self.meta
        return {"repo": self.repo, "commit": self.commit, "stars": m["stargazers_count"], "forks": m["forks_count"],
                "license": self.license, "archived": m["archived"], "fork": m["fork"], "pushed": m["pushed_at"][:10],
                "created": m["created_at"][:10], "description": m.get("description") or "", "truncated": self.truncated}


def parse_frontmatter(text: str) -> tuple[dict, bool]:
    """Flat `key: value` frontmatter. Returns (fields, complex) where complex means 'needs a human read'."""
    if not text.startswith("---"):
        return {}, False
    end = text.find("\n---", 3)
    if end < 0:
        return {}, True
    fields, complex_, key = {}, False, None
    for line in text[3:end].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if m:
            key, val = m[1], m[2].strip()
            if val in ("|", ">", "|-", ">-", ""):
                fields[key] = ""
                complex_ = complex_ or val == ""
            else:
                fields[key] = val.strip("\"'")
        elif key and line.startswith((" ", "\t")):
            fields[key] = (fields.get(key, "") + " " + line.strip()).strip()
        else:
            complex_ = True
    return fields, complex_
