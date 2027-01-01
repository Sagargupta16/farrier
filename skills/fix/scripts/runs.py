"""A repair happens on copies. This module makes them, compares them, puts them live and takes them back.

One run is one folder, ~/.farrier/runs/<id>/:
  before/        exact copies of the files as they were, never edited
  after/         working copies, the only place the repair writes
  removed/       live files a run took away, kept
  manifest.json  each file, where it lives and its hash at the start
  applied.json   what `apply` wrote, recorded before each write, so that `undo` can take it back
"""

from __future__ import annotations

import datetime as dt
import difflib
import hashlib
import json
import os
import re
import shutil
from pathlib import Path

from layout import TEXT, Item, frontmatter, linked_away, masked, raw_fields, read
from scan import links

# Fields that decide what a skill, command or agent may do: a repair never changes them by itself.
POWER = {
    "allowed-tools",
    "disable-model-invocation",
    "disallowedTools",
    "hooks",
    "mcpServers",
    "model",
    "name",
    "permissionMode",
    "shell",
    "tools",
    "user-invocable",
}
WITH_POWER = ("skill", "agent", "command")
LIMIT = re.compile(
    r"\b(never|don't|do not|must not|may not|not allowed|only (?:when|if|after|against|with)"
    r"|ask (?:first|before|me)|without asking|confirm|approv\w*|permission)\b",
    re.I,
)
# `.claude` is a protected folder wherever it lies, so each edit of a copy in it would ask. The copies
# use a name that no project has.
CLAUDE, STAGED_CLAUDE = ".claude", "claude~dir"
# Where a repair may add a file. Settings, hooks and scripts are not text to repair.
PARTS = r"(?:rules|skills|agents|commands)/.+"
MAY_ADD = {
    "user": re.compile(rf"^(?:{PARTS}|CLAUDE\.md)$"),
    "project": re.compile(rf"^(?:\.claude/(?:{PARTS}|CLAUDE\.md)|(?:.+/)?(?:CLAUDE|AGENTS)\.md)$"),
    "memory": re.compile(r"^.+$"),
}


def home() -> Path:
    return Path(os.environ.get("FARRIER_HOME") or Path.home() / ".farrier")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def staged(area: str, rel: str) -> str:
    """Name of the copy of a live file."""
    return "/".join([area, *(STAGED_CLAUDE if x == CLAUDE else x for x in rel.split("/"))])


def unstaged(name: str) -> tuple[str, str]:
    """(area, path inside it) of a copy: the other way round."""
    area, _, rel = name.partition("/")
    return area, "/".join(CLAUDE if x == STAGED_CLAUDE else x for x in rel.split("/"))


def load(run: Path, name: str = "manifest.json") -> dict:
    try:
        return json.loads(read(run / name))
    except ValueError:
        return {}


def save(run: Path, name: str, data: dict) -> None:
    write(run / name, (json.dumps(data, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))


def every() -> list[Path]:
    """All runs, the newest first."""
    root = home() / "runs"
    found = [p for p in root.iterdir() if (p / "manifest.json").is_file()] if root.is_dir() else []
    return sorted(found, key=lambda p: [int(x) for x in re.findall(r"\d+", p.name)], reverse=True)


def pick(name: str | None, live: bool = False) -> Path | None:
    """The named run, or the newest one. live: the newest one that is applied."""
    found = every()
    if name:
        return next((p for p in found if p.name == name), None)
    if live:
        found = [p for p in found if (p / "applied.json").is_file()] or found
    return found[0] if found else None


def new_run() -> Path:
    """An empty run folder that only its owner can read: it will hold prompts and notes."""
    root = home() / "runs"
    if not home().exists():
        home().mkdir(parents=True, mode=0o700)
    root.mkdir(exist_ok=True)
    stamp, n = dt.datetime.now().strftime("%Y%m%d-%H%M%S"), 1
    while True:
        run = root / (stamp if n == 1 else f"{stamp}-{n}")
        try:
            run.mkdir(mode=0o700)
            return run
        except FileExistsError:  # a second run in the same second
            n += 1


def start(items: list[Item], roots: dict[str, str], scope: list[str]) -> Path:
    run = new_run()
    files, names = [], set()
    for item in items:
        name = staged(item.area, item.rel)
        if name.lower() in names:
            raise ValueError(f"two files would share the copy {name}")
        names.add(name.lower())
        data = item.live.read_bytes()
        for side in ("before", "after"):
            write(run / side / name, data)
        files.append(
            {
                "name": name,
                # A link is written through: the file it points to changes, the link stays.
                "live": str(item.live.resolve()),
                "at": str(item.live),
                "kind": item.kind,
                "area": item.area,
                "rel": item.rel,
                "sha256": digest(data),
            }
        )
    save(run, "manifest.json", {"created": run.name, "scope": scope, "roots": roots, "files": files})
    return run


def kind_of(rel: str) -> str:
    """What a file that the repair added is, by its place."""
    parts = rel.split("/")
    if parts[-1] == "SKILL.md":
        return "skill"
    return "agent" if "agents" in parts else "command" if "commands" in parts else "new"


def changes(run: Path) -> list[dict]:
    """Every file that differs between before/ and after/: changed, removed or new."""
    manifest = load(run)
    out = []
    for f in manifest["files"]:
        old = (run / "before" / f["name"]).read_bytes()
        path = run / "after" / f["name"]
        if not path.is_file():
            out.append({**f, "how": "removed", "old": old, "new": b""})
        elif path.read_bytes() != old:
            out.append({**f, "how": "changed", "old": old, "new": path.read_bytes()})
    known = {f["name"] for f in manifest["files"]}
    for path in sorted((run / "after").rglob("*")):
        name = path.relative_to(run / "after").as_posix()
        if not path.is_file() or name in known:
            continue
        area, rel = unstaged(name)
        root = manifest["roots"].get(area)
        live = str(Path(root) / rel) if root else ""
        out.append(
            {
                "name": name,
                "live": live,
                "at": live,
                "kind": kind_of(rel),
                "area": area,
                "rel": rel,
                "sha256": "",
                "how": "new",
                "old": b"",
                "new": path.read_bytes(),
            }
        )
    return out


def text(data: bytes) -> str:
    return data.decode("utf-8-sig", errors="replace")


def tokens(line: str) -> set[str]:
    return set(re.findall(r"[a-z0-9][\w./-]+", line.lower()))


def lost_limits(run: Path) -> list[tuple[str, int, str]]:
    """Lines that set a limit (never, ask first, only when ...) and have no counterpart in after/.
    A counterpart is another line that sets a limit too and shares most of its words."""
    pool = []
    for path in (run / "after").rglob("*"):
        if path.is_file():
            pool += [tokens(x) for x in read(path).splitlines() if LIMIT.search(x)]
    out = []
    for c in changes(run):
        kept = set(text(c["new"]).splitlines())
        for n, line in enumerate(text(c["old"]).splitlines(), 1):
            mine = tokens(line)
            if line in kept or not mine or not LIMIT.search(line):
                continue
            if not any(len(mine & other) / len(mine) >= 0.6 for other in pool):
                out.append((c["name"], n, masked(line.strip())))
    return out


def faults(run: Path) -> list[tuple[str, str]]:
    """What must not happen in a repair. Each row blocks `apply` until it is put right."""
    found, root = changes(run), load(run)["roots"]["project"]
    removed = {Path(x["at"]).resolve() for x in found if x["how"] == "removed"}
    added = {Path(x["at"]).resolve() for x in found if x["how"] == "new" and x["at"]}
    out = []
    for c in found:
        if not c["live"]:
            out.append((c["name"], "is outside the user, project and memory folders of this run"))
            continue
        live = Path(c["live"])
        if c["area"] == "project" and linked_away(live, Path(root)):
            out.append((c["name"], "a link leads outside the project"))
            continue
        if c["how"] == "new":
            if live.suffix.lower() not in TEXT or not MAY_ADD[c["area"]].match(c["rel"]):
                out.append((c["name"], "a repair may not add this file: settings, hooks and scripts are the owner's"))
            if live.exists() or live.is_symlink():
                out.append((c["name"], "would replace a live file this run never copied"))
        elif digest(c["old"]) != c["sha256"]:
            out.append((c["name"], "its original in before/ was edited, so undo could not restore it: start a new run"))
        elif not live.is_file() or digest(live.read_bytes()) != c["sha256"]:
            out.append((c["name"], "the live file changed after the run started: start a new run"))
        if c["how"] != "removed":
            out += [(c["name"], why) for why in wrong_text(c, added)]
    if removed:
        for name, at, body in left_over(run):
            for target in re.findall(r"\]\(([^)\s#]+)", body):
                if place(at, target) in removed:
                    out.append((name, f"links to {target}, which this run removes"))
    return out


def place(at: Path, target: str) -> Path | None:
    """The file a relative link in `at` leads to, or None for a web address and the like."""
    if re.match(r"^(?:[a-z][\w+.-]*:|[\\/]{2})", target, re.I):
        return None
    try:
        return (at.parent / target).resolve()
    except (OSError, ValueError):
        return None


def left_over(run: Path):
    """(name, live place, text) of every file as it would be after apply, the unchanged ones too."""
    manifest = load(run)
    places = {f["name"]: f["at"] for f in manifest["files"]}
    for path in sorted((run / "after").rglob("*")):
        if path.is_file():
            name = path.relative_to(run / "after").as_posix()
            area, rel = unstaged(name)
            yield name, Path(places.get(name) or Path(manifest["roots"].get(area, ".")) / rel), read(path)


def wrong_text(c: dict, added: set[Path]) -> list[str]:
    """Faults in the text of one changed or new file."""
    old, new, at, out = c["old"], c["new"], Path(c["at"]), []
    if c["how"] == "changed":
        if b"\n" in old and b"\n" in new and (b"\r\n" in old) != (b"\r\n" in new):
            out.append("line endings changed")
        if old.startswith(b"\xef\xbb\xbf") != new.startswith(b"\xef\xbb\xbf"):
            out.append("the byte order mark changed")
    if c["kind"] in WITH_POWER:
        error = frontmatter(text(new))[2]
        if error:
            out.append(f"frontmatter: {error}")
        a, b = raw_fields(text(old)), raw_fields(text(new))
        for key in sorted(POWER & (set(a) | set(b))):
            if c["how"] == "new" and key != "name":
                out.append(f"the new file sets {key}: that is the owner's decision")
            elif c["how"] == "changed" and a.get(key) != b.get(key):
                out.append(f"the field {key} changed: that is the owner's decision, not a repair")
    item = Item("skill-file" if c["kind"] == "new" else c["kind"], c["area"], at, c["rel"])
    dead_before = {f.target for f in links(item, text(old))}
    for f in links(item, text(new)):
        if f.target not in dead_before and place(at, f.target) not in added:
            out.append(f"line {f.line} {f.what}")
    return out


def counts(old: bytes, new: bytes) -> tuple[int, int]:
    """(lines added, lines removed)."""
    a, b = text(old).splitlines(), text(new).splitlines()
    plus = minus = 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            minus += i2 - i1
            plus += j2 - j1
    return plus, minus


def write(path: Path, data: bytes) -> None:
    """Replace a file in one step, so a crash leaves the old one or the new one, never half."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.farrier-tmp")
    try:
        temp.unlink(missing_ok=True)  # a link left under this name would be written through
        temp.write_bytes(data)
        if path.exists():
            shutil.copymode(path, temp)
        os.replace(temp, path)
    except OSError:
        if temp.exists():
            temp.chmod(0o600)  # it may have taken over a read-only flag, which Windows will not delete
            temp.unlink()
        raise


def move(path: Path, to: Path) -> None:
    to.parent.mkdir(parents=True, exist_ok=True)
    free, n = to, 1
    while free.exists():  # a copy kept earlier stays
        n += 1
        free = to.with_name(f"{to.name}.{n}")
    shutil.move(str(path), str(free))


def apply(run: Path) -> tuple[list[dict], str]:
    """(what is live, error). Each step is on record before it happens, so undo also works after a crash."""
    done: list[dict] = []
    root = load(run)["roots"]["project"]
    for c in changes(run):
        live = Path(c["live"])
        done.append(
            {
                "name": c["name"],
                "live": c["live"],
                "how": c["how"],
                "root": root if c["area"] == "project" else "",
                "was": c["sha256"],
                "sha256": digest(c["new"]) if c["how"] != "removed" else "",
                "folders": [str(p) for p in live.parents if not p.exists()],
            }
        )
        save(run, "applied.json", {"at": dt.datetime.now().isoformat(timespec="seconds"), "files": done})
        try:
            if c["how"] == "removed":
                move(live, run / "removed" / c["name"])
            else:
                write(live, c["new"])
        except OSError as e:
            return done[:-1], f"{c['live']}: {e.strerror or type(e).__name__}"
    return done, ""


def undo(run: Path, force: bool = False) -> tuple[list[str], list[tuple[str, str]]]:
    """(files put back, files left with the reason). A file someone edited after apply is left alone;
    with force it is put back too, and the edited version is kept in overwritten/."""
    applied = load(run, "applied.json")
    if not isinstance(applied.get("files"), list):
        raise ValueError(f"{run / 'applied.json'} is not readable; the originals are in {run / 'before'}")
    back, left = [], []
    for f in reversed(applied["files"]):
        try:
            why = restore(run, f, force)
        except OSError as e:
            why = f"could not be written: {e.strerror or type(e).__name__}"
        if why:
            left.append((f, why))
        else:
            back.append(f["name"])
    if left:
        save(run, "applied.json", {**applied, "files": [f for f, _ in left[::-1]]})
    else:
        os.replace(run / "applied.json", run / "undone.json")
    return back[::-1], [(f["name"], why) for f, why in left]


def restore(run: Path, f: dict, force: bool) -> str:
    """Put one file back. The reason when it stays as it is, else nothing."""
    live = Path(f["live"])
    if f.get("root") and linked_away(live, Path(f["root"])):
        return "a link that came after apply leads outside the project"
    now = digest(live.read_bytes()) if live.is_file() else ""
    if now == f["was"]:  # apply stopped before this one, or it is back already
        return ""
    if now != f["sha256"] and not force:
        return "edited after apply"
    original = b"" if f["how"] == "new" else (run / "before" / f["name"]).read_bytes()
    if f["how"] != "new" and digest(original) != f["was"]:
        return "its original in before/ was edited, so it is not the original any more"
    if now != f["sha256"] and live.is_file():
        move(live, run / "overwritten" / f["name"])
    if f["how"] == "new":
        if live.is_file():
            move(live, run / "undone" / f["name"])
        for folder in f["folders"]:  # the deepest first; one that is in use stays
            try:
                Path(folder).rmdir()
            except OSError:
                break
        return ""
    taken = run / "removed" / f["name"]
    if f["how"] == "removed" and taken.is_file() and digest(taken.read_bytes()) == f["was"]:
        move(taken, live)  # the file itself, with its rights and its date
    else:
        write(live, original)
    return ""
