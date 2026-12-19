"""Tech Inbox paths and state. Generic helpers live in .claude/lib/sitekit/common.py."""
from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
from sitekit.common import (  # noqa: E402,F401  re-exported for the tech-inbox scripts
    ROOT, SITE, UA, GitHub, Truncated, fetch, github_token, keyword_regex, norm_url, now, parse_date, strip_html,
)

INBOX = ROOT / "tech-inbox"                         # published pages
DATA = INBOX / "data"                               # issue JSON + state
STATE = DATA / "state.json"


def load_sources() -> dict:
    with open(SKILL / "sources.toml", "rb") as f:
        return tomllib.load(f)


def load_state() -> dict:
    if STATE.exists():
        state = json.loads(STATE.read_text())
    else:
        state = {}
    state.setdefault("published", {})   # normalized url -> issue date
    state.setdefault("stars", {})       # owner/repo -> {date: stars}
    return state


def save_state(state: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
