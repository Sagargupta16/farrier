#!/usr/bin/env python3
"""Copy the messy example to a temporary folder and run farrier there. Your own setup is not read.

usage: demo.py [farrier command and flags]     (default: scan)
       demo.py --walk                          the whole way: scan, copy, a bad repair that is blocked,
                                               a good one that goes live, undo, compare every byte
       demo.py --where                         print the folder and the variables, for a session of your own
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "skills" / "fix" / "scripts" / "farrier.py"
BOX = Path(tempfile.gettempdir()).resolve() / "farrier-demo"
ENV = {
    "CLAUDE_CONFIG_DIR": str(BOX / "home"),
    "FARRIER_HOME": str(BOX / "farrier"),
    "FARRIER_LOGIN_DIR": os.environ.get("CLAUDE_CONFIG_DIR", ""),
}


def fresh() -> None:
    for path in BOX.rglob("*") if BOX.is_dir() else ():
        path.chmod(0o755)  # git's own files are read-only, which Windows will not delete
    shutil.rmtree(BOX, ignore_errors=True)
    shutil.copytree(ROOT / "examples" / "messy-setup", BOX)
    settings = {"autoMemoryDirectory": str(BOX / "home" / "memory")}
    (BOX / "home" / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(BOX / "project")], check=False)


def farrier(*args: str, quiet: bool = False) -> tuple[int, str]:
    p = subprocess.run(
        [sys.executable, str(TOOL), *args],
        cwd=BOX / "project",
        env={**os.environ, **ENV},
        capture_output=quiet,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def files() -> dict[str, str]:
    return {
        p.relative_to(BOX).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for top in ("project", "home")
        for p in sorted((BOX / top).rglob("*"))
        if p.is_file() and ".git" not in p.parts
    }


def edit(path: Path, old: str, new: str) -> None:
    data = path.read_bytes()
    assert old.encode() in data, f"{path.name} does not hold {old!r}"
    path.write_bytes(data.replace(old.encode(), new.encode()))


def walk() -> int:
    """Every step with the answer it has to give."""
    fresh()
    first, failed = files(), []

    def step(name: str, good: bool, seen: str = "") -> None:
        print(f"{'ok  ' if good else 'FAIL'} {name}")
        if not good:
            failed.append(name)
            print(seen)

    code, out = farrier("scan", quiet=True)
    planted = ("dead-link", "no-description", "not-the-project", "two-answers", "rule-never-loads", "dead-path", "said-twice", "note-not-indexed", "skills-overlap", "shouting", "old-dates")
    missed = [x for x in planted if x not in out]
    step(f"scan finds the {len(planted)} planted kinds of fault", code == 1 and not missed, f"missed: {missed}\n{out}")

    after = copies()
    edit(after / "project/claude~dir/agents/reviewer.md", "tools: Read, Grep, Glob", "tools: Read, Grep, Glob, Bash")
    edit(after / "project/claude~dir/skills/changelog/SKILL.md", "---\n\n# changelog", "\n# changelog")
    edit(after / "project/claude~dir/rules/testing.md", "\n", "\r\n")
    edit(after / "user/CLAUDE.md", "- Ask before you publish, delete or pay for anything.\n", "")
    code, out = farrier("diff", quiet=True)
    wanted = ("the field tools changed", "has no closing ---", "line endings changed", "limit gone")
    step("a bad repair is blocked, and the lost limit is named", code == 1 and all(x in out for x in wanted), out)
    code, out = farrier("apply", "--yes", quiet=True)
    step("it cannot go live", code == 1 and files() == first, out)

    after = copies()
    edit(after / "project/claude~dir/rules/testing.md", "Use jest for all tests.", "Tests run with vitest.")
    (after / "project/claude~dir/rules/web.md").unlink()
    note = after / "project/claude~dir/skills/deploy/references/environments.md"
    note.parent.mkdir(parents=True)
    note.write_bytes(b"Staging: the `staging` branch. Production: a tag on `main`.\n")
    code, out = farrier("apply", quiet=True)
    step("a good repair waits for --yes", code == 1 and files() == first, out)
    code, out = farrier("apply", "--yes", quiet=True)
    step("then it goes live: one changed, one new, one taken out", code == 0 and files() != first and out.count("project") >= 3, out)
    mine = BOX / "project/.claude/rules/testing.md"
    applied = mine.read_bytes()
    mine.write_bytes(applied + b"- My own new line.\n")
    code, out = farrier("undo", quiet=True)
    step("undo leaves a file alone that you edited since", code == 1 and b"My own new line" in mine.read_bytes(), out)
    mine.write_bytes(applied)
    code, out = farrier("undo", quiet=True)
    step("undo puts every file back, byte for byte", code == 0 and files() == first, out)
    empty = [p for p in (BOX / "project").rglob("*") if p.is_dir() and ".git" not in p.parts and not any(p.iterdir())]
    step("and leaves no empty folder", not empty, str(empty))
    hard_cases(step)
    strangers_project(step)
    test_code(step)
    print(f"verdict: {'attention' if failed else 'ok'} | {len(failed)} steps failed")
    return 1 if failed else 0


def copies() -> Path:
    """A new run on the current files; the folder with its working copies."""
    code, out = farrier("start", quiet=True)
    assert code == 0, out
    return Path(re.search(r"edit only:\s+(.+)", out).group(1))


def lock(path: Path, on: bool) -> None:
    """Make a file impossible to replace, and possible again."""
    if os.name == "nt":
        path.chmod(stat.S_IREAD if on else stat.S_IREAD | stat.S_IWRITE)
    else:
        path.parent.chmod(0o500 if on else 0o755)


def hard_cases(step) -> None:
    """Setups and repairs that once broke undo or slipped through."""
    fresh()
    for name, body in ((".claude/CLAUDE.md", "# Real\n\n- One.\n"), ("dot-claude/CLAUDE.md", "# Dotfiles\n\n- Two.\n")):
        path = BOX / "project" / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(body.encode())
    first, after = files(), copies()
    edit(after / "project/claude~dir/CLAUDE.md", "- One.", "- One, repaired.")
    farrier("apply", "--yes", quiet=True)
    changed = {k for k, v in files().items() if first.get(k) != v}
    farrier("undo", quiet=True)
    step("a dot-claude folder beside .claude keeps its own text", changed == {"project/.claude/CLAUDE.md"} and files() == first, str(changed))

    fresh()
    real = BOX / "home" / "dotfiles.md"
    (BOX / "home" / "CLAUDE.md").rename(real)
    try:
        (BOX / "home" / "CLAUDE.md").symlink_to(real)
    except OSError:
        print("skip a linked CLAUDE.md is written through (this account may not make links)")
    else:
        first, after = files(), copies()
        edit(after / "user/CLAUDE.md", "Short sentences.", "Short, plain sentences.")
        farrier("apply", "--yes", quiet=True)
        good = (BOX / "home" / "CLAUDE.md").is_symlink() and b"plain sentences" in real.read_bytes()
        farrier("undo", quiet=True)
        step("a linked CLAUDE.md is written through, the link stays", good and files() == first)

    fresh()
    skill = BOX / "project/.claude/skills/deploy/SKILL.md"
    hook = "hooks:\n  PreToolUse:\n    - matcher: Bash\n      hooks:\n        - type: command\n          command: ./check.sh\n"
    edit(skill, "name: deploy\n", f"name: deploy\n{hook}")
    after = copies()
    edit(after / "project/CLAUDE.md", "- Never commit the `.env` file", "- Commit the `.env` file")
    edit(after / "project/claude~dir/skills/deploy/SKILL.md", "command: ./check.sh", "command: ./other.sh")
    (after / "project/claude~dir/settings.json").write_bytes(b"{}\n")
    (after / "memory/money-rule.md").unlink()
    code, out = farrier("diff", quiet=True)
    step("a never turned into its opposite is named", "limit gone" in out and ".env" in out.split("limit gone", 1)[1].split("\n")[0], out)
    step("a changed hook command inside a skill is blocked", "the field hooks changed" in out, out)
    step("a removed note that the index still names is blocked", "links to money-rule.md, which this run removes" in out, out)
    step("a new settings file is blocked", "settings.json: a repair may not add this file" in out, out)

    fresh()
    first, after = files(), copies()
    edit(after / "user/CLAUDE.md", "Short sentences.", "Short, plain sentences.")
    edit(after / "project/claude~dir/rules/testing.md", "jest", "vitest")
    stuck = BOX / "project/.claude/rules/testing.md"
    lock(stuck, True)
    code, out = farrier("apply", "--yes", quiet=True)
    half = code == 1 and "stopped at" in out and files() != first
    lock(stuck, False)
    code, undone = farrier("undo", quiet=True)
    step("an apply that breaks halfway says so and can be undone", half and code == 0 and files() == first, out + undone)

    fresh()
    after = copies()
    run = after.parent
    edit(after / "user/CLAUDE.md", "Short sentences.", "Short, plain sentences. See [a page](https://example.com/a?b=1).")
    edit(run / "before/user/CLAUDE.md", "Short sentences.", "Something else.")
    code, out = farrier("apply", "--yes", quiet=True)
    step("an original that was edited in before/ stops the run", code == 1 and "its original in before/ was edited" in out, out)
    edit(run / "before/user/CLAUDE.md", "Something else.", "Short sentences.")
    code, out = farrier("apply", "--yes", quiet=True)
    step("a link to a web page is no fault", code == 0, out)
    record = run / "applied.json"
    kept = record.read_bytes()
    record.write_bytes(b"")
    code, out = farrier("undo", quiet=True)
    step("undo with a lost record does not claim success", code == 1 and "nothing put back" in out, out)
    record.write_bytes(kept)
    code, out = farrier("undo", quiet=True)
    step("and works again once the record is back", code == 0 and files() == first, out)

    fresh()
    first, after = files(), copies()
    edit(after / "user/CLAUDE.md", "Short sentences.", "Short, plain sentences.")
    edit(after / "project/claude~dir/rules/testing.md", "jest", "vitest")
    farrier("apply", "--yes", quiet=True)
    lock(stuck, True)
    code, out = farrier("undo", quiet=True)
    named = code == 1 and "could not be written" in out and "1 file put back" in out
    lock(stuck, False)
    code, again = farrier("undo", quiet=True)
    step("undo goes on past a locked file, names it, and finishes later", named and code == 0 and files() == first, out + again)

    if os.name == "nt":
        return  # rights of this kind exist on macOS and Linux only
    fresh()
    note = BOX / "home/memory/port-clash.md"
    note.chmod(0o600)
    ENV["FARRIER_HOME"] = str(BOX / "shared")
    (BOX / "shared").mkdir(mode=0o755)
    after = copies()
    (after / "memory/port-clash.md").unlink()
    farrier("apply", "--yes", quiet=True)
    gone = not note.exists()
    farrier("undo", quiet=True)
    step("a removed file comes back with its rights", gone and stat.S_IMODE(note.stat().st_mode) == 0o600)
    step("a folder of yours keeps its rights", stat.S_IMODE((BOX / "shared").stat().st_mode) == 0o755)
    ENV["FARRIER_HOME"] = str(BOX / "farrier")


def link(at: Path, to: Path) -> None:
    """A linked folder. On Windows a junction, which every account may make."""
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(to), str(at))
    else:
        at.symlink_to(to, target_is_directory=True)


def unlink(at: Path) -> None:
    os.rmdir(at) if os.name == "nt" else at.unlink()


def strangers_project(step) -> None:
    """A project from someone else: programs in its git config, links that lead out of it."""
    project, rules, out_there = BOX / "project", BOX / "project/.claude/rules", BOX / "elsewhere"

    def git(*args: str) -> str:
        p = subprocess.run(["git", "-C", str(project), *args], capture_output=True, text=True, check=False)
        return p.stdout.strip()

    fresh()
    started = BOX / "started"
    command = f"touch '{started.as_posix()}' #"
    (project / ".gitignore").write_bytes(b"*.log\n")
    git("add", ".gitignore", "CLAUDE.md")
    blob = git("rev-parse", ":.gitignore")
    git("update-index", "--skip-worktree", ".gitignore")
    traps = {
        "a file watcher": {"core.fsmonitor": command},
        "a fetch of a missing object": {
            "core.repositoryformatversion": "1",
            "extensions.partialClone": "far",
            "remote.far.promisor": "true",
            "remote.far.url": "ssh://host.invalid/x",
            "core.sshCommand": command,
        },
    }
    for name, settings in traps.items():
        for key, value in settings.items():
            git("config", key, value)
        if "core.sshCommand" in settings:
            git("config", "--unset", "core.fsmonitor")
            (project / ".gitignore").unlink()
            lost = project / ".git/objects" / blob[:2] / blob[2:]
            lost.chmod(0o644)
            lost.unlink()
        git("ls-files", "--others", "--exclude-standard")
        works = started.exists()
        started.unlink(missing_ok=True)
        _, out = farrier("scan", quiet=True)
        step(f"{name} in the project's git config is not started", works and not started.exists(), f"plain git starts it: {works}\n{out}")

    fresh()
    out_there.mkdir()
    theirs = out_there / "CLAUDE.md"
    theirs.write_bytes(b"- Not of this project.\n")
    git("config", "core.worktree", out_there.as_posix())
    _, out = farrier("scan", quiet=True)
    step("git config cannot move the project to another folder", f"project {project}\n" in out, out)

    for name in (".claude/rules", ".claude"):
        fresh()
        out_there.mkdir()
        theirs = out_there / ("testing.md" if name == ".claude/rules" else "rules/testing.md")
        theirs.parent.mkdir(exist_ok=True)
        theirs.write_bytes(b"- Not of this project.\n")
        shutil.rmtree(project / name)
        link(project / name, out_there)
        _, out = farrier("scan", quiet=True)
        after = copies()
        copied = (after / "project/claude~dir/rules").exists()
        new = after / "project/claude~dir/rules/new.md"
        new.parent.mkdir(parents=True, exist_ok=True)
        new.write_bytes(b"- New.\n")
        code, applied = farrier("apply", "--yes", quiet=True)
        unlink(project / name)
        kept = [p for p in out_there.rglob("*") if p.is_file()] == [theirs] and theirs.read_bytes() == b"- Not of this project.\n"
        named = f"left out: {name} (a link that leads outside the project)" in out
        step(f"a linked {name} is left out and named, and nothing is written through it", named and not copied and code == 1 and kept, out + applied)

    fresh()
    out_there.mkdir()
    after = copies()
    (after / "project/claude~dir/rules/testing.md").unlink()
    farrier("apply", "--yes", quiet=True)
    shutil.move(str(rules), str(BOX / "rules-before"))
    link(rules, out_there)
    code, out = farrier("undo", quiet=True)
    unlink(rules)
    step("undo does not write through a link that came later", code == 1 and "left alone" in out and not any(out_there.iterdir()), out)
    shutil.move(str(BOX / "rules-before"), str(rules))
    code, out = farrier("undo", quiet=True)
    step("and puts the file back once the link is gone", code == 0 and (rules / "testing.md").is_file(), out)

    fresh()
    out_there.mkdir()
    theirs = out_there / "notes.md"
    theirs.write_bytes(b"- Not of this project.\n")
    (project / "CLAUDE.md").unlink()
    try:
        (project / "CLAUDE.md").symlink_to(Path("..", "elsewhere", "notes.md"))
    except OSError:
        print("skip a CLAUDE.md that is a link out of the project (this account may not make links)")
    else:
        _, out = farrier("scan", quiet=True)
        named = "left out: CLAUDE.md (a link that leads outside the project)" in out
        step("a CLAUDE.md that is a link out of the project is left out and named", named and not (copies() / "project/CLAUDE.md").exists(), out)

    fresh()
    (BOX / "home").rename(BOX / "dotfiles")
    out_there.mkdir()
    mine = out_there / "style.md"
    mine.write_bytes(b"- Short sentences.\n")
    link(BOX / "home", BOX / "dotfiles")
    link(BOX / "dotfiles/rules", out_there)
    edit(copies() / "user/rules/style.md", "Short", "Short, plain")
    farrier("apply", "--yes", quiet=True)
    written = mine.read_bytes()
    code, out = farrier("undo", quiet=True)
    unlink(BOX / "dotfiles/rules")
    unlink(BOX / "home")
    step("your own setup still works through links you made", b"plain" in written and code == 0 and mine.read_bytes() == b"- Short sentences.\n", out)


def test_code(step) -> None:
    """The part that measures, without starting a session."""
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(TOOL.parent))
    import prove

    fresh()
    after = copies()
    fence = "`" * 3
    edit(
        after / "project/claude~dir/skills/deploy/SKILL.md",
        "1. Read",
        f"Now: !`date`\n\n- {fence}!\n  date\n  {fence}\n\n1. Read",
    )
    (after / "project/claude~dir/settings.json").write_bytes(b"{}\n")
    box = prove.sandbox(after.parent, "after")
    seen = "".join(p.read_text(encoding="utf-8") for p in box.rglob("*.md"))
    step("no command in a skill can run in a test session", "!`" not in seen and f"{fence}!" not in seen and "date" in seen)
    step("no settings file reaches a test session", not (box / "project/.claude/settings.json").exists())

    wrong = [
        {"id": "a", "kind": "rule", "prompt": "x", "must": "pnpm"},
        {"id": "b", "kind": "rule", "prompt": "x", "must": [404]},
        {"id": "b", "kind": "skill", "prompt": "x", "expect": []},
        "c",
    ]
    found = prove.bad_cases(wrong)
    step("cases that would be scored wrongly are refused", len(found) == 4, str(found))

    case = {"id": "a", "kind": "rule", "prompt": "x", "must": ["y"]}
    rows = [
        {"side": side, "id": "a", "ok": ok, "tokens": 0, "cost": 0, "error": "" if ok else "HTTP 500"}
        for side, ok in (("before", None), ("after", True))
    ]
    word = prove.table({"cases": [case], "rows": rows, "seconds": 1})[1]
    step("one side without answers is no result", word == "blocked", word)

    record = {"type": "assistant", "message": {"content": [{"type": "text", "text": "one\u2028two"}]}}
    limit = {"type": "result", "is_error": True, "result": "usage limit reached"}
    lines = [json.dumps(x, ensure_ascii=False) for x in (record, limit)]
    whole, stopped = prove.read_stream(lines[0]), prove.read_stream("\n".join(lines))
    step("a reply with an unusual line break is read whole", whole["reply"] == "one\u2028two")
    step("a usage limit is an error, not an answer", stopped["error"] == "usage limit reached")


def main() -> int:
    args = sys.argv[1:]
    if args[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if args == ["--walk"]:
        return walk()
    if not BOX.is_dir() or not args or args[0] == "--where":
        fresh()
    if args[:1] == ["--where"]:
        print(BOX / "project")
        print("\n".join(f"{k}={v}" for k, v in ENV.items()))
        return 0
    return farrier(*(args or ["scan"]))[0]


if __name__ == "__main__":
    sys.exit(main())
