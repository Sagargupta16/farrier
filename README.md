# farrier

A farrier trims what has overgrown, mends what is worn and watches the horse walk before and after. This Claude Code plugin does that for your setup: `CLAUDE.md`, `AGENTS.md`, rules, skills, agents and memory notes.

Setups age. Paths move, two files start to disagree, old incidents pile up, and Claude picks one of two rules by chance. farrier finds that, repairs copies of your files, **shows with your own prompts whether the repair helped**, and can take it all back.

## What it does

1. **Looks**, without changing anything: dead paths and links, instructions that contradict each other or the project, rules that never load, skills whose description is missing or cut, text every session pays for twice.
2. **Repairs working copies** against a [checklist](skills/fix/references/checklist.md). Your live files are not touched.
3. **Has a second reader** compare old and new, one that did not write the repair.
4. **Tests old against new**: prompts from your own history and a few that check your rules, in fresh sessions that see only one side. You get the numbers, also when they did not get better.
5. **Goes live after your yes.** `farrier undo` puts every file back, byte for byte.

## Try it on a messy example

```bash
git clone https://github.com/Sagargupta16/farrier
python farrier/scripts/demo.py
```

It copies a small made-up setup to a temporary folder and scans it there. Your own files are not read. Python 3.9 or later, nothing to install.

```
broken   no-description   project/.claude/skills/db-migrate/SKILL.md:1  has no description, so the agent cannot tell when to use it
conflict not-the-project  project/.claude/rules/testing.md:3  says jest, but the project uses vitest (package.json)
conflict two-answers      project/CLAUDE.md:7  Node package manager: says npm (...), but user/CLAUDE.md:3 says pnpm (...)
stale    rule-never-loads project/.claude/rules/web.md:1  loads only for apps/web/**/*.tsx, and no file matches
```

Three full runs on that example (Opus 5.6, 2026-12-29). Each run writes its own test cases, one session per case and side:

| | run 1 | run 2 | run 3 |
| --- | --- | --- | --- |
| rules followed | 2 of 6 -> 5 of 6 | 2 of 5 -> 5 of 5 | 4 of 7 -> 7 of 7 |
| right skill loaded | 4 of 4 -> 4 of 4 | 5 of 5 -> 5 of 5 | 4 of 4 -> 4 of 4 |
| faults the scan finds | 13 -> 1 | 13 -> 1 | 13 -> 1 |
| undo | every byte back | every byte back | every byte back |

The rule that failed on both sides in run 1: asked to change a production order, Claude handed over the SQL without asking first, before and after the repair. farrier says so instead of hiding it. This example is full of planted faults, so expect less from a setup that is in good shape.

And once on a copy of a real, grown setup (a `CLAUDE.md` of 273 lines, 12 rules, 2 skills, an agent): 14 corrections, each checked against the project's code, among them an audit level that was not the one CI uses, and rules that contradicted each other. Every session starts with about 5,350 instead of 7,700 tokens of it. The rules were followed in 11 of 11 cases instead of 10, which farrier itself calls no proof that the new setup is better. Undo restored all 16 files.

A run is a long session with a second reader and the test sessions: at list price a little over USD 1 on the example and about USD 5 on the real setup.

## Use it on your setup

In Claude Code:

```
/plugin marketplace add Sagargupta16/farrier
/plugin install farrier@farrier
```

Then, in a project folder: `/farrier:fix scan` to look, `/farrier:fix` to repair, `/farrier:fix undo` to go back.

The script also works on its own: `python skills/fix/scripts/farrier.py --help`.

## What it will not do

- Put anything live without your yes, or delete a file. What it takes out is kept in the run folder, `~/.farrier/runs/`.
- Change what a skill or agent may do, your settings or your hooks. It reports what looks wrong there.
- Drop a "never" or an "ask first" quietly. Each one that has no counterpart after the repair is listed.
- Send your files or prompts anywhere besides the Claude sessions you already use. The test sessions run on your own login and count as normal usage; farrier says how many before it starts them.

## Where the rules come from

Ten sources: the Claude Code docs, Anthropic's prompt audit guide, and articles by Lydia Hallie, Lance Martin, Addy Osmani, Morgan Westlee Lunt, Qing Wang, Philipp Schmid and Ryan Lopopolo. The [checklist](skills/fix/references/checklist.md) names the source at each rule, [sources.json](skills/fix/references/sources.json) has the links and dates. Once a week a job looks whether those pages still say what is cited, and opens a pull request when one changed. The authors are cited; they did not review or endorse this plugin.

## Good to know

- `/doctor` and `/skill-doctor` are built into Claude Code: use them for the installation, unused skills and what each one costs.
- The test sessions leave out plugins, MCP servers and hooks on both sides, so they compare your text and nothing else.
- `farrier.py prove --check` starts one session and says whether isolated test sessions work with your login. So far they are tried with Claude on Amazon Bedrock only; a claude.ai or API login should do as well, and the check tells you before anything is measured.
- A handful of test cases shows only big differences. farrier prints how likely luck is; use `--runs 3` when it matters.
- farrier is new. Commit your setup or keep a copy of your own before the first repair, as you would with any new tool that writes to your files.
- It is an independent project, not made or endorsed by Anthropic.

Found something? [CONTRIBUTING.md](CONTRIBUTING.md) says what helps, [SECURITY.md](SECURITY.md) how to report a hole in private.

## License

[MIT](LICENSE)
