# farrier

A farrier trims what has overgrown, mends what is worn and watches the horse walk before and after. This Claude Code plugin does that for your setup: `CLAUDE.md`, `AGENTS.md`, rules, skills, agents and memory notes.

<p>
<picture>
  <source media="(max-width: 1011px) and (prefers-color-scheme: dark)" srcset="docs/readme/install-dark-phone.svg">
  <source media="(max-width: 1011px)" srcset="docs/readme/install-light-phone.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/install-dark.svg">
  <img src="docs/readme/install-light.svg" width="880" alt="In a terminal, claude plugin install farrier --marketplace Sagargupta16/farrier adds the marketplace and installs the plugin. Claude Code then has three commands: /farrier:fix scan only looks, /farrier:fix repairs, tests and asks you, /farrier:fix undo brings the old files back. Someone asks: audit my Claude setup, change nothing. The answer for the messy example: 13 findings in 12 files, nothing changed. 3 broken, such as db-migrate has no description. 3 conflict, such as a rule says jest and the project uses vitest. 2 stale, 1 heavy, 4 to look at. Every session starts with about 583 tokens of setup.">
</picture>
</p>

```bash
claude plugin install farrier --marketplace Sagargupta16/farrier
```

Then start `claude` in a project folder and type `/farrier:fix scan`. That only looks. `/farrier:fix` repairs, and nothing goes live before your yes.

**[How it works](#how-it-works) | [What it checks](#what-it-checks) | [Try it on an example](#try-it-on-a-messy-example) | [Install, update, remove](#install) | [Use it](#use-it-on-your-setup) | [Undo](#undo) | [What it will not do](#what-it-will-not-do)**

## How it works

Setups age. Paths move, two files start to disagree, old incidents pile up, and Claude picks one of two rules by chance. farrier finds that, repairs copies of your files, **tests old against new to show whether the repair helped**, and can take it all back.

<p>
<picture>
  <source media="(max-width: 1011px) and (prefers-color-scheme: dark)" srcset="docs/readme/how-it-works-dark-phone.svg">
  <source media="(max-width: 1011px)" srcset="docs/readme/how-it-works-light-phone.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/how-it-works-dark.svg">
  <img src="docs/readme/how-it-works-light.svg" width="880" alt="Two places with a wall between them. Above is live, what Claude reads: testing.md says use jest for all tests, and it stays as it is until you say yes. Below are the copies in ~/.farrier/runs, the only place the repair writes. 1, repair: the copy now says tests run with vitest, as in package.json. 2, look for losses: a second reader and a diff find a line that is gone, ask before you publish, delete or pay for anything, and it is put back. 3, test old and new: on the messy example, rules followed, 2 of 6 with the old setup and 5 of 6 with the new one. 4, your yes: only now the gate in the wall opens and the file goes live. An arrow, /farrier:fix undo, leads back to the old file, byte for byte.">
</picture>
</p>

1. **It looks**, without changing anything, and copies the files.
2. **It repairs the copies** against a [checklist](skills/fix/references/checklist.md). Your live files are not touched.
3. **A second reader** that did not write the repair compares old and new, and `farrier.py diff` lists each "never" or "ask first" that has no counterpart any more.
4. **Old against new**: prompts from your own history and a few that check your rules, in fresh sessions that see only one side. You get the numbers, also when they did not get better.
5. **It goes live after your yes.** `/farrier:fix undo` puts every file back, byte for byte.

## What it checks

The scan prints one line for each finding, worst first, with the file and the line (40 of them, `--all` for the rest):

| Kind | What it means | For example |
| --- | --- | --- |
| `risk` | A secret in a text file | An API key, a token, a private key. It names the place, never the secret |
| `broken` | Does not work or never loads | A link, an `@import` or a hook script that is gone. A skill without a description, or with one that gets cut |
| `conflict` | Two answers to one question | npm in one file, pnpm in the other. A rule says jest, `package.json` says vitest |
| `stale` | Was true once | A path that is gone. A rule for files that do not exist, so it never loads |
| `heavy` | Every session pays for it | A `CLAUDE.md` over 200 lines, the same line twice |
| `look` | You decide | Two skills for one job, a note the index does not name, a file full of capitals or old dates |

For a repair, Claude then reads every line against the [checklist](skills/fix/references/checklist.md): is it true today, does another file say something else, would Claude do worse without it.

## Try it on a messy example

```bash
git clone https://github.com/Sagargupta16/farrier
python farrier/scripts/demo.py
```

It copies a small [made-up setup](examples/messy-setup) to a temporary folder and scans it there. Your own files are not read. Python 3.9 or later, nothing to install. Four of the 13 lines it prints, the long one shortened:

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

<details>
<summary><b>And once on a copy of a real, grown setup</b></summary>

A `CLAUDE.md` of 273 lines, 12 rules, 2 skills and an agent. 14 corrections, each checked against the project's code, among them an audit level that was not the one CI uses, and rules that contradicted each other. Every session starts with about 5,350 instead of 7,700 tokens of it. The rules were followed in 11 of 11 cases instead of 10, which farrier itself calls no proof that the new setup is better. Undo restored all 16 files.

</details>

**What a run costs:** it is a long session with a second reader and the test sessions. At list price that was a little over USD 1 on the example and about USD 5 on the real setup. Looking and undo start no test sessions.

## Install

<details open>
<summary><b>In your terminal</b></summary>

```bash
claude plugin install farrier --marketplace Sagargupta16/farrier
```

One line since Claude Code 2.1.292. It is then there in every project; a session that is already open needs `/reload-plugins`. The script behind it needs Python 3.9 or later and no packages.

</details>

<details>
<summary><b>Inside Claude Code</b></summary>

```
/plugin marketplace add Sagargupta16/farrier
/plugin install farrier@farrier
```

</details>

<details>
<summary><b>Update</b></summary>

```bash
claude plugin update farrier@farrier
```

Claude Code [does not update it by itself](https://code.claude.com/docs/en/plugins/install#keep-plugins-updated) unless you turn that on for the marketplace, in `/plugin` under Marketplaces.

</details>

<details>
<summary><b>Remove</b></summary>

```bash
claude plugin uninstall farrier@farrier
claude plugin marketplace remove farrier
```

The originals of every run stay in `~/.farrier/runs/`, so you can still [undo](#undo) with the script. Delete that folder when you do not need them any more.

</details>

<details>
<summary><b>Only the script, without the plugin</b></summary>

```bash
git clone https://github.com/Sagargupta16/farrier
python farrier/skills/fix/scripts/farrier.py --help
```

It scans, copies, compares, tests, puts live and takes back. The repair itself is the work of Claude and the skill.

</details>

## Use it on your setup

| Type this in a project folder | What happens |
| --- | --- |
| `/farrier:fix scan` | It looks and reports. Nothing changes |
| `/farrier:fix` | All steps, with a question before the test sessions and before it goes live |
| `/farrier:fix my memory notes` | The same, for the part you name |
| `/farrier:fix undo` | The old files are back |

Or say it in your own words: "clean up my CLAUDE.md", "Claude ignores my rules".

## Undo

`/farrier:fix undo` puts back every file the last repair changed, brings back the ones it took out and takes away the ones it added. Without the plugin, from a clone of this repo: `python farrier/skills/fix/scripts/farrier.py undo`.

A file you edited since the repair is left alone, and farrier says which one. With `--force` the script puts that one back too and keeps your edited version in the run folder.

## What it will not do

- Put anything live without your yes, or delete a file. What it takes out is kept in the run folder, `~/.farrier/runs/`.
- Change what a skill or agent may do, your settings or your hooks. It reports what looks wrong there.
- Drop a "never" or an "ask first" quietly. Each one that has no counterpart after the repair is listed.
- Send your files or prompts anywhere besides the Claude sessions you already use. The test sessions run on your own login and count as normal usage; farrier says how many before it starts them.

## Good to know

- farrier is new. Commit your setup or keep a copy of your own before the first repair, as you would with any new tool that writes to your files.
- `/doctor` and `/skill-doctor` are built into Claude Code. [`/doctor`](https://code.claude.com/docs/en/skills#check-your-setup-with-/doctor) checks the installation and settings and offers fixes, `/doctor prompt-audit` looks for outdated or conflicting instructions, and `/skill-doctor` shows what each skill costs and how often you use it. farrier adds the copies, the test of old against new and the undo.
- The test sessions leave out plugins, MCP servers and hooks on both sides, so they compare your text and nothing else.
- `farrier.py prove --check` starts one session and says whether isolated test sessions work with your login. So far they are tried with Claude on Amazon Bedrock only; a claude.ai or API login should do as well, and the check tells you before anything is measured.
- A handful of test cases shows only big differences. farrier prints how likely luck is; use `--runs 3` when it matters.
- It is an independent project, not made or endorsed by Anthropic.

## Where the rules come from

Ten sources: the Claude Code docs, Anthropic's prompt audit guide, and articles by Lydia Hallie, Lance Martin, Addy Osmani, Morgan Westlee Lunt, Qing Wang, Philipp Schmid and Ryan Lopopolo. The [checklist](skills/fix/references/checklist.md) names the source at each rule, [sources.json](skills/fix/references/sources.json) has the links and dates. Once a week a job looks whether those pages still say what is cited, and opens a pull request when one changed. The authors are cited; they did not review or endorse this plugin.

Found something? [CONTRIBUTING.md](CONTRIBUTING.md) says what helps, [SECURITY.md](SECURITY.md) how to report a hole in private.

## License

[MIT](LICENSE)
