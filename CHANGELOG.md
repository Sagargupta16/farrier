# Changelog

## [0.1.0] - 2026-12-29

First version.

- `/farrier:fix`: look, copy, repair, second reader, compare, test, ask, close.
- `farrier.py scan`: 22 checks a program can do on its own (dead links, imports and paths, contradictions between files and with the project, rules that never load, skills without or with a cut description, repeated lines, an index that is too long, hook scripts that are gone, secrets in text).
- `farrier.py start`, `diff`, `apply`, `undo`: work on copies, changes that block a repair (a live file edited meanwhile, a field that decides what a skill may do, broken frontmatter, dead links, a removed file that another one still names, other line endings), a list of limits that went away, live only with `--yes`, byte-for-byte undo.
- `farrier.py cases`, `prove`: the same prompts against the old and the new setup in isolated sessions, with a sign test for luck.
- A checklist with 10 sources, and a weekly job that looks whether the pages still say what is cited.
