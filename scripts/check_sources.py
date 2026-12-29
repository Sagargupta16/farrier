#!/usr/bin/env python3
"""Are the pages behind the checklist still there, and do they still say what we cite?

usage: check_sources.py [--write]
  Reads every page in skills/fix/references/sources.json and looks for its `expect` phrases.
  --write  record the result: a new `checked` date once a month or when something changed, and
           `gone` with the phrases that are no longer on the page

exit codes: 0 every phrase found; 1 a page or a phrase is gone; 2 the list is unreadable
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import html
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

LIST = Path(__file__).resolve().parent.parent / "skills" / "fix" / "references" / "sources.json"
AGENT = "Mozilla/5.0 (compatible; source-check)"
REFRESH_DAYS = 28


def plain(text: str) -> str:
    text = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", " ", text)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"[`*_]|\]\([^)]*\)|\[", "", text)
    text = text.translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2011: "-", 0xA0: " "})
    return re.sub(r"\s+", " ", text).lower()


def read(url: str) -> tuple[str, str]:
    """(page text, error). The docs and GitHub have a plain version of each page."""
    if url.startswith("https://code.claude.com/docs/"):
        url += ".md"
    url = re.sub(r"^https://github\.com/([^/]+/[^/]+)/blob/", r"https://raw.githubusercontent.com/\1/", url)
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/html,text/markdown,*/*"})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=40) as r:
                return plain(r.read().decode("utf-8", "replace")), ""
        except urllib.error.HTTPError as e:
            error = f"HTTP {e.code}"
            if e.code < 500:
                break
        except (OSError, ValueError) as e:
            error = type(e).__name__
    return "", error


def check(source: dict) -> tuple[list[str], str]:
    text, error = read(source["url"])
    if error in ("HTTP 404", "HTTP 410"):
        return ["the page itself"], ""
    if error:
        return [], error
    return [x for x in source["expect"] if plain(x).strip() not in text], ""


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true", help="record the result in sources.json")
    a = ap.parse_args()
    try:
        data = json.loads(LIST.read_text(encoding="utf-8"))
        sources = data["sources"]
    except (OSError, ValueError, KeyError) as e:
        print(f"{LIST}: {e}", file=sys.stderr)
        return 2
    today = dt.date.today()
    with cf.ThreadPoolExecutor(8) as pool:
        results = list(pool.map(check, sources))
    unread = gone = 0
    for source, (missing, error) in zip(sources, results):
        state = f"not read: {error}" if error else f"gone: {missing}" if missing else f"{len(source['expect'])} phrases found"
        print(f"{source['id']:24} {state}")
        unread, gone = unread + bool(error), gone + bool(missing)
        if error:
            continue  # a site that blocks scripts says nothing about its text
        old = (today - dt.date.fromisoformat(source["checked"])).days
        if missing != source.get("gone", []) or old >= REFRESH_DAYS:
            source["checked"] = today.isoformat()
            source.pop("gone", None)
            if missing:
                source["gone"] = missing
    if a.write:
        LIST.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print(f"verdict: {'attention' if gone or unread else 'ok'} | {len(sources) - gone - unread} of {len(sources)} sources still say it, {gone} changed, {unread} not read")
    return 1 if gone or unread else 0


if __name__ == "__main__":
    sys.exit(main())
