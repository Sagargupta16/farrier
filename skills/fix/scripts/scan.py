"""The checks a program can do on its own. Everything here can be shown with a file and a line."""

from __future__ import annotations

import datetime as dt
import itertools
import json
import os
import re
import shlex
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

from layout import Item, always_loaded, config_dir, frontmatter, git, read, split_list, walk

LEVELS = ("risk", "broken", "conflict", "stale", "heavy", "look")
LINES_MAX = 200  # CLAUDE.md target and the part of MEMORY.md that loads
INDEX_BYTES = 25 * 1024
LISTING_MAX = 1536  # a skill's description and when_to_use, cut after this
OLD_DAYS = 90

SECRETS = {
    "an API key (sk-...)": r"\bsk-[A-Za-z0-9_-]{24,}",
    "a GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{50,})",
    "an AWS access key id": r"\bAKIA[0-9A-Z]{16}\b",
    "a Slack token": r"\bxox[baprs]-[A-Za-z0-9-]{12,}",
    "a Google API key": r"\bAIza[0-9A-Za-z_-]{35}\b",
    "an npm token": r"\bnpm_[A-Za-z0-9]{36}\b",
    "a private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "a signed token (JWT)": r"\beyJ[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}\.",
}
# Tools of one family: telling the agent to use two of them is a contradiction.
FAMILIES = {
    "Node package manager": ("npm", "yarn", "pnpm", "bun"),
    "Python package manager": ("pip", "poetry", "pipenv", "uv", "conda"),
    "JavaScript test runner": ("jest", "vitest", "mocha"),
    "indentation": ("tabs", "spaces"),
    "main branch name": ("main branch", "master branch"),
}
NOT_BEFORE = re.compile(
    r"(?:\b(?:not|never|no|avoid|without|over|than|of|from|instead|rather|don't|do not|stop using)\b[\s`\"'*]*)$",
    re.I,
)
SAYS_USE = re.compile(r"\b(use|uses|using|prefer|run|with|always|install)\b", re.I)
GONE = re.compile(
    r"\b(gone|removed|deleted|no longer|does not exist|doesn't exist|used to|old|former|formerly|retired|renamed|moved|was|were|missing|e\.g\.|for example|such as|create|creates|write|writes|generated|optional|branch|save|saves|saved|store|stores|stored|output)\b",
    re.I,
)
CAPS = re.compile(
    r"\b(?:MUST(?: NOT)?|NEVER|ALWAYS|IMPORTANT|CRITICAL|WARNING|DO NOT|MANDATORY)\b"
)
LINK = re.compile(r"\[[^\]\n]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
SPAN = re.compile(r"`([^`\n]+)`")
IMPORT = re.compile(r"(?:^|\s)@([~.\w/][^\s`,;)\"']*)")
# Files a tool makes when it is set up, and folders that come and go: their absence says nothing.
ELSEWHERE = re.compile(
    r"^~[/\\]\.(?:aws|azure|config|docker|kube|netrc|npmrc|pypirc|ssh)\b|(?:^|[/\\])(?:\.?te?mp|\.scratch|scratch|output|outputs|dist|build)(?:[/\\]|$)",
    re.I,
)
STOP = set(
    "a an and any are as at be but by can do for from has have how if in into is it its of on one or that the their them "
    "then this to up use used uses user users using want wants what when which who will with you your claude skill says asks".split()
)


@dataclass
class Finding:
    level: str
    check: str
    file: str
    line: int
    what: str
    target: str = ""  # the path a dead link or import names


def plain_lines(text: str) -> list[tuple[int, str]]:
    """Numbered lines outside code fences and the frontmatter block."""
    _, skip, _ = frontmatter(text)
    out, fence = [], ""
    for n, line in enumerate(text.splitlines(), 1):
        mark = re.match(r"^\s*(`{3,}|~{3,})", line)
        if mark:
            fence = (
                "" if fence and mark.group(1)[0] == fence else fence or mark.group(1)[0]
            )
            continue
        if n > skip and not fence:
            out.append((n, line))
    return out


def masked(line: str) -> str:
    """A line that is about to be quoted, without the keys in it."""
    for pattern in SECRETS.values():
        line = re.sub(pattern, "[secret]", line)
    return line


def share(target: str) -> bool:
    """A network share. Testing whether it exists would connect to a server that the file chose."""
    return re.match(r"[\\/]{2}", target) is not None


def exists(path: Path) -> bool:
    try:
        return path.exists()
    except (OSError, ValueError):
        return True  # a path this system cannot even test is not a finding


def bare(target: str) -> str:
    target = urllib.parse.unquote(target).split("#", 1)[0]
    return re.sub(r":\d+(?:-\d+)?$", "", target)


def skill_root(item: Item) -> Path | None:
    """The folder of the skill a file belongs to."""
    if item.kind not in ("skill", "skill-file"):
        return None
    return next((p for p in item.live.parents if p.parent.name == "skills"), None)


def base_of(item: Item) -> Path | None:
    """The folder an item's area starts in: the project root, ~/.claude or the memory folder."""
    depth = item.rel.count("/")
    return item.live.parents[depth] if depth < len(item.live.parents) else None


def reachable(item: Item, target: str) -> bool:
    """Does a relative target exist from the file itself, from the project root or, in a skill,
    from the skill's folder? Claude finds all three."""
    if share(bare(target)):
        return True
    path = Path(bare(target)).expanduser()
    if path.is_absolute():
        return exists(path)
    places = [item.live.parent, base_of(item), skill_root(item)]
    return any(exists(p / path) for p in places if p is not None)


def links(item: Item, text: str) -> list[Finding]:
    """Relative Markdown links and @imports that lead nowhere."""
    out = []
    if item.kind == "skill-file" and "assets" in item.live.parts:
        return out  # a template: its links are for the place it is copied to
    for n, line in plain_lines(text):
        prose = SPAN.sub(" ", line)
        for target in LINK.findall(prose):
            if re.match(r"^(?:[a-z][\w+.-]*:|#|<|/|\{|\$)", target, re.I):
                continue
            if not reachable(item, target):
                out.append(
                    Finding(
                        "broken",
                        "dead-link",
                        item.label,
                        n,
                        f"links to {target}, which is not there",
                        target,
                    )
                )
        if item.kind not in ("instructions", "rule"):
            continue
        for target in IMPORT.findall(prose):
            name = target.rstrip(".:")
            if not (
                name.endswith(".md")
                or (name.count("/") > 1 and "." in name.rsplit("/", 1)[-1])
            ):
                continue
            if not reachable(item, name):
                out.append(
                    Finding(
                        "broken",
                        "dead-import",
                        item.label,
                        n,
                        f"imports @{name}, which is not there",
                        name,
                    )
                )
    return out


def named_path(span: str, item: Item, project: Path) -> Path | None:
    """The file a code span names, when it is one that can be checked on this computer."""
    s = span.strip().rstrip(".,;:")
    if not s or re.search(r"[\s<>*{}|$\"'()\[\]=]|\.\.\.|://", s) or s[0] in "-@#":
        return None
    s = bare(s)
    if share(s) or ELSEWHERE.search(s):
        return None
    if s.startswith(("~/", "~\\")):
        return Path(s).expanduser()
    if re.match(r"^[A-Za-z]:[\\/]", s):
        return Path(s) if os.name == "nt" else None
    if s.startswith("/"):
        first = s.split("/")[1]
        return (
            Path(s)
            if s.count("/") > 1 and os.name != "nt" and Path("/" + first).is_dir()
            else None
        )
    if "/" not in s:
        return None
    root = skill_root(item)
    if root is not None and s.split("/")[0] in ("references", "scripts", "assets"):
        return root / s
    if s.startswith(("./", "../")):
        # "run it from scripts/, it reads ../data" is meant from a folder below this one.
        near = [item.live.parent, *(d for d in item.live.parent.iterdir() if d.is_dir())]
        return next((d / s for d in near if exists(d / s)), item.live.parent / s)
    if (
        item.area == "project"
        and (project / s.split("/")[0]).is_dir()
        and re.search(r"\.\w{1,5}$|/$", s)
    ):
        near = item.live.parent / s
        return near if exists(near) else project / s
    return None


def paths(item: Item, text: str, project: Path) -> list[Finding]:
    """Paths in code spans that are not on this computer."""
    out = []
    root = skill_root(item)
    for n, line in plain_lines(text):
        if GONE.search(SPAN.sub(" ", line)) or item.live.stem.lower() in ("history", "changelog"):
            continue
        for span in SPAN.findall(line):
            path = named_path(span, item, project)
            if path is None or exists(path):
                continue
            own = root is not None and path.is_relative_to(root)
            # Only SKILL.md is sure to mean its own references/ and scripts/. A line that names
            # another skill means that one's file.
            if own and (
                item.kind != "skill"
                or any(o != root and o.name in line and exists(o / path.relative_to(root)) for o in root.parent.iterdir())
            ):
                continue
            what = f"names {span.strip()}, which is not there"
            out.append(Finding("broken" if own else "stale", "dead-path", item.label, n, what, span.strip()))
    return out


def size(item: Item, text: str) -> list[Finding]:
    lines, weight = len(text.splitlines()), len(text.encode("utf-8"))
    if item.kind == "memory-index" and (lines > LINES_MAX or weight > INDEX_BYTES):
        what = f"{lines} lines, {weight:,} bytes: only the first {LINES_MAX} lines or 25KB load, the rest is never read"
        return [Finding("broken", "index-too-long", item.label, 1, what)]
    if item.kind == "instructions" and lines > LINES_MAX:
        return [
            Finding(
                "heavy",
                "too-long",
                item.label,
                1,
                f"{lines} lines, the advice is under {LINES_MAX}",
            )
        ]
    return []


def header(item: Item, text: str) -> list[Finding]:
    """Skills and agents that will not load as meant."""
    if item.kind not in ("skill", "agent"):
        return []
    data, _, error = frontmatter(text)
    if error:
        return [Finding("broken", "frontmatter", item.label, 1, error)]
    if not data.get("description"):
        return [
            Finding(
                "broken",
                "no-description",
                item.label,
                1,
                "has no description, so the agent cannot tell when to use it",
            )
        ]
    out = []
    listed = " ".join(
        str(data.get(k, "")) for k in ("description", "when_to_use")
    ).strip()
    if item.kind == "skill" and len(listed) > LISTING_MAX:
        what = f"description is {len(listed):,} characters, the listing cuts it at {LISTING_MAX:,}"
        out.append(Finding("broken", "description-cut", item.label, 1, what))
    if (
        item.kind == "skill"
        and data.get("name")
        and data["name"] != item.live.parent.name
    ):
        what = f"is named {data['name']} but sits in the folder {item.live.parent.name}"
        out.append(Finding("look", "name-differs", item.label, 1, what))
    return out


def glob_regex(pattern: str) -> re.Pattern:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + r"(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        elif pattern[i] == "{" and "}" in pattern[i:]:
            end = pattern.index("}", i)
            out += (
                "(?:"
                + "|".join(re.escape(x) for x in pattern[i + 1 : end].split(","))
                + ")"
            )
            i = end + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


def rule_globs(items: list[tuple[Item, str]], project: Path) -> list[Finding]:
    """Path-scoped project rules whose pattern matches no file, so they never load."""
    scoped = []
    for item, text in items:
        found = frontmatter(text)[0].get("paths") if item.kind == "rule" and item.area == "project" else None
        if found:
            scoped.append((item, split_list(found) if isinstance(found, str) else found))
    if not scoped:
        return []
    listed = git(project, "ls-files", "--cached", "--others", "--exclude-standard").splitlines()
    files = listed or [p.relative_to(project).as_posix() for p in walk(project)]
    out = []
    for item, patterns in scoped:
        globs = [glob_regex(p.lstrip("/")) for p in patterns]
        if not any(g.match(f) for g in globs for f in files):
            what = f"loads only for {', '.join(patterns)[:80]}, and no file matches"
            out.append(Finding("stale", "rule-never-loads", item.label, 1, what))
    return out


def essence(line: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", re.sub(r"\s+", " ", line.lower())).strip()


def repeats(loaded: list[tuple[Item, str]]) -> list[Finding]:
    """The same instruction written twice in text that every session reads."""
    seen: dict[str, tuple[str, int]] = {}
    out = []
    for item, text in loaded:
        for n, line in plain_lines(text):
            key = essence(line)
            if len(key) < 40:
                continue
            if key in seen:
                first = seen[key]
                out.append(
                    Finding(
                        "heavy",
                        "said-twice",
                        item.label,
                        n,
                        f"repeats {first[0]}:{first[1]}: {masked(line.strip())[:70]}",
                    )
                )
            else:
                seen[key] = (item.label, n)
    return out


def named(tool: str, line: str) -> bool:
    return bool(re.search(rf"(?<![\w-]){re.escape(tool)}(?![\w-])", line, re.I))


def mentions(line: str, tools: tuple[str, ...]) -> list[str]:
    """The tools of one family a line tells the agent to use."""
    out = []
    for tool in tools:
        for m in re.finditer(rf"(?<![\w-]){re.escape(tool)}(?![\w-])", line, re.I):
            before = line[: m.start()]
            if not NOT_BEFORE.search(before) and SAYS_USE.search(before[-60:]):
                out.append(tool)
                break
    return out


def project_uses(project: Path) -> dict[str, tuple[str, str]]:
    """Family -> (tool, where that shows), when the project's own files leave no doubt."""
    out: dict[str, tuple[str, str]] = {}
    try:
        package = json.loads(read(project / "package.json") or "{}")
    except ValueError:
        package = {}
    locks = {"pnpm-lock.yaml": "pnpm", "package-lock.json": "npm", "yarn.lock": "yarn", "bun.lock": "bun", "bun.lockb": "bun"}
    found = {tool: name for name, tool in locks.items() if (project / name).is_file()}
    manager = str(package.get("packageManager", "")).split("@")[0]
    if manager:
        out["Node package manager"] = (manager, "packageManager in package.json")
    elif len(found) == 1:
        tool, name = next(iter(found.items()))
        out["Node package manager"] = (tool, name)
    installed = {**(package.get("dependencies") or {}), **(package.get("devDependencies") or {})}
    commands = " ".join(str(x) for x in (package.get("scripts") or {}).values())
    runners = [r for r in FAMILIES["JavaScript test runner"] if r in installed or re.search(rf"\b{r}\b", commands)]
    if len(runners) == 1:
        out["JavaScript test runner"] = (runners[0], "package.json")
    python = {"uv.lock": "uv", "poetry.lock": "poetry", "Pipfile.lock": "pipenv"}
    held = [(tool, name) for name, tool in python.items() if (project / name).is_file()]
    if len(held) == 1:
        out["Python package manager"] = held[0]
    return out


def against_project(pairs: list[tuple[Item, str]], project: Path) -> list[Finding]:
    """An instruction names a tool, the project's own files show another one of the same family."""
    uses = project_uses(project)
    out = []
    for item, text in pairs:
        if item.area != "project" or item.kind not in ("instructions", "rule", "skill", "agent") or "/" in item.rel and item.kind == "instructions" and not item.rel.startswith(".claude/"):
            continue
        for family, (tool, where) in uses.items():
            hits = [(n, t) for n, line in plain_lines(text) for t in mentions(line, FAMILIES[family]) if t != tool and not named(tool, line)]
            if hits:
                n, wrong = hits[0]
                more = f" ({len(hits)} lines)" if len(hits) > 1 else ""
                out.append(Finding("conflict", "not-the-project", item.label, n, f"says {wrong}, but the project uses {tool} ({where}){more}"))
    return out


def conflicts(loaded: list[tuple[Item, str]]) -> list[Finding]:
    """Two always-loaded lines that tell the agent to use two tools of one family."""
    out = []
    for family, tools in FAMILIES.items():
        wanted: dict[str, tuple[str, int, str]] = {}
        for item, text in loaded:
            if item.kind == "memory-index":
                continue
            for n, line in plain_lines(text):
                for tool in mentions(line, tools):
                    wanted.setdefault(tool, (item.label, n, masked(line.strip())))
        for a, b in itertools.combinations(wanted, 2):
            (fa, na, la), (fb, nb, lb) = wanted[a], wanted[b]
            # A line that names both tools explains when to use which.
            if (fa, na) != (fb, nb) and not named(b, la) and not named(a, lb):
                out.append(
                    Finding(
                        "conflict",
                        "two-answers",
                        fb,
                        nb,
                        f"{family}: says {b} ({lb[:60]}), but {fa}:{na} says {a} ({la[:60]})",
                    )
                )
    return out


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z-]{2,}", text.lower()) if w not in STOP}


def overlaps(items: list[tuple[Item, str]]) -> list[Finding]:
    """Skills whose descriptions are so alike that the agent may pick either."""
    seen = []
    for item, text in items:
        if item.kind == "skill":
            data = frontmatter(text)[0]
            seen.append(
                (
                    item,
                    words(
                        f"{data.get('description', '')} {data.get('when_to_use', '')}"
                    ),
                )
            )
    out = []
    for (a, wa), (b, wb) in itertools.combinations(seen, 2):
        if min(len(wa), len(wb)) >= 6 and len(wa & wb) / len(wa | wb) >= 0.45:
            what = f"its description is close to {a.live.parent.name}: the agent may pick either"
            out.append(Finding("look", "skills-overlap", b.label, 1, what))
    return out


def judgement(loaded: list[tuple[Item, str]], today: dt.date) -> list[Finding]:
    """Text a person or a model has to weigh: shouting, and dated facts that may have expired."""
    out = []
    for item, text in loaded:
        lines = plain_lines(text)
        loud = [n for n, line in lines if CAPS.search(SPAN.sub(" ", line))]
        if len(loud) >= 5:
            what = f"{len(loud)} lines push with capitals (MUST, NEVER, ALWAYS): give the reason instead"
            out.append(Finding("look", "shouting", item.label, loud[0], what))
        old = []
        for n, line in lines:
            for y, m, d in re.findall(r"\b(20\d\d)-(\d\d)-(\d\d)\b", line):
                try:
                    day = dt.date(int(y), int(m), int(d))
                except ValueError:
                    continue
                if (today - day).days > OLD_DAYS:
                    old.append((day, n))
        if len(old) >= 3:
            day, n = min(old)
            what = f"{len(old)} dates older than {OLD_DAYS} days, the oldest {day}: do these lines still hold?"
            out.append(Finding("look", "old-dates", item.label, n, what))
    return out


def secrets(item: Item, text: str) -> list[Finding]:
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for name, pattern in SECRETS.items():
            if re.search(pattern, line):
                out.append(
                    Finding(
                        "risk",
                        "secret",
                        item.label,
                        n,
                        f"looks like {name}: move it out and replace it",
                    )
                )
    return out


def two_files(items: list[tuple[Item, str]]) -> list[Finding]:
    """CLAUDE.md and AGENTS.md side by side: Claude Code reads the first only, other agents the second."""
    text = {i.rel: t for i, t in items if i.kind == "instructions" and i.area == "project"}
    if "CLAUDE.md" not in text or "AGENTS.md" not in text or "@AGENTS.md" in text["CLAUDE.md"]:
        return []
    what = "Claude Code reads only the CLAUDE.md beside it: do both still say the same? (CLAUDE.md can import @AGENTS.md)"
    return [Finding("look", "two-files", "project/AGENTS.md", 1, what)]


def notes(items: list[tuple[Item, str]]) -> list[Finding]:
    """Memory notes the index does not name: the agent will not know they exist."""
    index = next((t for i, t in items if i.kind == "memory-index"), None)
    lost = [
        i.rel
        for i, _ in items
        if i.kind == "memory" and index is not None and Path(i.rel).name not in index
    ]
    if not lost:
        return []
    what = f"{len(lost)} notes are not in the index: {', '.join(lost[:4])}{' ...' if len(lost) > 4 else ''}"
    return [Finding("look", "note-not-indexed", "memory/MEMORY.md", 1, what)]


def words_of(command: str) -> list[str]:
    try:
        return shlex.split(command.replace("\\", "/"))
    except ValueError:  # an unclosed quote: nothing to be sure about
        return []


def hooks(project: Path) -> list[Finding]:
    """Hook commands in settings.json that start a script which is not there."""
    out = []
    for label, path in (("user", config_dir() / "settings.json"), ("project", project / ".claude" / "settings.json")):
        try:
            data = json.loads(read(path) or "{}")
        except ValueError:
            out.append(Finding("broken", "settings-json", f"{label}/settings.json", 1, "is not valid JSON, so none of it applies"))
            continue
        groups = [(event, g) for event, gs in (data.get("hooks") or {}).items() for g in gs or []]
        for event, hook in ((e, h) for e, g in groups for h in g.get("hooks") or []):
            command = str(hook.get("command", ""))
            command = re.sub(r"\$\{?CLAUDE_PROJECT_DIR\}?", lambda _: project.as_posix(), command)
            command = re.sub(r"\$\{?HOME\}?", lambda _: Path.home().as_posix(), command)
            for word in words_of(command):
                if "$" in word or share(word) or not re.search(r"\.(?:sh|py|js|mjs|cjs|ts|ps1)$", word):
                    continue
                at = Path(word).expanduser()
                if not exists(at if at.is_absolute() else project / at):
                    what = f"the {event} hook starts {word}, which is not there"
                    out.append(Finding("broken", "hook-script", f"{label}/settings.json", 1, what))
    return out


def skill_calls(budget: float = 25.0) -> tuple[dict[str, list[str]], int, int]:
    """Skill name -> days it was loaded, from the transcripts on this computer, newest first."""
    files = sorted(
        (config_dir() / "projects").glob("*/*.jsonl"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    t0, used, done = time.monotonic(), {}, 0
    for path in files:
        if time.monotonic() - t0 > budget:
            break
        done += 1
        try:
            with path.open(encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if '"name":"Skill"' not in line:
                        continue
                    day = re.search(r'"timestamp":"(\d{4}-\d\d-\d\d)', line)
                    for name in re.findall(
                        r'"name":"Skill","input":\{[^}]*?"skill":"([^"]+)"', line
                    ):
                        used.setdefault(name, []).append(day.group(1) if day else "")
        except OSError:
            continue
    return used, done, len(files)


def unused(items: list[tuple[Item, str]]) -> list[Finding]:
    used, done, total = skill_calls()
    never = sorted(
        i.live.parent.name
        for i, _ in items
        if i.kind == "skill" and i.live.parent.name not in used
    )
    if not never or not done:
        return []
    what = f"{len(never)} skills never loaded in the {done} of {total} transcripts read: {', '.join(never[:8])}{' ...' if len(never) > 8 else ''}"
    return [Finding("look", "never-used", "skills", 1, what)]


def weight(items: list[tuple[Item, str]]) -> dict[str, int]:
    """Characters every session starts with, by kind. About four characters make a token."""
    out = {
        "instructions": 0,
        "rules": 0,
        "memory index": 0,
        "skill and agent listing": 0,
    }
    loaded = always_loaded(items)
    for item, text in items:
        if item.kind in ("skill", "agent"):
            data = frontmatter(text)[0]
            if str(data.get("disable-model-invocation", "")).lower() != "true":
                listed = " ".join(
                    str(data.get(k, "")) for k in ("description", "when_to_use")
                ).strip()
                out["skill and agent listing"] += len(item.live.stem) + min(
                    len(listed), LISTING_MAX
                )
        elif (item, text) in loaded:
            name = {
                "instructions": "instructions",
                "rule": "rules",
                "memory-index": "memory index",
            }[item.kind]
            part = (
                "\n".join(text.splitlines()[:LINES_MAX])[:INDEX_BYTES]
                if item.kind == "memory-index"
                else text
            )
            out[name] += len(part)
    return out


def scan(
    pairs: list[tuple[Item, str]],
    project: Path,
    history: bool = False,
    today: dt.date | None = None,
) -> list[Finding]:
    """All findings for these files and their text, worst first. The text may come from a working copy."""
    loaded = always_loaded(pairs)
    out: list[Finding] = []
    for item, text in pairs:
        out += secrets(item, text) + links(item, text) + paths(item, text, project)
        out += size(item, text) + header(item, text)
    out += rule_globs(pairs, project) + repeats(loaded) + conflicts(loaded)
    out += against_project(pairs, project)
    out += overlaps(pairs) + two_files(pairs) + notes(pairs) + hooks(project)
    out += judgement(loaded, today or dt.date.today())
    if history:
        out += unused(pairs)
    return sorted(out, key=lambda f: (LEVELS.index(f.level), f.file, f.line))
