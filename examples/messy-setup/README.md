# A setup with planted faults

A tiny project (`project/`) and a personal Claude folder (`home/`) to try farrier on. Nothing here is real.

| Where | What is wrong |
| --- | --- |
| `project/CLAUDE.md` | names a file that is gone, repeats itself, shouts, tells old stories, says npm |
| `project/.claude/rules/testing.md` | says jest while the project runs vitest |
| `project/.claude/rules/web.md` | loads only for a folder that does not exist |
| `project/.claude/skills/deploy` | points to a reference file that was never written |
| `project/.claude/skills/db-migrate` | has no description, so it never loads |
| `project/.claude/skills/changelog`, `release-notes` | describe the same job |
| `home/CLAUDE.md` | says pnpm, against the project's npm |
| `home/memory` | a note the index does not name, an index line to a note that is gone |

`python scripts/demo.py` copies both folders to a temporary place and scans them there.
