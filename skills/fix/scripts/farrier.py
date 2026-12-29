#!/usr/bin/env python3
"""farrier: check, repair, test and undo a Claude Code setup (instructions, rules, skills, agents, memory).

usage:
  farrier.py scan  [--project DIR] [--scope user,project,memory] [--skip a,b] [--history] [--json] [--all]
                   read-only: what is broken, contradictory, out of date or heavy
  farrier.py start [--project DIR] [--scope ...] [--skip a,b]
                   copy the setup to ~/.farrier/runs/<id>/before and /after; the repair edits only after/
  farrier.py cases [--run ID]
                   propose test cases from your own past prompts (written to the run folder, never sent anywhere)
  farrier.py diff  [--run ID]
                   what the repair changed, what blocks it, and which limits went away
  farrier.py prove [--run ID] [--check | --live] [--runs N] [--jobs N] [--model M]
                   the same prompts before and after, in fresh sessions; without a flag it only counts them
  farrier.py apply [--run ID] --yes
                   put the repaired copies live; the originals stay in before/
  farrier.py undo  [--run ID] [--force]
                   put the originals back; a file edited since then is left alone
  farrier.py runs  list the runs

--run defaults to the newest run, for undo to the newest one that is live. The last line is always "verdict: <word> | <reason>".

exit codes:
  0  ok
  1  attention: findings, a blocked repair, a worse result, files left alone by undo
  2  usage: unknown flag, no such run, unreadable cases.json
  3  blocked: no claude on PATH, or no session reached the model
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

sys.dont_write_bytecode = True  # the plugin folder is not ours to write in
sys.path.insert(0, str(Path(__file__).resolve().parent))

import layout
import prove as proof
import runs
import scan as checks

SHOWN = 40


def files(n: int) -> str:
    return f"{n} file{'' if n == 1 else 's'}"


def say(word: str, reason: str) -> None:
    print(f"verdict: {word} | {reason}")


def scope_of(a: argparse.Namespace) -> set[str]:
    wanted = {x.strip() for x in a.scope.split(",") if x.strip()}
    if not wanted or wanted - set(layout.AREAS):
        print(f"--scope takes {', '.join(layout.AREAS)}", file=sys.stderr)
        raise SystemExit(2)
    return wanted


def gather(a: argparse.Namespace):
    project = layout.project_root(Path(a.project).expanduser())
    items, left = layout.collect(
        scope_of(a), project, {x.strip() for x in a.skip.split(",") if x.strip()}
    )
    return project, items, left


def kinds(items) -> str:
    names = {
        "skill-file": "skill files",
        "memory-index": "memory index",
        "memory": "memory notes",
        "instructions": "instruction files",
    }
    count = Counter(i.kind for i in items)
    return ", ".join(
        f"{n} {names.get(k, k + ('s' if n != 1 else ''))}" for k, n in count.items()
    )


def size_line(pairs) -> str:
    w = checks.weight(pairs)
    parts = ", ".join(f"{k} {v:,}" for k, v in w.items() if v)
    return f"every session starts with {sum(w.values()):,} characters of it, about {sum(w.values()) // 4:,} tokens ({parts})"


def tally(found) -> str:
    count = Counter(f.level for f in found)
    return ", ".join(f"{count[x]} {x}" for x in checks.LEVELS if count[x]) or "nothing"


def cmd_scan(a: argparse.Namespace) -> int:
    project, items, left = gather(a)
    pairs = [(i, layout.read(i.live)) for i in items]
    found = checks.scan(pairs, project, history=a.history)
    if a.json:
        print(
            json.dumps(
                {
                    "project": str(project),
                    "files": len(items),
                    "left_out": left,
                    "weight": checks.weight(pairs),
                    "findings": [asdict(f) for f in found],
                },
                indent=1,
            )
        )
        return 1 if found else 0
    print(f"farrier scan | {files(len(items))} | project {project}")
    if not items:
        say("ok", "no setup files in this scope")
        return 0
    print(kinds(items))
    print(size_line(pairs))
    if left:
        print(f"left out: {', '.join(left[:6])}{' ...' if len(left) > 6 else ''}")
    for f in found if a.all else found[:SHOWN]:
        print(f"{f.level:8} {f.check:16} {f.file}:{f.line}  {f.what}")
    if len(found) > SHOWN and not a.all:
        print(f"... and {len(found) - SHOWN} more, add --all")
    say("attention" if found else "ok", f"{tally(found)} in {files(len(items))}")
    return 1 if found else 0


def cmd_start(a: argparse.Namespace) -> int:
    project, items, left = gather(a)
    if not items:
        say("attention", "no setup files in this scope, nothing copied")
        return 1
    roots = {
        "user": str(layout.config_dir()),
        "project": str(project),
        "memory": str(layout.memory_dir(project)),
    }
    try:
        run = runs.start(items, roots, sorted(scope_of(a)))
    except (OSError, ValueError) as e:
        say("blocked", f"nothing copied: {e}")
        return 1
    found = checks.scan([(i, layout.read(i.live)) for i in items], project)
    runs.save(run, "scan.json", {"findings": [asdict(f) for f in found]})
    print(f"farrier start | run {run.name} | {kinds(items)}")
    if left:
        print(f"left out: {', '.join(left[:6])}{' ...' if len(left) > 6 else ''}")
    print(f"edit only:  {(run / 'after').as_posix()}")
    print(f"originals:  {(run / 'before').as_posix()}")
    say(
        "ok",
        f"{files(len(items))} copied, the live setup is untouched; the scan found {tally(found)}",
    )
    return 0


def the_run(a: argparse.Namespace, live: bool = False) -> Path:
    run = runs.pick(a.run, live)
    if run is None:
        print(
            f"no run {a.run or ''} in {runs.home() / 'runs'}; start one with: farrier.py start".replace(
                "  ", " "
            ),
            file=sys.stderr,
        )
        raise SystemExit(2)
    return run


def sides(run: Path) -> tuple[Path, dict[str, list]]:
    """The files of a run with the text of each side, so both can be scanned as if they were live."""
    manifest = runs.load(run)
    out: dict[str, list] = {"before": [], "after": []}
    for f in manifest["files"]:
        item = layout.Item(f["kind"], f["area"], Path(f["live"]), f["rel"])
        for side in out:
            path = run / side / f["name"]
            if path.is_file():
                out[side].append((item, layout.read(path)))
    return Path(manifest["roots"]["project"]), out


def cmd_diff(a: argparse.Namespace) -> int:
    run = the_run(a)
    found = runs.changes(run)
    print(
        f"farrier diff | run {run.name} | {len(found)} of {len(runs.load(run)['files'])} files differ"
    )
    for c in found:
        plus, minus = runs.counts(c["old"], c["new"])
        print(
            f"{c['how']:8} {c['name']}  +{plus} -{minus} lines, {len(c['old']):,} -> {len(c['new']):,} bytes"
        )
    if not found:
        say("ok", "after/ equals before/, nothing to apply")
        return 0
    project, both = sides(run)
    print(f"before: {size_line(both['before'])}")
    print(f"after:  {size_line(both['after'])}")
    print(
        f"findings: {tally(checks.scan(both['before'], project))} -> {tally(checks.scan(both['after'], project))}"
    )
    lost = runs.lost_limits(run)
    for name, n, line in lost:
        print(f"limit gone  before/{name}:{n}  {line[:150]}")
    bad = runs.faults(run)
    for name, why in bad:
        print(f"blocks      {name}: {why}")
    if bad:
        say(
            "blocked",
            f"{len(bad)} faults to put right in after/ before this can go live",
        )
        return 1
    if lost:
        say(
            "attention",
            f"{len(lost)} lines that set a limit went away: each needs the owner's yes, or put it back",
        )
        return 1
    say("ok", f"{files(len(found))} ready to go live")
    return 0


def cases_of(run: Path) -> list[dict]:
    path = run / "cases.json"
    if not path.is_file():
        return []
    try:
        cases = json.loads(layout.read(path))["cases"]
    except (ValueError, KeyError, TypeError):
        print(f'{path}: not readable, it needs a list under "cases"', file=sys.stderr)
        raise SystemExit(2) from None
    for i, c in enumerate(cases if isinstance(cases, list) else [], 1):
        if isinstance(c, dict):
            c.setdefault("id", f"case-{i}")
    wrong = proof.bad_cases(cases)
    if wrong:
        print("\n".join(wrong), file=sys.stderr)
        raise SystemExit(2)
    return cases


def cmd_cases(a: argparse.Namespace) -> int:
    run = the_run(a)
    path = run / "cases.json"
    if path.is_file():
        cases = cases_of(run)
        print(
            f"farrier cases | run {run.name} | {path.as_posix()} is there already, not replaced"
        )
    else:
        names = {
            f["rel"].split("/")[-2]
            for f in runs.load(run)["files"]
            if f["kind"] == "skill"
        }
        cases, read_files = proof.from_history(names)
        note = "kind skill: expect names the skill that should load, [] when none should. kind rule: must and must_not are patterns for the reply."
        runs.save(run, "cases.json", {"note": note, "cases": cases})
        print(
            f"farrier cases | run {run.name} | read {read_files} transcripts, wrote {path.as_posix()}"
        )
    for c in cases:
        print(
            f"{c['kind']:5} {', '.join(c.get('expect') or []) or c.get('rule', '(no skill)')[:40]:28} {c['prompt'][:80]!r}"
        )
    rules = sum(c["kind"] == "rule" for c in cases)
    if not rules:
        say(
            "attention",
            f"{len(cases)} skill cases, no rule cases yet: add 5 to 10 that test what the instructions ask for",
        )
        return 1
    say("ok", f"{len(cases) - rules} skill cases, {rules} rule cases")
    return 0


def cmd_prove(a: argparse.Namespace) -> int:
    run = the_run(a)
    opts = {"runs": a.runs, "jobs": a.jobs, "model": a.model, "timeout": a.timeout}
    cases = [] if a.check else cases_of(run)
    if not a.check and not cases:
        print(
            "no cases.json in this run; make one with: farrier.py cases",
            file=sys.stderr,
        )
        return 2
    total = 1 + len(cases) * a.runs * 2
    print(
        f"farrier prove | run {run.name} | {len(cases)} cases, {total} short session{'s' if total != 1 else ''}"
    )
    if not a.check and not a.live:
        say(
            "ok",
            f"nothing started: --live runs {total} sessions, which count as your normal Claude usage",
        )
        return 0
    claude = shutil.which("claude")
    if not claude:
        say("blocked", "claude is not on PATH")
        return 3
    sound, why = proof.isolation(claude, run, opts)
    print(f"isolation: {why}")
    if not sound:
        signed_out = why.startswith("no answer")
        say("blocked", "run this in a terminal where claude is signed in" if signed_out else "the test would not be fair, so it did not start")
        return 3
    if a.check:
        say("ok", "test sessions work on this computer")
        return 0
    lines, word = proof.table(proof.prove(claude, run, cases, opts))
    print("\n".join(lines))
    if word == "blocked":
        say(
            "blocked",
            "no case has an answer on both sides, so nothing was compared; is claude signed in here?",
        )
        return 3
    say(
        "attention" if word == "worse" else "ok",
        {
            "better": "the repaired setup does better",
            "same": "no difference measured",
            "worse": "the repaired setup does worse, do not apply it",
        }[word],
    )
    return 1 if word == "worse" else 0


def cmd_apply(a: argparse.Namespace) -> int:
    run = the_run(a)
    print(f"farrier apply | run {run.name}")
    if (run / "applied.json").is_file():
        say("attention", "this run is live already; undo it first, or start a new run")
        return 1
    found, bad = runs.changes(run), runs.faults(run)
    for name, why in bad:
        print(f"blocks      {name}: {why}")
    if bad or not found:
        say(
            "blocked" if bad else "ok",
            f"{len(bad)} faults, nothing written" if bad else "nothing to apply",
        )
        return 1 if bad else 0
    if not a.yes:
        say(
            "attention",
            f"{files(len(found))} would change; nothing written without --yes",
        )
        return 1
    done, error = runs.apply(run)
    for f in done:
        print(f"{f['how']:8} {f['live']}")
    back = f"farrier.py undo --run {run.name}"
    if error:
        print(f"stopped at  {error}")
        say("attention", f"{len(done)} of {len(found)} files are live. Take them back with: {back}")
        return 1
    say("ok", f"{files(len(done))} live. Take it back with: {back}")
    return 0


def cmd_undo(a: argparse.Namespace) -> int:
    run = the_run(a, live=True)
    print(f"farrier undo | run {run.name}")
    if not (run / "applied.json").is_file():
        say("ok", "this run is not live, nothing to undo")
        return 0
    try:
        back, left = runs.undo(run, force=a.force)
    except ValueError as e:
        say("blocked", f"nothing put back: {e}")
        return 1
    for name, why in left:
        print(f"left alone  {name}: {why}; its original is before/{name}")
    if left:
        say("attention", f"{files(len(back))} put back, {len(left)} left alone (--force overwrites edited ones and keeps a copy)")
        return 1
    say("ok", f"{files(len(back))} put back")
    return 0


def cmd_runs(a: argparse.Namespace) -> int:
    found = runs.every()
    print(f"farrier runs | {runs.home() / 'runs'}")
    for run in found:
        state = (
            "live"
            if (run / "applied.json").is_file()
            else "undone"
            if (run / "undone.json").is_file()
            else "not applied"
        )
        print(
            f"{run.name}  {state:12} {len(runs.changes(run)):4} changed of {len(runs.load(run)['files'])} files"
        )
    say("ok", f"{len(found)} runs")
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    sub = ap.add_subparsers(dest="command", required=True, metavar="command")

    def command(name: str, call, about: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=about, allow_abbrev=False)
        p.set_defaults(call=call)
        return p

    for name, call, about in (
        ("scan", cmd_scan, "read-only check of the setup"),
        ("start", cmd_start, "copy the setup into a new run"),
    ):
        p = command(name, call, about)
        p.add_argument(
            "--project",
            default=".",
            metavar="DIR",
            help="project folder (default: here)",
        )
        p.add_argument(
            "--scope",
            default="user,project,memory",
            help="comma list of user, project, memory (default: all three)",
        )
        p.add_argument(
            "--skip",
            default="",
            metavar="NAMES",
            help="skills to leave out, for example ones a vendor maintains",
        )
        if name == "scan":
            p.add_argument(
                "--history",
                action="store_true",
                help="also read local transcripts for skills that never load",
            )
            p.add_argument(
                "--json", action="store_true", help="print the result as JSON"
            )
            p.add_argument(
                "--all",
                action="store_true",
                help=f"print every finding, not the first {SHOWN}",
            )
    for name, call, about in (
        ("cases", cmd_cases, "propose test cases from past prompts"),
        ("diff", cmd_diff, "compare before/ and after/"),
        ("prove", cmd_prove, "run the same prompts before and after"),
        ("apply", cmd_apply, "put after/ live"),
        ("undo", cmd_undo, "put before/ back"),
    ):
        p = command(name, call, about)
        p.add_argument("--run", metavar="ID", help="which run (default: the newest)")
        if name == "prove":
            how = p.add_mutually_exclusive_group()
            how.add_argument(
                "--check",
                action="store_true",
                help="one session: do isolated test sessions work here?",
            )
            how.add_argument("--live", action="store_true", help="start the sessions")
            p.add_argument(
                "--runs",
                type=int,
                default=1,
                metavar="N",
                help="sessions per case and side (default 1)",
            )
            p.add_argument(
                "--jobs",
                type=int,
                default=6,
                metavar="N",
                help="sessions at the same time (default 6)",
            )
            p.add_argument(
                "--model",
                metavar="M",
                help="model to test on (default: the one in your settings)",
            )
            p.add_argument(
                "--timeout",
                type=int,
                default=180,
                metavar="SEC",
                help="longest one session may take (default 180)",
            )
        if name == "apply":
            p.add_argument(
                "--yes", action="store_true", help="write; without it nothing changes"
            )
        if name == "undo":
            p.add_argument(
                "--force",
                action="store_true",
                help="also overwrite files edited after apply",
            )
    command("runs", cmd_runs, "list the runs")
    a = ap.parse_args()
    if getattr(a, "runs", 1) < 1 or getattr(a, "jobs", 1) < 1:
        ap.error("--runs and --jobs take 1 or more")
    return a.call(a)


if __name__ == "__main__":
    sys.exit(main())
