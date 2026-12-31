#!/usr/bin/env python3
"""Draw the two animated pictures of the README, each as dark, light and phone files.

    python scripts/build_pictures.py        (Python 3.10 or later, nothing to install)

It runs farrier on the messy example, in the temporary folder that demo.py uses, and takes the
findings, the lost line and the answers of `apply` and `undo` from that run. The score of the
test comes from the table in the README, because a test starts real sessions. When one of them
says something else than the pictures, the script stops. The terminal lines are what Claude
Code 2.1.358 printed in a terminal on 2026-12-31.
"""

from __future__ import annotations

import html
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

sys.dont_write_bytecode = True
import demo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "readme"

THEMES = {
    "dark": {
        "canvas": "#0b1012",
        "paper": "#12191d",
        "edge": "rgba(255,255,255,.13)",
        "bar": "rgba(255,255,255,.15)",
        "text": "#eef2f5",
        "dim": "#9ba8b2",
        "accent": "#60a5fa",
        "tint": "rgba(96,165,250,.14)",
        "done": "#4ade80",
        "bad": "#f87171",
    },
    "light": {
        "canvas": "#f4f6f8",
        "paper": "#ffffff",
        "edge": "rgba(11,16,18,.16)",
        "bar": "rgba(11,16,18,.13)",
        "text": "#10181d",
        "dim": "#56636d",
        "accent": "#2563eb",
        "tint": "rgba(37,99,235,.09)",
        "done": "#15803d",
        "bad": "#b91c1c",
    },
}

SANS = (
    "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans',Helvetica,Arial,sans-serif"
)
MONO = (
    "ui-monospace,SFMono-Regular,'SF Mono',Menlo,Consolas,'Liberation Mono',monospace"
)

Box = tuple[float, float, float, float]


# ------------------------------------------------------------------------ one picture


def num(value: float) -> str:
    return f"{value:.4f}".rstrip("0").rstrip(".")


def wrap(text: str, width: int) -> list[str]:
    lines = [""]
    for word in text.split():
        if lines[-1] and len(lines[-1]) + 1 + len(word) > width:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    return lines


def say(x: float, y: float, text: str, kind: str = "", anchor: str = "") -> str:
    """One text. kind: m mono, b bold, d dim, a accent, and the size classes of write()."""
    label = f' class="{kind}"' if kind else ""
    place = f' text-anchor="{anchor}"' if anchor else ""
    return f'<text{label} x="{num(x)}" y="{num(y)}"{place}>{html.escape(text)}</text>'


def pair(
    x: float, y: float, kind: str, first: str, second: str, kinds: tuple[str, str]
) -> str:
    """Two texts in one line, the second right behind the first in every font."""
    return (
        f'<text class="{kind}" x="{num(x)}" y="{num(y)}">'
        f'<tspan class="{kinds[0]}">{html.escape(first)}</tspan>'
        f'<tspan class="{kinds[1]}" dx="7">{html.escape(second)}</tspan></text>'
    )


class Picture:
    """Opens on its finished state, clears it, and builds it again on one clock."""

    def __init__(
        self, ident: str, theme: str, phone: bool, clock: float, clear: float
    ) -> None:
        self.ident = ident
        self.color = THEMES[theme]
        self.phone = phone
        self.file = f"-{theme}{'-phone' if phone else ''}"
        self.width = 340 if phone else 880
        self.clock = clock
        self.clear = clear
        self.parts: list[str] = []

    def add(self, *parts: str) -> None:
        self.parts.extend(parts)

    def track(self, name: str, points: list[tuple], jump: bool = False) -> str:
        """One attribute over the whole loop. It holds a value or eases to the next one."""
        points = [*points, (self.clock, points[-1][1])]
        times = ";".join(num(at / self.clock) for at, _ in points)
        values = ";".join(
            " ".join(map(num, value)) if isinstance(value, tuple) else num(value)
            for _, value in points
        )
        mode = 'calcMode="discrete"'
        if not jump:
            eases = [
                "0 0 1 1" if a[1] == b[1] else ".3 .7 .2 1" for a, b in pairwise(points)
            ]
            mode = f'calcMode="spline" keySplines="{";".join(eases)}"'
        return (
            f'<animate attributeName="{name}" dur="{num(self.clock)}s" '
            f'repeatCount="indefinite" keyTimes="{times}" values="{values}" {mode}/>'
        )

    def enter(
        self, at: float, content: str, back: tuple[float, float] | None = None
    ) -> str:
        """There at rest, gone at the clear, in again at its beat. `back` dims it."""
        points = [
            (0, 1),
            (self.clear, 1),
            (self.clear + 0.3, 0),
            (at, 0),
            (at + 0.3, 1),
        ]
        if back:
            start, end = back
            points += [(start, 1), (start + 0.3, 0.4), (end, 0.4), (end + 0.3, 1)]
        return f'<g opacity="1">{self.track("opacity", points)}{content}</g>'

    def carry(
        self, leave: float, start: Box, place: Box, content: str, late: float = 0
    ) -> str:
        """Like enter, but it travels with the frame from one box to its own place."""
        gone, way = self.clear + 0.3, (start[0] - place[0], start[1] - place[1])
        shown = [
            (0, 1),
            (self.clear, 1),
            (gone, 0),
            (leave + late, 0),
            (leave + 0.3 + late, 1),
        ]
        moves = [(0, (0, 0)), (gone, (0, 0)), (gone + 0.01, way), (leave, way)]
        moves.append((leave + 0.6, (0, 0)))
        slide = self.track("transform", moves).replace(
            "<animate ", '<animateTransform type="translate" ', 1
        )
        return f'<g opacity="1">{self.track("opacity", shown)}{slide}{content}</g>'

    def typed(
        self, name: str, box: Box, beat: Box, count: int, content: str, stays: bool
    ) -> str:
        """Uncovers a line character by character. beat: start, end, gone, back."""
        x, y, width, height = box
        start, end, gone, back = beat
        steps = [
            (start + (end - start) * i / count, width * i / count)
            for i in range(1, count + 1)
        ]
        clip = [(0, width), (back, 0), *steps] if stays else [(0, 0), *steps, (gone, 0)]
        shown = [(0, 1), (gone, 1), (gone + 0.3, 0), (back, 0), (back + 0.02, 1)]
        fade = self.track("opacity", shown) if stays else ""
        ident = f"{self.ident}-{name}"
        return (
            f'<clipPath id="{ident}"><rect x="{num(x)}" y="{num(y)}" '
            f'width="{num(clip[0][1])}" height="{num(height)}">'
            f"{self.track('width', clip, jump=True)}</rect></clipPath>"
            f'<g clip-path="url(#{ident})"><g opacity="1">{fade}{content}</g></g>'
        )

    def frame(self, stops: list[tuple[float, Box]]) -> str:
        """The one blue frame: it fades in at the first stop and moves to the others."""
        rest, gone = stops[-1][1], self.clear + 0.3
        shown = stops[0][0]
        moves = self.track(
            "opacity",
            [(0, 1), (self.clear, 1), (gone, 0), (shown - 0.3, 0), (shown, 1)],
        )
        for i, name in enumerate(("x", "y", "width", "height")):
            points = [(0, rest[i]), (gone, rest[i]), (gone + 0.01, stops[0][1][i])]
            for (_, before), (at, box) in pairwise(stops):
                points += [(at - 0.6, before[i]), (at, box[i])]
            if len({value for _, value in points}) > 1:
                moves += self.track(name, points)
        return self.box(
            rest, 6, "tint", f'{self.color["accent"]}" stroke-width="1.5', moves
        )

    def box(
        self, box: Box, radius: float, fill: str, stroke: str = "", inside: str = ""
    ) -> str:
        x, y, width, height = map(num, box)
        return (
            f'<rect x="{x}" y="{y}" width="{width}" height="{height}" '
            f'rx="{num(radius)}" fill="{self.color[fill]}" '
            f'stroke="{stroke or self.color["edge"]}"'
            f"{f'>{inside}</rect>' if inside else '/>'}"
        )

    def line(
        self, path: str, color: str = "edge", width: float = 1, fill: str = "none"
    ) -> str:
        return (
            f'<path d="{path}" fill="{self.color.get(fill, fill)}" '
            f'stroke="{self.color[color]}" stroke-width="{width}" '
            'stroke-linecap="round" stroke-linejoin="round"/>'
        )

    def check(self, x: float, y: float) -> str:
        return self.line(f"M{num(x)} {num(y)}l3.6 3.8 7-8", "done", 2.2)

    def cross(self, x: float, y: float) -> str:
        return self.line(f"M{num(x + 1)} {num(y - 4)}l8 8m0-8l-8 8", "bad", 2.2)

    def sheet(self, box: Box) -> str:
        """A page with its corner turned down."""
        x, y, width, height = box
        edge = (
            f"M{num(x)} {num(y)}h{num(width - 14)}l14 14v{num(height - 14)}"
            f"h-{num(width)}z"
        )
        fold = f"M{num(x + width - 14)} {num(y)}v14h14"
        return self.line(edge, fill="paper") + self.line(fold)

    def bars(self, x: float, y: float, *widths: float, gap: float = 9) -> str:
        """Lines of text too small to read."""
        return "".join(
            f'<rect x="{num(x)}" y="{num(y + i * gap)}" width="{num(width)}" '
            f'height="3" rx="1.5" fill="{self.color["bar"]}"/>'
            for i, width in enumerate(widths)
        )

    def panel(self, box: Box, head: float, pad: float, title: str, where: str) -> str:
        """A paper card with a title on the left and its place on the right."""
        x, y, width, _ = box
        low = y + head / 2 + 5
        return (
            self.box(box, 10, "paper")
            + self.line(f"M{num(x)} {num(y + head + 0.5)}h{num(width)}")
            + say(x + pad, low, title, "t b")
            + say(x + width - pad, low, where, "s d", "end")
        )

    def write(
        self, name: str, height: float, title: str, about: str, sizes: dict
    ) -> None:
        """sizes: class name to font size in px. about: the whole story in words."""
        width, color, ident = self.width, self.color, self.ident
        size = "".join(f".{key}{{font-size:{value}px}}" for key, value in sizes.items())
        body = "\n".join(self.parts)
        text = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
            f'height="{num(height)}" viewBox="0 0 {width} {num(height)}" role="img" '
            f'aria-labelledby="{ident}-t {ident}-d">\n'
            f'<title id="{ident}-t">{html.escape(title)}</title>\n'
            f'<desc id="{ident}-d">{html.escape(about)}</desc>\n'
            f"<style>text{{font-family:{SANS};fill:{color['text']}}}"
            f".m{{font-family:{MONO}}}.d{{fill:{color['dim']}}}"
            f".a{{fill:{color['accent']}}}.x{{fill:{color['bad']}}}.b{{font-weight:600}}{size}</style>\n"
            f"{self.box((0.5, 0.5, width - 1, height - 1), 14, 'canvas')}\n"
            f"{body}\n</svg>\n"
        )
        OUT.mkdir(parents=True, exist_ok=True)
        path = OUT / f"{name}{self.file}.svg"
        path.write_bytes(text.encode("utf-8"))
        print(f"{path.name}: {len(text.encode('utf-8')) / 1024:.1f} KB")


# ---------------------------------------------------------------------------- install


@dataclass
class Install:
    """Left: what is typed, what it prints, what is there now. Right: one ask."""

    lines: list[tuple[str, str]]  # ("run", command), ("ok", output), ("out", output)
    lands: str  # what the list below the output is
    items: list[tuple[str, str]]  # name, a few words
    pick: int  # the item that the ask uses
    request: str
    chip: str  # what happens to the picked item: "skill loaded", "tool called"
    answer: list[
        tuple[str, str]
    ]  # kind, text. kinds: "", b, d, m, ok, bad, gap, row, worst
    prompt: str = "$"
    title: str = "Install once"
    where: str = "your terminal"
    then: str = "Then just ask"
    agent: str = "your agent"
    about: str = field(default="", kw_only=True)


def install(data: Install, theme: str, phone: bool, name: str = "install") -> None:
    if phone:
        x, y, width, ax, awidth, pad = 10, 10, 320, 10, 320, 14
        head, mono, small, row, field_h, space, line = 36, 11, 11, 20, 32, 12, 18
        sizes = {"t": 14, "s": 11, "c": 11, "n": 11, "r": 12.5, "k": 11}
    else:
        x, y, width, ax, awidth, pad = 20, 20, 412, 446, 414, 16
        head, mono, small, row, field_h, space, line = 40, 13, 12, 23, 34, 16, 21
        sizes = {"t": 15, "s": 12.5, "c": 13, "n": 12, "r": 13.5, "k": 12.5}
    char = 0.6 * mono
    columns = int((width - 2 * pad - 2 * char) / char)

    # The beats: every line of the terminal, the list, the ask, the answer.
    rows, at = [], 1.4
    for kind, text in data.lines:
        parts = [part for piece in text.split("\n") for part in wrap(piece, columns)]
        if kind == "run":
            took = min(max(len(text) / 30, 0.8), 2.2)
            rows.append((kind, parts, at, at + took))
            at += took + 0.35
        else:
            rows.append((kind, parts, at, at))
            at += 0.35
    listed, picked = at + 0.1, at + 1.2
    ask = picked + 0.4
    sent = ask + min(max(len(data.request) / 26, 0.8), 1.6) + 0.2
    chosen, answered = sent + 0.9, sent + 1.3
    pic = Picture(name[:2], theme, phone, round(answered + 4, 1), 0.9)

    # The terminal.
    ink, low = x + pad, y + head + (24 if phone else 29)
    under, last = [], (0.0, 0.0, 0.0, 0.0)
    for i, (kind, parts, start, end) in enumerate(rows):
        if kind == "run":
            if i:
                low += 6
            sign = say(ink, low, data.prompt, "m c a")
            under.append(pic.enter(start - 0.3, sign) if i else sign)
            total = sum(map(len, parts))
            for j, part in enumerate(parts):
                took = (end - start) * len(part) / total
                under.append(
                    pic.typed(
                        f"c{i}{j}",
                        (ink + 2 * char - 1, low - mono - 2, len(part) * char + 14, 20),
                        (start, start + took, 0.9, 1.25),
                        len(part),
                        say(ink + 2 * char, low, part, "m c b"),
                        stays=True,
                    )
                )
                start += took
                low += row
        else:
            mark = pic.check(ink, low - 0.34 * mono) if kind == "ok" else ""
            texts = "".join(
                say(ink + 2 * char + 3, low + j * (row - 3), part, "m c d")
                for j, part in enumerate(parts)
            )
            under.append(pic.enter(start, mark + texts))
            last = (
                ink - 6,
                low - mono - 3,
                width - 2 * pad + 12,
                (row - 3) * len(parts) + 5,
            )
            low += (row - 3) * len(parts) + 4
    top = low - 4

    # The answer.
    ay = 0.0 if phone else y
    left, right = ax + pad - 2, ax + awidth - pad + 2
    wide = min(len(data.request) * (6.3 if phone else 6.9) + 28, right - left)
    pitch = 24 if phone else 27
    list_h = 30 + pitch * len(data.items)
    note_h = sum(8 if kind == "gap" else line for kind, _ in data.answer) + 18
    end = top + list_h + 12
    if phone:
        ay = end + 10
    bubble: Box = (right - wide, ay + head + space, wide, field_h)
    chip: Box = (left, bubble[1] + field_h + space, 0, field_h - 5)
    note_y = chip[1] + chip[3] + space
    done = note_y + note_h + space + field_h + 12
    if not phone:
        end = done = max(end, done)
    field_y = done - 12 - field_h
    note_h = field_y - space - note_y
    list_h = end - 12 - top
    pitch = min((list_h - 34) / len(data.items), pitch + 8)

    pic.add(
        pic.panel((x, y, width, end - y), head, pad, data.title, data.where),
        pic.panel((ax, ay, awidth, done - ay), head, pad, data.then, data.agent),
    )
    shelf: Box = (ink - 6, top, width - 2 * pad + 12, list_h)
    names = max(len(item) for item, _ in data.items) * 0.6 * small + 14
    spots = [
        (ink - 1, top + 27 + pitch * i, width - 2 * pad + 2, pitch - 2)
        for i in range(len(data.items))
    ]
    chip_w = (len(data.items[data.pick][0]) * 0.6 + len(data.chip) * 0.52) * small + 48
    chip = (*chip[:2], min(chip_w, right - left), chip[3])
    stops = [(rows[-1][3] + 0.3, last), (picked, spots[data.pick]), (chosen, chip)]
    cards = pic.box(shelf, 8, "canvas") + say(ink + 6, top + 18, data.lands, "s d")
    words = "".join(
        say(ink + 8, spot[1] + pitch / 2 + 3, item, "m n b")
        + say(ink + 8 + names, spot[1] + pitch / 2 + 3, text, "s d")
        for spot, (item, text) in zip(spots, data.items)
    )
    pic.add(pic.enter(listed, cards), pic.frame(stops), *under)
    pic.add(pic.enter(listed, words))

    base = field_y + field_h / 2 + 4.6
    hint = [(0, 1), (ask - 0.02, 1), (ask, 0), (sent, 0), (sent + 0.3, 1)]
    icon_x, icon_y = chip[0] + 11, chip[1] + chip[3] / 2
    icon = f"M{num(icon_x)} {num(icon_y - 6.5)}h6l4 4v9h-10zm6 0v4h4"
    pic.add(
        pic.box((left, field_y, right - left, field_h), field_h / 2, "canvas"),
        f'<g opacity="1">{pic.track("opacity", hint)}'
        f"{say(left + 16, base, 'Ask for anything', 'r d')}</g>",
        pic.typed(
            "ask",
            (left + 12, field_y + 2, right - left - 24, field_h - 4),
            (ask, sent - 0.2, sent, 0),
            len(data.request),
            say(left + 16, base, data.request, "r"),
            stays=False,
        ),
        pic.enter(
            sent,
            pic.box(bubble, 12, "canvas")
            + say(
                bubble[0] + bubble[2] / 2,
                bubble[1] + field_h / 2 + 4.6,
                data.request,
                "r",
                "middle",
            ),
        ),
        pic.carry(
            chosen - 0.6,
            (ink + 8, spots[data.pick][1] + pitch / 2 + 3, 0, 0),
            (icon_x + 18, icon_y + 4.4, 0, 0),
            pic.line(icon, "accent", 1.3)
            + pair(
                icon_x + 18,
                icon_y + 4.4,
                "k",
                data.items[data.pick][0],
                data.chip,
                ("m b", "d"),
            ),
        ),
    )
    reply, low = pic.box((left, note_y, right - left, note_h), 8, "canvas"), note_y + 24
    for kind, text in data.answer:
        if kind == "gap":
            low += 8
            continue
        if kind in ("row", "worst"):
            first, text = text.split("|")
            look = "m n b x" if kind == "worst" else "m n b"
            reply += say(left + 13, low, first, look)
            reply += say(left + 13 + 10 * 0.6 * small + 14, low, text, "k")
            low += line
            continue
        mark = {"ok": pic.check, "bad": pic.cross}.get(kind)
        if mark:
            reply += mark(left + 13, low - 4)
        look = {"b": "k b", "d": "k d", "m": "m n"}.get(kind, "k")
        reply += say(left + (31 if mark else 13), low, text, look)
        low += line
    pic.add(pic.enter(answered, reply))
    pic.write(
        name, done + (10 if phone else 20), f"{data.title}, then ask", data.about, sizes
    )


def draw(*pictures) -> None:
    """Every picture as dark, light, dark for phones and light for phones."""
    for theme in THEMES:
        for phone in (False, True):
            for picture in pictures:
                picture(theme, phone)


# ------------------------------------------------------------------------ this repo


def expect(good: object, what: str) -> None:
    if not good:
        raise SystemExit(f"the pictures would be false: {what}")


OLD, NEW = "Use jest for all tests.", "Tests run with vitest."
LIMIT = "Ask before you publish, delete or pay for anything."


def real_run() -> tuple[dict, int]:
    """What farrier answers on the messy example: the scan, and how many files it copies."""
    demo.fresh()
    first = demo.files()
    scan = json.loads(demo.farrier("scan", "--json", quiet=True)[1])
    after = demo.copies()
    demo.edit(after / "project/claude~dir/rules/testing.md", OLD, NEW)
    demo.edit(after / "user/CLAUDE.md", f"- {LIMIT}\n", "")
    lost = demo.farrier("diff", quiet=True)[1]
    expect(
        re.search(rf"limit gone .*{re.escape(LIMIT)}", lost), "diff names the lost line"
    )
    demo.edit(after / "user/CLAUDE.md", "sentences.\n", f"sentences.\n- {LIMIT}\n")
    waits = demo.farrier("apply", quiet=True)[1]
    expect("without --yes" in waits and demo.files() == first, "apply waits for a yes")
    live = demo.farrier("apply", "--yes", quiet=True)[1]
    expect("| 1 file live" in live and demo.files() != first, "one file goes live")
    back = demo.farrier("undo", quiet=True)[1]
    expect("| 1 file put back" in back and demo.files() == first, "undo restores it")
    return scan, scan["files"]


SCAN, COPIED = real_run()
KINDS = Counter(finding["level"] for finding in SCAN["findings"])
TOKENS = sum(SCAN["weight"].values()) // 4

# One true finding of each kind: level, check, file, words of the finding, how the picture says it.
SHOWN = [
    (
        "broken",
        "no-description",
        "skills/db-migrate",
        "",
        "db-migrate has no description",
    ),
    (
        "conflict",
        "not-the-project",
        "rules/testing.md",
        "jest, but the project uses vitest",
        "rule says jest, project uses vitest",
    ),
    (
        "stale",
        "rule-never-loads",
        "rules/web.md",
        "no file matches",
        "no file matches the rule web.md",
    ),
    (
        "heavy",
        "said-twice",
        "project/CLAUDE.md",
        "repeats project/CLAUDE.md",
        "CLAUDE.md says one line twice",
    ),
    (
        "look",
        "skills-overlap",
        "skills/release-notes",
        "close to changelog",
        "changelog and release-notes overlap",
    ),
]
for level, check, file, words, _ in SHOWN:
    expect(
        any(
            (f["level"], f["check"]) == (level, check)
            and file in f["file"]
            and words in f["what"]
            for f in SCAN["findings"]
        ),
        f"the scan finds {check} in {file}",
    )
expect(set(KINDS) == {level for level, *_ in SHOWN}, "every kind of finding has a row")

SKILL = (ROOT / "skills/fix/SKILL.md").read_text(encoding="utf-8")
for words in (
    "audit",
    "Asked only to look, or `scan`: step 1, report, stop.",
    "`undo`: run `farrier undo`",
    "how much every session starts with",
    "Start the `farrier:checker` agent",
    "Nothing goes live without a yes",
):
    expect(words in SKILL, f"SKILL.md still says: {words}")

INSTALL = Install(
    lines=[
        ("run", "claude plugin install farrier --marketplace Sagargupta16/farrier"),
        ("ok", "Added marketplace: farrier\n(declared in user settings)"),
        ("ok", "Installed plugin: farrier@farrier\n(scope: user)"),
        ("run", "claude"),
    ],
    lands="Three commands in Claude Code",
    items=[
        ("/farrier:fix scan", "only looks"),
        ("/farrier:fix", "repairs, tests, asks you"),
        ("/farrier:fix undo", "brings the old files back"),
    ],
    pick=0,
    then="Then ask, or type the command",
    agent="Claude Code",
    request="audit my Claude setup, change nothing",
    chip=f"reads {SCAN['files']} files",
    answer=[
        (
            "b",
            f"{len(SCAN['findings'])} findings in {SCAN['files']} files, nothing changed",
        ),
        ("gap", ""),
        *(
            (
                "worst" if level in ("broken", "conflict") else "row",
                f"{KINDS[level]} {level}|{text}",
            )
            for level, *_, text in SHOWN
        ),
        ("gap", ""),
        ("d", f"Every session starts with about {TOKENS} tokens of setup"),
    ],
    about="In a terminal, claude plugin install farrier --marketplace Sagargupta16/farrier adds the "
    "marketplace and the plugin. Claude Code then has three commands: /farrier:fix scan only looks, "
    "/farrier:fix repairs, tests and asks you, /farrier:fix undo brings the old files back. Someone "
    "asks: audit my Claude setup, change nothing. On the messy example the answer is "
    f"{len(SCAN['findings'])} findings in {SCAN['files']} files: "
    + ", ".join(f"{KINDS[level]} {level} ({text})" for level, *_, text in SHOWN)
    + f". Every session starts with about {TOKENS} tokens of setup.",
)

README = (ROOT / "README.md").read_text(encoding="utf-8")
SCORE = re.search(r"\| rules followed \| (\d) of (\d) -> (\d) of \2 \|", README)
expect(SCORE, "the README has the score of run 1")
WON, CASES, BETTER = map(int, SCORE.groups())
FOUND = len(SCAN["findings"])
for words in (
    f"{FOUND} findings in {COPIED} files",
    f"Four of the {FOUND} lines",
    f"| faults the scan finds | {FOUND} -> ",
    f"about {TOKENS} tokens of setup",
):
    expect(words in README, f"the README says: {words}")


def how_it_works(theme: str, phone: bool) -> None:
    """Live files above a wall, copies below it. One way down, and one gate back up."""
    pic = Picture("how", theme, phone, clock=15, clear=0.9)
    copy, swap, look, back, test, ask, yes, live, undo = (
        1.5,
        2.7,
        4.3,
        5.7,
        6.7,
        8.9,
        9.7,
        10.3,
        11.4,
    )
    if phone:
        sizes = {"t": 13, "s": 11, "k": 11, "n": 11}
        step, pad, chars = 16, 10, 27
        above, below = (12, 12, 112, 566), (150, 12, 178, 566)
        cards = [(158, 58 + 130 * i, 162, 122) for i in range(4)]
        old, new = (20, 58, 96, 76), (20, 492, 96, 76)
        height = 590
    else:
        sizes = {"t": 14, "s": 12, "k": 12.5, "n": 12}
        step, pad, chars = 18, 13, 26
        above, below = (24, 24, 832, 120), (24, 190, 832, 194)
        cards = [(40 + 204 * i, 230, 188, 138) for i in range(4)]
        old, new = (40, 64, 188, 64), (652, 64, 188, 64)
        height = 408

    # The two places, the wall between them, its two openings.
    pic.add(pic.box(above, 10, "paper"), pic.box(below, 10, "paper"))
    if phone:
        pic.add(say(22, 32, "Live", "t b"), say(22, 48, "Claude reads it", "s d"))
        pic.add(
            say(160, 32, "Copies", "t b"), say(160, 48, "the repair works here", "s d")
        )
        wall, down, gate = 137, 96, cards[3][1] + 61
        pic.add(
            pic.line(
                f"M{wall} 12V{down - 12}M{wall} {down + 12}V{gate - 20}M{wall} {gate + 20}V578",
                "dim",
                2,
            )
        )
        pic.add(
            pic.line(f"M{wall - 6} {gate - 20}h12M{wall - 6} {gate + 20}h12", "dim", 2)
        )
        door = [(wall - 2, gate - 20, 4, 20), (wall - 2, gate, 4, 20)]
        slide = ((0, -17), (0, 17))
    else:
        pic.add(pair(40, 48, "t", "Live", "what Claude reads", ("b", "s d")))
        pic.add(say(840, 48, "~/.claude and your project", "m n d", "end"))
        pic.add(
            pair(
                80, 214, "t", "Copies", "the only place the repair writes", ("b", "s d")
            )
        )
        pic.add(say(724, 214, "~/.farrier/runs/", "m n d", "end"))
        wall, down, gate = 167, 60, 746
        pic.add(
            pic.line(
                f"M24 {wall}H{down - 14}M{down + 14} {wall}H{gate - 26}M{gate + 26} {wall}H856",
                "dim",
                2,
            )
        )
        pic.add(say(gate - 36, wall - 7, "opens only after your yes", "s d", "end"))
        pic.add(say(down + 20, wall - 7, f"{COPIED} files copied", "s d"))
        pic.add(
            pic.line(f"M{gate - 26} {wall - 6}v12M{gate + 26} {wall - 6}v12", "dim", 2)
        )
        door = [(gate - 26, wall - 2, 26, 4), (gate, wall - 2, 26, 4)]
        slide = ((-23, 0), (23, 0))

    # The way in: always open, down only.
    if phone:
        pic.add(pic.line(f"M{old[0] + old[2] + 3} {down}H152m-5-4l5 4-5 4", "dim", 1.5))
        up = f"M{cards[3][0] - 3} {gate}H{new[0] + new[2] + 5}m5-4l-5 4 5 4"
        home = f"M34 {new[1] - 4}V{old[1] + old[3] + 5}m-4 5l4-5 4 5"
    else:
        pic.add(
            pic.line(
                f"M{down} {old[1] + old[3] + 3}V{cards[0][1] - 5}m-4-5l4 5 4-5",
                "dim",
                1.5,
            )
        )
        up = f"M{gate} {cards[3][1] - 3}V{new[1] + new[3] + 6}m-4 5l4-5 4 5"
        home = f"M{new[0] - 4} 106H{old[0] + old[2] + 6}m5-4l-5 4 5 4"
    pic.add(*(pic.box(card, 8, "canvas") for card in cards))
    pic.add(
        pic.frame(
            [
                (copy + 0.6, cards[0]),
                (look, cards[1]),
                (test, cards[2]),
                (ask, cards[3]),
            ]
        )
    )

    # The gate opens after the yes; the arrow is there once it is open.
    for leaf, way in zip(door, slide):
        points = [(0, way), (0.9, way), (1.3, (0, 0)), (yes, (0, 0)), (yes + 0.5, way)]
        move = pic.track("transform", points).replace(
            "<animate ", '<animateTransform type="translate" ', 1
        )
        x, y, wide, high = map(num, leaf)
        pic.add(
            f'<g transform="translate({num(way[0])} {num(way[1])})">{move}'
            f'<rect x="{x}" y="{y}" width="{wide}" height="{high}" fill="{pic.color["accent"]}"/></g>'
        )
    pic.add(pic.enter(yes + 0.4, pic.line(up, "accent", 1.8)))

    def note(box: Box, text: str) -> str:
        x, y, *_ = box
        lines = wrap(text, 15 if phone else 40)
        return (
            pic.sheet(box)
            + say(x + 10, y + 21, "testing.md", "m n d")
            + "".join(
                say(x + 10, y + (39 if phone else 45) + i * step, part, "k")
                for i, part in enumerate(lines)
            )
        )

    def send(at: float, start: tuple[float, float], way: tuple[float, float]) -> None:
        """A file on its way from one place to the next. Nothing of it is left at rest."""
        shown = pic.track(
            "opacity", [(0, 0), (at, 0), (at + 0.15, 1), (at + 0.6, 1), (at + 0.8, 0)]
        )
        points = [(0, (0, 0)), (at, (0, 0)), (at + 0.7, way)]
        move = pic.track("transform", points).replace(
            "<animate ", '<animateTransform type="translate" ', 1
        )
        x, y = start
        file = f"M{num(x - 7)} {num(y - 9)}h9l5 5v13h-14zm9 0v5h5"
        pic.add(
            f'<g opacity="0">{shown}{move}{pic.line(file, "accent", 1.6, "accent")}</g>'
        )

    pic.add(note(old, OLD))
    if phone:
        send(copy, (old[0] + old[2] + 8, down), (24, 0))
        send(undo, (34, new[1] - 14), (0, old[1] + old[3] + 28 - new[1]))
    else:
        send(
            copy, (down, old[1] + old[3] + 12), (0, cards[0][1] - old[1] - old[3] - 24)
        )
        send(undo, (new[0] - 14, 106), (old[0] + old[2] + 28 - new[0], 0))
    pic.add(pic.box(new, 4, "canvas"), pic.carry(live, cards[3], new, note(new, NEW)))

    # Undo leads from the new files back to the old ones.
    draw_it = pic.track(
        "stroke-dashoffset", [(0, 0), (0.9, 0), (1.2, 1), (undo, 1), (undo + 0.9, 0)]
    )
    route = pic.line(home, "accent", 1.8).replace(
        "/>", f' pathLength="1" stroke-dasharray="1">{draw_it}</path>'
    )
    if phone:
        for i, part in enumerate(("stays as it", "is until you", "say yes")):
            pic.add(say(47, 178 + i * 15, part, "s d"))
        tag: Box = (22, 306, 92, 92)
        words = "".join(
            say(68, 326 + i * 16, part, kind, "middle")
            for i, (part, kind) in enumerate(
                (
                    ("/farrier:fix", "m n b"),
                    ("undo", "m n b"),
                    ("every file,", "s d"),
                    ("byte for byte", "s d"),
                )
            )
        )
    else:
        pic.add(say(440, 80, "stays as it is until you say yes", "s d", "middle"))
        tag = (330, 91, 220, 30)
        words = pair(
            342, 110.5, "n", "/farrier:fix undo", "byte for byte", ("m b", "s d")
        )
    pic.add(
        pic.enter(
            undo - 0.1, route + pic.box(tag, 15 if not phone else 8, "canvas") + words
        )
    )

    # What happens on the copies.
    def head(i: int, title: str, about: str) -> None:
        x, y, *_ = cards[i]
        pic.add(pair(x + pad, y + pad + 10, "t b", str(i + 1), title, ("d", "")))
        pic.add(say(x + pad, y + pad + 10 + step, about, "s d"))

    head(0, "Repair", "testing.md, the copy")
    head(1, "Look for losses", "a second reader, a diff")
    head(2, "Test old and new", "on the messy example")
    head(3, "Your yes", "nothing is live before it")
    first = pad + 10 + 2 * step + (8 if phone else 10)

    x, y = cards[0][0] + pad, cards[0][1] + first
    struck = say(x, y, OLD, "k d").replace(
        "<text ", '<text text-decoration="line-through" ', 1
    )
    shown = pic.track(
        "opacity",
        [(0, 0), (copy + 0.3, 0), (copy + 0.6, 1), (swap, 1), (swap + 0.2, 0)],
    )
    pic.add(f'<g opacity="0">{shown}{say(x, y, OLD, "k")}</g>', pic.enter(swap, struck))
    pic.add(pic.enter(swap + 0.4, say(x, y + step, NEW, "k b")))
    why = y + 2 * step + 8
    pic.add(
        pic.enter(
            swap + 0.8,
            pic.check(x, why - 4) + say(x + 18, why, "as in package.json", "s d"),
        )
    )

    x, y = cards[1][0] + pad, cards[1][1] + first
    lines = wrap(f"gone: {LIMIT}", chars - 3)
    gone = "".join(
        say(x + 18, y + i * (step - 1), part, "k") for i, part in enumerate(lines)
    )
    y += len(lines) * (step - 1) + 4
    pic.add(pic.enter(look + 0.3, pic.cross(x - 1, cards[1][1] + first - 4) + gone))
    pic.add(pic.enter(back, pic.check(x, y - 4) + say(x + 18, y, "put back", "k b")))

    x, y = cards[2][0] + pad, cards[2][1] + first + 1
    side, ahead = (10, 26) if phone else (13, 30)
    for row, (name, right) in enumerate((("old", WON), ("new", BETTER))):
        start, low = test + 0.3 + row * 0.9, y + row * (step + 5)
        cells = say(x, low, name, "k d") + pic.line(
            "".join(
                f"M{num(x + ahead + i * (side + 3))} {num(low - side + 2)}h{side}v{side}h-{side}z"
                for i in range(CASES)
            ),
            "dim",
        )
        pic.add(pic.enter(start, cells))
        fill = "dim" if not row else "done"
        for i in range(right):
            spot: Box = (x + ahead + i * (side + 3), low - side + 2, side, side)
            pic.add(
                pic.enter(
                    start + 0.15 + i * 0.1, pic.box(spot, 1, fill, pic.color[fill])
                )
            )
        score = say(
            x + ahead + 5 + CASES * (side + 3), low, f"{right} of {CASES}", "k b"
        )
        pic.add(pic.enter(start + 0.3 + right * 0.1, score))
    low = y + 2 * (step + 5) + 4
    pic.add(pic.enter(test + 0.3, say(x, low, "rules followed, first run", "s d")))

    x, y, wide, _ = cards[3]
    bubble_w = 104 if phone else 116
    bubble: Box = (x + wide - pad - bubble_w, y + first - 16, bubble_w, 28)
    pic.add(
        pic.enter(
            yes - 0.4,
            pic.box(bubble, 12, "paper")
            + say(
                bubble[0] + bubble_w / 2,
                bubble[1] + 18.5,
                "yes, put it live",
                "k",
                "middle",
            ),
        )
    )
    low = y + first + 34
    pic.add(
        pic.enter(
            live + 0.3,
            pic.check(x + pad, low - 4) + say(x + pad + 18, low, "1 file live", "k b"),
        )
    )
    pic.write(
        "how-it-works",
        height,
        "Repaired on copies, live after your yes, undone with one command",
        f"Two places with a wall between them. Live is what Claude reads: a rule says {OLD} "
        f"It stays as it is until you say yes. {COPIED} files are copied to ~/.farrier/runs, the only "
        f"place the repair writes. 1. Repair: the copy now says {NEW} 2. Look for losses: a second "
        f"reader and a diff find a line that is gone: {LIMIT} It is put back. 3. Test old and new with "
        f"the same prompts, here on the messy example: rules followed {WON} of {CASES} before, {BETTER} of {CASES} after. 4. Your "
        "yes opens the gate, and one file goes live. /farrier:fix undo leads back to the old files, "
        "byte for byte.",
        sizes,
    )


def install_once(theme: str, phone: bool) -> None:
    install(INSTALL, theme, phone)


draw(install_once, how_it_works)
