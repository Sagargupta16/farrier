# CLAUDE.md

> Stacks on the workspace root `CLAUDE.md`, which loads by itself. Only what the code does not show.

farrier is a Claude Code plugin that repairs a Claude Code setup on working copies, tests old against new and can undo. Strangers run it on their own files, so losing or changing one unasked is the worst thing it can do.

## Run and check

```
python scripts/demo.py                                   # scan the messy example, exit code 1 is right
python scripts/check_sources.py                          # 10 pages, needs the network
claude plugin validate .
npx -y @sagargupta1610/skillcheck@0.2.10 lint skills
```

`farrier.py prove --live` starts real sessions and costs money (about 3 US cents each on Opus). `prove --check` starts one and shows whether isolated sessions work on this computer. From an agent's shell `claude -p` may have no login: run both in a signed-in terminal.

## Not visible in the code

- A test session sees only the copies because of four things together: `--setting-sources project`, `claudeMdExcludes` for every folder above the sandbox (on Windows the temporary folder lies under the home folder, so `~/.claude/CLAUDE.md` would load as a parent's), a `git init` that stops the search for skills, and `autoMemoryDirectory`. `isolation()` checks the result each time, since a new Claude Code version can change any of them.
- Copies are kept in `~/.farrier`, not in the plugin's data folder: Claude Code deletes that one on uninstall, and undo would go with it. `.claude` is called `claude~dir` there, because a folder named `.claude` is a protected path and every edit in it would ask.
- The numbers in `scan.py` (200 lines, 25KB, 1,536 characters) come from the docs pages in `sources.json`. When the weekly job reports one gone, change both.

## Rules here

- A change to the skill, the agent or a script gets a new version in `plugin.json` and a `CHANGELOG.md` entry. Claude Code updates an installed plugin only when the version changes. The marketplace entry has none, because the manifest would override it anyway.
- No real setup, prompt, path or name of a person's project goes into this repo, also not in an example or a test case.
- A new check has to be right on real setups before it goes in: run the scan on a few and read every line it prints. A false alarm costs more trust than a missed fault.
- `before/` in a run is never written after `start`. Undo depends on it.
- The pictures in `docs/readme/` are drawn by `python scripts/build_pictures.py`, which runs the messy example and stops when an answer changed. Never edit an SVG by hand.
- A rule in the checklist needs a source in `sources.json` whose `expect` phrase is on the live page.
