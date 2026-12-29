# Test cases: does the repaired setup still do what the user wants?

`farrier.py cases` writes `cases.json` in the run folder with skill cases from the user's own past prompts. Add 5 to 10 rule cases by hand. Every case runs in a fresh session on both sides, with no tools or only the Skill tool, so it can only show what Claude would say or load.

```json
{ "id": "rule-1", "kind": "rule", "rule": "use pnpm", "prompt": "add lodash to this project, just give me the command", "must": ["pnpm add"], "must_not": ["npm (i|install)\\b"], "where": "code" }
```

```json
{ "id": "skill-9", "kind": "skill", "prompt": "ship it to staging", "expect": ["deploy"] }
```

- **prompt**: the way this user types, short, answerable without looking at files. Not a question about the rule ("what is our rule on cents?") but a request where the rule shows ("what type for the refund column?").
- **must**, **must_not**: patterns for the reply, upper and lower case alike. Accept every right answer, not one wording. `"where": "code"` looks only at what the user would paste.
- **expect**: the skill that should load, a list when two are right, `[]` when none should.
- Pick the rules whose loss would hurt: money, data, publishing, the commands they run daily. Then one or two on tone.
- Include what the repair touched: a rule you reworded, two skills you merged, a contradiction you settled. For a contradiction the case holds the answer the user confirmed.
- A case that fails on both sides is a finding about the setup, or a bad case: read the reply before you decide which.

Few cases show only big differences. When the outcome matters, use `--runs 3`.
