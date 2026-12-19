"""Generic helpers shared by the site's curation skills. Standard library only."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[3]          # the site repo (.claude/lib/sitekit/ -> repo)
SITE = "https://olehhrynyk.github.io"
UA = "Mozilla/5.0 (compatible; tech-inbox-reader/1.0)"
TRACKING = re.compile(r"^(utm_|ref$|ref_src$|source$|mc_|fbclid$|gclid$|s$)")


class Truncated(Exception):
    """A download hit its size limit, so the content is incomplete."""


def norm_url(url: str) -> str:
    """Canonical form used for de-duplication across sources and weeks."""
    p = urlsplit(url.strip())
    host = p.netloc.lower().removeprefix("www.")
    query = urlencode([(k, v) for k, v in parse_qsl(p.query) if not TRACKING.match(k)])
    path = p.path.rstrip("/") or "/"
    return urlunsplit(("https", host, path, query, ""))


def fetch(url: str, headers: dict | None = None, timeout: int = 20, limit: int = 5_000_000,
          strict: bool = False) -> bytes:
    """GET a URL. With strict=True, raise Truncated instead of silently returning a partial body."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        if strict:
            raise Truncated(url)
        data = data[:limit]
    return data


def parse_date(text: str | None) -> datetime | None:
    if not text:
        return None
    text = text.strip()
    for parse in (parsedate_to_datetime, lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))):
        try:
            d = parse(text)
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError, IndexError):
            continue
    return None


def strip_html(text: str, limit: int = 400) -> str:
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", text or "", flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&nbsp;|&#160;", " ", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"&(lt|gt|quot|#39|#8217|#8220|#8221);", lambda m: {"lt": "<", "gt": ">", "quot": '"', "#39": "'", "#8217": "'", "#8220": '"', "#8221": '"'}[m[1]], text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def now() -> datetime:
    return datetime.now(timezone.utc)


def keyword_regex(words: list[str]) -> re.Pattern:
    """Whole-word, case-insensitive match. A trailing * makes a word a prefix ("fine-tun*")."""
    parts = [rf"\b{re.escape(w[:-1])}" if w.endswith("*") else rf"\b{re.escape(w)}\b" for w in words]
    return re.compile("|".join(parts), re.I)


# ------------------------------------------------------------------ GitHub
API = "https://api.github.com"


def github_token() -> str | None:
    t = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if t:
        return t
    try:
        r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


class GitHub:
    """Minimal REST client. Callers pace search requests with .search_pause / .code_search_pause."""

    def __init__(self, tok: str | None = None):
        self.headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if tok:
            self.headers["Authorization"] = f"Bearer {tok}"
        self.authed = bool(tok)
        self.pause = 2.2 if tok else 6.5          # repo search: 30/min with a token, 10/min without
        self.code_search_pause = 6.5              # code search: 10/min, token required

    def get(self, path: str) -> dict:
        return json.loads(fetch(API + path, self.headers, timeout=30, limit=20_000_000, strict=True))

    def raw(self, repo: str, ref: str, path: str, limit: int = 2_000_000) -> bytes:
        """File bytes at an exact ref, via raw.githubusercontent.com (no API quota). Raises Truncated."""
        url = f"https://raw.githubusercontent.com/{repo}/{ref}/{quote(path)}"
        return fetch(url, timeout=30, limit=limit, strict=True)

    def sleep_search(self) -> None:
        time.sleep(self.pause)
