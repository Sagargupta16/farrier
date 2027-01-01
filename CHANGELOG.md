# Changelog

## [0.1.2] - 2027-01-01

### Fixed

- Scan, copy and test: tighter checks on the programs, paths and links that a project folder brings with it. Update before you run farrier on a project you got from someone else.
- Scan: git starts no program that the project's own git config names (a file watcher, hooks, the ssh or upload command of a fetch), and that config can no longer point farrier at another folder.
- Scan, copy, apply and undo: a file or folder of a project that is a link to a place outside it is left out and named, and nothing is written through one. Links in your own `~/.claude` work as before.
- Scan: a missing hook script is reported also when the project or your home folder is on a network share.
- Scan and diff: a line they quote has its keys blanked out, also in the message about broken frontmatter.
- Undo: a second `undo --force` keeps the copy that the first one made.

## [0.1.1] - 2026-12-29

A second review of the first version. Update before you repair anything with 0.1.0.

### Fixed

- Undo: stops when an original in `before/` was edited, says so when the record of a run cannot be read, goes on past a file it cannot write and names it, and brings a removed file back with its rights.
- Apply: a removed file that another file still links to blocks the repair. A link to a web page no longer crashes the comparison on Windows with Python 3.9. An existing folder given as `FARRIER_HOME` keeps its rights.
- Test: a case counts only when both sides gave an answer, unusable cases are refused, a reply with an unusual line break is read whole, a settings file among the copies does not reach a test session, and no command in a skill can run there.
- Skill: no tool is started inside the project during a repair. Some write files as soon as they start.

## [0.1.0] - 2026-12-29

First version.

- `/farrier:fix`: look, copy, repair, second reader, compare, test, ask, close.
- `farrier.py scan`: 22 checks a program can do on its own (dead links, imports and paths, contradictions between files and with the project, rules that never load, skills without or with a cut description, repeated lines, an index that is too long, hook scripts that are gone, secrets in text).
- `farrier.py start`, `diff`, `apply`, `undo`: work on copies, changes that block a repair (a live file edited meanwhile, a field that decides what a skill may do, broken frontmatter, dead links, a removed file that another one still names, other line endings), a list of limits that went away, live only with `--yes`, byte-for-byte undo.
- `farrier.py cases`, `prove`: the same prompts against the old and the new setup in isolated sessions, with a sign test for luck.
- A checklist with 10 sources, and a weekly job that looks whether the pages still say what is cited.
