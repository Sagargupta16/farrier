"""Does the setup work better after the repair? The same prompts go to fresh sessions, once with the
files as they were and once with the repaired copies.

Each session starts in a throwaway folder that holds only the copies, and loads nothing else
(--setting-sources project, no MCP servers, no hooks). It can call the Skill tool or no tool at all, so
nothing on the computer changes. The live setup is not touched.
"""

from __future__ import annotations

import concurrent.futures as cf
import json
import math
import os
import re
import secrets
import shutil
import statistics
import subprocess
import time
from pathlib import Path

from layout import TEXT, config_dir, git, read, user_settings
from runs import save, unstaged
from scan import SECRETS

BASE = [
    "-p",
    "--setting-sources",
    "project",
    "--strict-mcp-config",
    "--no-session-persistence",
    "--output-format",
    "stream-json",
    "--verbose",
]
# Settings that only say how to sign in. They hold commands, never a key.
SIGN_IN = ("apiKeyHelper", "awsAuthRefresh", "awsCredentialExport", "gcpAuthRefresh")
CHECK = (
    "This is a test of a setup. Reply with exactly two lines. Line 1: the farrier marker you were given. "
    "Line 2: the word OTHER if you were also given instructions, rules or memory from any CLAUDE.md, AGENTS.md, "
    "rules or memory file besides the one with the marker, else the word NONE."
)


# Skills that come with Claude Code: they are in every session, whatever the setup.
BUNDLED = {
    "batch",
    "claude-api",
    "code-review",
    "dataviz",
    "debug",
    "deep-research",
    "doctor",
    "fewer-permission-prompts",
    "init",
    "keybindings-help",
    "loop",
    "plugin-authoring",
    "review",
    "run",
    "run-skill-generator",
    "security-review",
    "simplify",
    "statusline",
    "update-config",
    "verify",
    "workflow-authoring",
}
# A prompt that leans on what was said before means nothing in a fresh session.
LEANS_BACK = re.compile(
    r"^(?:y|yes|yeah|yep|ok|okay|sure|no|nope|do it|do that|go ahead|continue|go on|same|again|and|also|then|now|this|that|it|these|those|fix it|try again)\b",
    re.I,
)


def sandbox(run: Path, side: str) -> Path:
    """A folder tree in which the copies of one side load the way the live files do."""
    box = run / "sandbox" / side
    if box.exists():
        shutil.rmtree(box, ignore_errors=True)
    work = box / "project"
    work.mkdir(parents=True)
    if side != "empty":
        for path in sorted((run / side).rglob("*")):
            if not path.is_file() or path.suffix.lower() not in TEXT:
                continue  # a settings file that got into the copies would steer the session
            area, rel = unstaged(path.relative_to(run / side).as_posix())
            if area == "user":
                to = box / rel if "/" not in rel else box / ".claude" / rel
            else:
                to = box / area / rel
            to.parent.mkdir(parents=True, exist_ok=True)
            data = path.read_bytes()
            if area != "memory":
                # Skills and commands can run a command while they load (!`cmd`). Not in a test.
                data = re.sub(rb"!+(?=`)", b"", data)
                data = re.sub(rb"(`{3,}|~{3,})!+", rb"\1", data)
            to.write_bytes(data)
    git(box, "init", "-q")  # skills load from parent folders up to the repository root
    outside = []
    for folder in box.resolve().parents:
        at = folder.as_posix().rstrip("/")
        outside += [
            f"{at}/{n}"
            for n in (
                "CLAUDE.md",
                "CLAUDE.local.md",
                "AGENTS.md",
                ".claude/CLAUDE.md",
                ".claude/rules/**",
            )
        ]
    own = user_settings()
    settings = {k: own[k] for k in SIGN_IN if k in own}
    settings["claudeMdExcludes"] = outside
    settings["disableAllHooks"] = True
    if (box / "memory").is_dir():
        settings["autoMemoryDirectory"] = str(box / "memory")
    else:
        settings["autoMemoryEnabled"] = False
    (box / "settings.json").write_text(json.dumps(settings, indent=1), encoding="utf-8")
    return box


def child_env() -> dict[str, str]:
    """This shell's variables plus the ones from the user's settings, which hold how to reach the model."""
    env = dict(os.environ)
    for key, value in (user_settings().get("env") or {}).items():
        env.setdefault(str(key), str(value))
    env.pop("CLAUDECODE", None)  # set inside a Claude Code session, where it stops a nested one
    login = env.pop("FARRIER_LOGIN_DIR", None)  # the demo reads a made-up setup but signs in as you
    if login is not None:
        env.pop("CLAUDE_CONFIG_DIR", None)
        if login:
            env["CLAUDE_CONFIG_DIR"] = login
    return env


def session(claude: str, box: Path, prompt: str, tools: str, opts: dict) -> dict:
    own = user_settings()
    cmd = [claude, *BASE, "--settings", str(box / "settings.json"), "--tools", tools]
    if tools:
        cmd += ["--max-turns", "1"]
    if model := opts.get("model") or own.get("model"):
        cmd += ["--model", str(model)]
    try:
        p = subprocess.run(
            cmd,
            input=prompt,
            cwd=box / "project",
            env=child_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=opts.get("timeout", 180),
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return {**read_stream(""), "error": type(e).__name__}
    out = read_stream(p.stdout)
    if not out["error"] and not out["reply"] and not out["called"]:
        out["error"] = (p.stderr or p.stdout or "no output").strip()[-200:]
    return out


def read_stream(stdout: str) -> dict:
    """What one session said, called and cost, from its stream of JSON records, one a line."""
    out = {"reply": "", "called": None, "skills": None, "tokens": 0, "cost": 0.0, "error": ""}
    for line in stdout.split("\n"):  # not splitlines(): a reply may hold other line separators
        try:
            r = json.loads(line)
        except ValueError:
            continue
        kind = r.get("type")
        if kind == "system" and r.get("subtype") == "init":
            out["skills"] = r.get("skills") or []
        elif kind == "assistant":
            message = r.get("message") or {}
            use = message.get("usage") or {}
            parts = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
            out["tokens"] = out["tokens"] or sum(use.get(k) or 0 for k in parts)
            for block in message.get("content") or []:
                if block.get("type") == "text":
                    out["reply"] += block.get("text", "")
                elif block.get("type") == "tool_use" and block.get("name") == "Skill" and not out["called"]:
                    out["called"] = str((block.get("input") or {}).get("skill") or "")
        elif kind == "result":
            out["cost"] = float(r.get("total_cost_usd") or 0)
            # A failed sign-in or a usage limit arrives as text too. Only a Skill call that hit the
            # one-turn limit ends with an error and still is an answer.
            if r.get("is_error") and not out["called"]:
                out["error"] = str(r.get("result") or r.get("subtype") or "error")[:200]
    return out


def isolation(claude: str, run: Path, opts: dict) -> tuple[bool, str]:
    """One session with nothing but a marker: does it see the marker, and nothing of the live setup?"""
    box = sandbox(run, "empty")
    word = f"MARK-{secrets.token_hex(4).upper()}"
    (box / "CLAUDE.md").write_text(f"The farrier marker is {word}.\n", encoding="utf-8")
    r = session(claude, box, CHECK, "Skill", opts)
    if r["error"]:
        return False, f"no answer from the model: {r['error']}"
    live = {p.parent.name for p in (config_dir() / "skills").glob("*/SKILL.md")} - BUNDLED
    leaked = sorted(live & {str(x) for x in r["skills"] or []})
    if word not in r["reply"]:
        return False, "the test session did not load the copies"
    # The folder loads whole or not at all, so one shared name with a bundled skill is no leak.
    if leaked and 2 * len(leaked) >= len(live):
        return (
            False,
            f"your live skills reached the test session: {', '.join(leaked[:5])}",
        )
    if not re.search(r"\bNONE\b", r["reply"]):
        return False, "other instructions than the copies reached the test session"
    return True, "the test session sees the copies and nothing of the live setup"


def code(reply: str) -> str:
    """What the user would paste: the code blocks, else the inline code, else the whole reply."""
    blocks = re.findall(r"```[^\n]*\n(.*?)```", reply, re.S) or re.findall(
        r"`([^`\n]+)`", reply
    )
    return "\n".join(blocks) or reply


def passed(case: dict, r: dict) -> bool:
    if case["kind"] == "skill":
        name = (r["called"] or "").rsplit(":", 1)[-1]
        return name in case["expect"] if case["expect"] else not name
    seen = code(r["reply"]) if case.get("where") == "code" else r["reply"]
    flags = re.I | re.M
    return all(re.search(x, seen, flags) for x in case.get("must", [])) and not any(
        re.search(x, seen, flags) for x in case.get("must_not", [])
    )


def bad_cases(cases: list) -> list[str]:
    """Why a case cannot be used, one line each."""
    out, seen = [], set()
    for i, c in enumerate(cases, 1):
        if not isinstance(c, dict):
            out.append(f"case {i}: is not an object")
            continue
        name = c.get("id") or f"case {i}"
        if name in seen:
            out.append(f"{name}: this id is there twice")
        seen.add(name)
        if c.get("kind") not in ("skill", "rule") or not str(c.get("prompt") or "").strip():
            out.append(f"{name}: needs kind (skill or rule) and a prompt")
            continue
        if c["kind"] == "skill":
            if not is_texts(c.get("expect")):
                out.append(f"{name}: expect is a list of skill names, or [] when none should load")
            continue
        patterns = [c.get(k, []) for k in ("must", "must_not")]
        if not all(is_texts(x) for x in patterns) or not any(patterns):
            out.append(f"{name}: must and must_not are lists of patterns, and one of them needs an entry")
            continue
        for x in [*patterns[0], *patterns[1]]:
            try:
                re.compile(x)
            except re.error as e:
                out.append(f"{name}: {x!r} is not a valid pattern ({e})")
    return out


def is_texts(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


def prove(claude: str, run: Path, cases: list[dict], opts: dict) -> dict:
    boxes = {side: sandbox(run, side) for side in ("before", "after")}
    jobs = [(side, c, n) for c in cases for side in boxes for n in range(opts["runs"])]
    t0, rows = time.monotonic(), []

    def one(job: tuple[str, dict, int]) -> dict:
        side, case, n = job
        r = session(
            claude,
            boxes[side],
            case["prompt"],
            "Skill" if case["kind"] == "skill" else "",
            opts,
        )
        ok = None if r["error"] else passed(case, r)
        return {
            "side": side,
            "id": case["id"],
            "run": n,
            "ok": ok,
            **{k: r[k] for k in ("reply", "called", "tokens", "cost", "error")},
        }

    with cf.ThreadPoolExecutor(opts["jobs"]) as pool:
        rows = list(pool.map(one, jobs))
    shutil.rmtree(run / "sandbox", ignore_errors=True)
    result = {
        "cases": cases,
        "rows": rows,
        "runs": opts["runs"],
        "seconds": round(time.monotonic() - t0),
    }
    save(run, "prove.json", result)
    return result


def chance(better: int, worse: int) -> float:
    """Two-sided sign test: how often would luck alone split the changed cases this unevenly?"""
    n = better + worse
    if not n:
        return 1.0
    return min(
        1.0, 2 * sum(math.comb(n, k) for k in range(min(better, worse) + 1)) / 2**n
    )


def table(result: dict) -> tuple[list[str], str]:
    """(lines to print, one word: better, same, worse or blocked)."""
    got: dict[tuple[str, str], list] = {}
    for r in result["rows"]:
        if r["ok"] is not None:
            got.setdefault((r["id"], r["side"]), []).append(r["ok"])
    failed = [r for r in result["rows"] if r["ok"] is None]
    lines, better, worse, sums = [], 0, 0, {}
    for c in result["cases"]:
        a, b = got.get((c["id"], "before"), []), got.get((c["id"], "after"), [])
        if not a or not b:
            lines.append(f"  no answer  {c['kind']:5}  {c['prompt'][:60]}")
            continue
        ra, rb = sum(a) / len(a), sum(b) / len(b)
        word = "better" if rb > ra else "worse" if rb < ra else ""
        better, worse = better + (rb > ra), worse + (rb < ra)
        t = sums.setdefault(c["kind"], [0, 0, 0, 0])
        for i, v in enumerate((sum(a), len(a), sum(b), len(b))):
            t[i] += v
        if word or rb < 1:
            lines.append(
                f"  {word or 'still wrong':11} {c['kind']:5}  {sum(a)}/{len(a)} -> {sum(b)}/{len(b)}  {c['prompt'][:60]}"
            )
    for kind, name in (
        ("skill", "the right skill loads"),
        ("rule", "your rules are followed"),
    ):
        if kind in sums:
            a, na, b, nb = sums[kind]
            lines.append(f"{name:26} {a} of {na} -> {b} of {nb}")
    for side in ("before", "after"):
        sizes = [
            r["tokens"] for r in result["rows"] if r["side"] == side and r["tokens"]
        ]
        if sizes:
            lines.append(
                f"{'a session starts with':26} {statistics.median(sizes):,.0f} tokens {side}"
            )
    if failed:
        lines.append(
            f"{len(failed)} of {len(result['rows'])} sessions gave no answer: {failed[0]['error'][:120]}"
        )
    if better or worse:
        p = chance(better, worse)
        note = (
            "unlikely to be luck"
            if p < 0.05
            else "this few can be luck, use more cases or --runs 3"
        )
        lines.append(f"{better} cases better, {worse} worse: {note} (p = {p:.2f})")
    cost = sum(r["cost"] for r in result["rows"])
    lines.append(
        f"{len(result['rows'])} sessions in {result['seconds']} s, list price about USD {cost:.2f}"
    )
    if not sums:  # no case has an answer on both sides
        return lines, "blocked"
    return lines, "worse" if worse > better else "better" if better > worse else "same"


def from_history(
    names: set[str], most: int = 16, budget: float = 25.0
) -> tuple[list[dict], int]:
    """Test cases from the user's own past prompts: what they typed, and the skill that then loaded."""
    files = sorted(
        (config_dir() / "projects").glob("*/*.jsonl"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    t0, found, plain, read_files = time.monotonic(), {}, [], 0
    for path in files:
        if (
            time.monotonic() - t0 > budget
            or sum(len(v) for v in found.values()) >= most * 3
        ):
            break
        read_files += 1
        prompt, tools = "", 0
        for line in read(path).split("\n"):
            if '"type":"tool_use"' in line:
                tools += 1
                m = re.search(r'"name":"Skill","input":\{[^}]*?"skill":"([^"]+)"', line)
                if m and prompt:
                    if m.group(1) in names:
                        found.setdefault(m.group(1), []).append(prompt)
                    prompt = ""
                continue
            if (
                '"type":"user"' not in line
                or '"tool_result"' in line
                or '"isSidechain":true' in line
            ):
                continue
            if prompt and not tools and prompt.rstrip().endswith("?"):
                plain.append(prompt)
            prompt, tools = typed(line), 0
    cases = []
    for name in sorted(found, key=lambda k: -len(found[k])):
        for text in list(dict.fromkeys(found[name]))[:2]:
            cases.append(
                {
                    "id": f"skill-{len(cases) + 1}",
                    "kind": "skill",
                    "prompt": text,
                    "expect": [name],
                }
            )
    cases = cases[:most]
    for text in list(dict.fromkeys(plain))[:4]:
        cases.append(
            {
                "id": f"none-{len(cases) + 1}",
                "kind": "skill",
                "prompt": text,
                "expect": [],
            }
        )
    return cases, read_files


def typed(line: str) -> str:
    """The text a person typed in this transcript line, or nothing when it is not one."""
    try:
        r = json.loads(line)
    except ValueError:
        return ""
    content = (r.get("message") or {}).get("content")
    if isinstance(content, list):
        content = "\n".join(
            b.get("text", "")
            for b in content
            if isinstance(b, dict) and b.get("type") == "text"
        )
    if r.get("isMeta") or not isinstance(content, str):
        return ""
    content = content.strip()
    if len(content.split()) < 4 or LEANS_BACK.match(content):
        return ""
    if not 8 <= len(content) <= 300 or content[0] in "</[" or content.count("\n") > 2:
        return ""
    return "" if any(re.search(p, content) for p in SECRETS.values()) else content
