"""Which files make up a Claude Code setup, and how to read them. Standard library only."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

SKIP_DIRS = {
    ".git",
    ".cache",
    ".next",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "site-packages",
    "target",
    "vendor",
    "venv",
    "worktrees",
}
TEXT = {".md", ".mdx", ".markdown", ".txt"}
INSTRUCTIONS = {"CLAUDE.md", "CLAUDE.local.md", "AGENTS.md"}
MAX_BYTES = 1_000_000
OUTSIDE = "(a link that leads outside the project)"  # first in the list: a report prints only a few
AREAS = ("user", "project", "memory")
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
# A repository brings its own .git/config, which can name programs for git to start. These win over it: no
# file watcher, no hooks, and no fetch of a missing object, which would start the ssh or upload command.
GIT_FLAGS = ("-c", "core.quotePath=false", "-c", "core.fsmonitor=", "-c", "core.hooksPath=/dev/null")
GIT_ENV = {"GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "none", "GIT_OPTIONAL_LOCKS": "0"}


@dataclass(frozen=True)
class Item:
    kind: str  # instructions, rule, skill, skill-file, agent, command, memory-index, memory
    area: str  # user, project or memory
    live: Path
    rel: str  # path inside its area, with forward slashes

    @property
    def label(self) -> str:
        return f"{self.area}/{self.rel}"


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def read(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8-sig", errors="replace")
    except OSError:
        return ""


def masked(line: str) -> str:
    """A line that is about to be quoted, without the keys in it."""
    for pattern in SECRETS.values():
        line = re.sub(pattern, "[secret]", line)
    return line


def user_settings() -> dict:
    try:
        data = json.loads(read(config_dir() / "settings.json") or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def program(name: str) -> str | None:
    """A program from PATH, as a full path. Windows also searches the current folder for a bare name,
    and that folder is the project being checked, which may bring its own git.exe."""
    folders = [x for x in os.environ.get("PATH", os.defpath).split(os.pathsep) if os.path.isabs(x)]
    endings = os.environ.get("PATHEXT", ".EXE;.CMD;.BAT").split(os.pathsep) if os.name == "nt" else [""]
    for folder in folders:
        for ending in endings:
            found = os.path.join(folder, name + ending)
            if os.path.isfile(found) and os.access(found, os.X_OK):
                return found
    return None


def git(folder: Path, *args: str) -> str:
    """What git answers, "" when it fails. The only place that starts it: see GIT_FLAGS."""
    exe = program("git")
    if not exe:
        return ""
    try:
        p = subprocess.run(
            [exe, "-C", str(folder), *GIT_FLAGS, *args],
            env={**os.environ, **GIT_ENV},
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return p.stdout.strip() if p.returncode == 0 else ""


def project_root(folder: Path) -> Path:
    """The nearest folder with a .git. Not asked from git: core.worktree in the project's own config
    can name any other folder."""
    real = folder.resolve()
    return next((p for p in (real, *real.parents) if (p / ".git").exists()), real)


def memory_dir(project: Path) -> Path:
    """Where Claude Code keeps this project's auto memory. Worktrees share the main checkout's."""
    own = user_settings().get("autoMemoryDirectory")
    if isinstance(own, str) and own:
        return Path(own).expanduser()
    common = git(project, "rev-parse", "--path-format=absolute", "--git-common-dir")
    root = Path(common).parent if common.endswith(".git") else project
    return (
        config_dir() / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(root)) / "memory"
    )


def walk(top: Path, depth: int = 7, own: bool = False, links: list[Path] | None = None):
    """Files under top, without build output, dependencies and folders that are links or junctions.
    own: also stay out of hidden folders and of other repositories below top. links: gets the linked folders."""
    if not top.is_dir():
        return
    base = len(top.parts)
    for here, dirs, files in os.walk(top):
        at = Path(here)
        real = os.path.realpath(at)
        keep = []
        for d in sorted(dirs) if len(at.parts) - base < depth else []:
            if d in SKIP_DIRS or own and (d.startswith(".") or (at / d / ".git").exists()):
                continue
            if os.path.dirname(os.path.realpath(at / d)) == real:
                keep.append(d)
            elif links is not None:
                links.append(at / d)
        dirs[:] = keep
        for name in sorted(files):
            yield at / name


def instruction_files(project: Path) -> list[Path]:
    """CLAUDE.md, AGENTS.md and their local variants of this project. In a repository, only what git
    does not ignore; other repositories below it are projects of their own."""
    names = [f"**/{n}" for n in sorted(INSTRUCTIONS)]
    if git(project, "rev-parse", "--is-inside-work-tree") == "true":
        listed = git(project, "ls-files", "--cached", "--others", "--exclude-standard", "--", *names, *sorted(INSTRUCTIONS))
        # Claude Code reads the ones in the root also when git ignores them.
        found = {project / x for x in listed.splitlines()}
        found |= {project / x for x in (*INSTRUCTIONS, ".claude/CLAUDE.md")}
        return sorted(p for p in found if p.is_file())
    return [p for p in walk(project, depth=6, own=True) if p.name in INSTRUCTIONS]


def linked_away(path: Path, home: Path) -> bool:
    """True when a link or junction on the way makes this path lie outside home: another owner's files."""
    try:
        return not path.resolve().is_relative_to(home.resolve())
    except (OSError, RuntimeError):  # a link that leads to itself
        return True


def dot_claude(
    top: Path, area: str, base: Path, skip: set[str], left: list[str]
) -> list[Item]:
    """rules, skills, agents and commands under one .claude folder."""
    out: list[Item] = []

    def add(kind: str, path: Path) -> None:
        out.append(Item(kind, area, path, path.relative_to(base).as_posix()))

    def away(path: Path) -> bool:
        """A project may come from someone else: what a link in it leads to is not the project's."""
        if area != "project" or not linked_away(path, base):
            return False
        left.insert(0, f"{path.relative_to(base).as_posix()} {OUTSIDE}")
        return True

    def files(folder: Path):
        links: list[Path] = []
        if not away(folder):
            yield from walk(folder, links=links)
        for path in links:
            away(path)

    if away(top):
        return out
    for path in files(top / "rules"):
        if path.suffix.lower() in TEXT:
            add("rule", path)
    skills = top / "skills"
    if not away(skills) and skills.is_dir():
        for folder in sorted(p for p in skills.iterdir() if p.is_dir()):
            if not (folder / "SKILL.md").is_file():
                continue
            if folder.name in skip:
                left.append(f"{folder.name} (skipped on request)")
                continue
            if linked_away(folder, skills):
                left.append(f"{folder.name} (a link to another folder)")
                continue
            for path in files(folder):
                if path.name == "SKILL.md" and path.parent == folder:
                    add("skill", path)
                elif path.suffix.lower() in TEXT:
                    add("skill-file", path)
    for name, kind in (("agents", "agent"), ("commands", "command")):
        for path in files(top / name):
            if path.suffix.lower() == ".md":
                add(kind, path)
    return out


def collect(
    scope: set[str], project: Path, skip: set[str] | None = None
) -> tuple[list[Item], list[str]]:
    """Every text file of the setup in scope, and the names of what was left out on purpose."""
    skip, left, out = skip or set(), [], []
    home = config_dir()
    if "user" in scope:
        if (home / "CLAUDE.md").is_file():
            out.append(Item("instructions", "user", home / "CLAUDE.md", "CLAUDE.md"))
        out += dot_claude(home, "user", home, skip, left)
    same = project.resolve() in (home.resolve(), Path.home().resolve())
    if "project" in scope and not same:
        for path in instruction_files(project):
            out.append(
                Item("instructions", "project", path, path.relative_to(project).as_posix())
            )
        out += dot_claude(project / ".claude", "project", project, skip, left)
    if "memory" in scope:
        store = memory_dir(project)
        for path in walk(store, depth=3):
            if path.suffix.lower() in TEXT:
                kind = (
                    "memory-index"
                    if path.name == "MEMORY.md" and path.parent == store
                    else "memory"
                )
                out.append(
                    Item(kind, "memory", path, path.relative_to(store).as_posix())
                )
    seen: set[Path] = set()
    unique = []
    for item in sorted(out, key=lambda x: x.live.is_symlink()):
        if not item.live.is_file():
            continue
        real = item.live.resolve()
        # A project may come from someone else: a link in it must not pull a key or .env into the copies,
        # nor lead a repair to a file that is not the project's.
        if item.area == "project" and linked_away(item.live, project):
            left.insert(0, f"{item.rel} {OUTSIDE}")
            continue
        if item.area == "project" and real.suffix.lower() not in TEXT:
            left.append(f"{item.rel} (a link to a file that is not text)")
            continue
        if real not in seen and real.stat().st_size <= MAX_BYTES:
            seen.add(real)
            unique.append(item)
    order = {id(x): n for n, x in enumerate(out)}
    return sorted(unique, key=lambda x: order[id(x)]), left


def split_list(value: str) -> list[str]:
    """The items of a one-line YAML list. A comma inside braces or quotes separates nothing."""
    out, part, depth, quote = [], "", 0, ""
    for ch in value:
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch in "{[(":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and not depth and not quote:
            out.append(part)
            part = ""
        else:
            part += ch
    return [x.strip().strip("\"'") for x in [*out, part] if x.strip()]


def raw_fields(text: str) -> dict[str, str]:
    """Each top-level frontmatter field with its lines as written, nested ones included."""
    lines = text.splitlines()
    end = next((i for i, x in enumerate(lines[1:], 1) if x.strip() == "---"), 0)
    out: dict[str, str] = {}
    key = ""
    for line in lines[1:end] if lines and lines[0].strip() == "---" else []:
        m = re.match(r"^([A-Za-z_][\w-]*):", line)
        key = m.group(1) if m else key
        if key:
            out[key] = f"{out.get(key, '')}{line.rstrip()}\n"
    return out


def frontmatter(text: str) -> tuple[dict, int, str]:
    """(fields, number of lines the block takes, error). Reads the simple YAML these files use:
    key: value, folded and literal blocks, and lists. No block at all is ({}, 0, "")."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, 0, ""
    end = next((i for i, x in enumerate(lines[1:], 1) if x.strip() == "---"), 0)
    if not end:
        return {}, 0, "the opening --- has no closing ---"
    data: dict = {}
    key = ""
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_][\w-]*):(?:\s+(.*))?$", line)
        if m:
            key, value = m.group(1), (m.group(2) or "").strip()
            if value in (">", ">-", ">+", "|", "|-", "|+"):
                data[key] = ""
            elif value.startswith("[") and value.endswith("]"):
                data[key] = split_list(value[1:-1])
            else:
                data[key] = value.strip("\"'") if value[:1] in "\"'" else value
        elif line[0] in " \t-" and key:
            part = line.strip()
            if part.startswith("- "):
                if not isinstance(data[key], list):
                    data[key] = [] if not data[key] else [data[key]]
                data[key].append(part[2:].strip().strip("\"'"))
            elif isinstance(data[key], str):
                data[key] = f"{data[key]} {part}".strip()
        else:
            return data, end + 1, f"this line is not a field: {masked(line.strip())[:60]}"
    return data, end + 1, ""


def always_loaded(pairs: list[tuple[Item, str]]) -> list[tuple[Item, str]]:
    """The files that reach every session started in the project root, whole.
    AGENTS.md counts only without a CLAUDE.md beside it: Claude Code then reads that one alone."""
    own = {"CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md"}
    claude = any(i.area == "project" and i.rel in own for i, _ in pairs)
    out = []
    for item, text in pairs:
        if item.kind == "instructions":
            here = item.area == "user" and item.rel == "CLAUDE.md" or item.area == "project" and item.rel in own
            if here or (item.area == "project" and item.rel == "AGENTS.md" and not claude):
                out.append((item, text))
        elif item.kind == "memory-index" or item.kind == "rule" and not frontmatter(text)[0].get("paths"):
            out.append((item, text))
    return out
