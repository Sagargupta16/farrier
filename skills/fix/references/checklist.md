# Checklist: what to repair, what to leave

The aim is a setup that is true, agrees with itself and says only what helps. Shorter is what comes out of that, never the reason for a change. A file with nothing wrong stays exactly as it is.

The names in brackets are ids in [sources.json](sources.json).

## Ask these of every line, in this order

1. **Is it true today?** Look at the thing itself: the path, the command and its `--help`, `package.json`, the version. Wrong and needed: correct it. Wrong and not needed: remove it. Cannot be checked from here: leave it and list it as an open question. [lopopolo-harness, docs-memory]
2. **Does another file say something else?** Two instructions on one point, and the agent picks one by chance. Keep it in the file that owns the topic; the other one points there or says nothing. The project's own files win over prose about them. [docs-memory, schmid-context]
3. **Would Claude do worse without it?** Remove what it does anyway ("write clean code") and what it can read in the code (the stack, the folder list). [docs-best-practices, hallie-best-practices, osmani-audit]
4. **Is it a story?** Keep the rule and its reason in one sentence. The incident, its date, the pull request and the names belong in git or in an incident log. [anthropic-prompt-audit, hallie-best-practices]
5. **Does it push instead of explain?** Capitals, "always", "be thorough", "double-check": current models follow a plain sentence and over-apply a shouted one. Say when the rule applies and why. [docs-best-practices, hallie-best-practices]
6. **Is it the method where only the goal matters?** Say the goal, the limits and how to check the result. Keep exact steps where the order matters or a mistake cannot be undone: releases, deletes, migrations, money. [hallie-best-practices]
7. **Must it hold every single time?** Text is advice. A deny rule, a hook or CI enforces. List it in the report as "belongs in a hook" and do not build it. [hallie-best-practices, osmani-audit, docs-memory]
8. **Is it needed only sometimes?** Move it to a rule with `paths:`, a skill or a reference file, which load when they are needed. [docs-memory, schmid-context]

## What stays, even when it looks old

- What the user's words mean, how they like answers, their quality bar.
- Limits and approval steps: never, ask first, only when. Reword one only when the meaning stays the same.
- Whatever guards something that cannot be undone, is public, costs money or holds other people's data.
- A trap that would still bite today. If you cannot show that it is gone, keep it.
- The words a skill's description listens for, typos included.
- Fields that decide what a skill or agent may do (`allowed-tools`, `tools`, `model`, `name`, `hooks` ...). Report a problem there, do not change it.

[osmani-audit, schmid-context]

## By kind of file

- **CLAUDE.md, AGENTS.md**: under 200 lines. Commands that differ from the usual, limits, where things are that nobody would guess. [docs-memory]
- **Rules**: one topic per file. With `paths:` when it concerns part of the code. A pattern that matches no file means the rule never loads.
- **Skills**: the description says what it does and when to use it, the main use first, because the listing cuts it at 1,536 characters. Two skills for one job: merge them, or make each description say when it is the other one's turn. [docs-skills]
- **Agents**: what it is for, what it returns, which tools it needs. Nothing it already gets from CLAUDE.md.
- **Memory**: one fact per note, one line per note in `MEMORY.md`; only its first 200 lines or 25KB load. A note that turned out wrong is corrected or removed, since it will be read again as true. [docs-memory, osmani-audit]

## How to write

Plain sentences, the rule first and the reason after it. Keep the file's language, line endings and frontmatter keys. Write dates as `2026-12-29`, and a fact that can expire with the day you checked it. Never write a secret: name the variable.
