# Contributing to farrier

farrier is small on purpose: one skill, one agent, one script. Most welcome are false alarms you can show, setups that break it, and sources that say a rule better.

## Try a change

```bash
git clone https://github.com/Sagargupta16/farrier
cd farrier
python scripts/demo.py --walk
```

`--walk` goes the whole way on a made-up setup: scan, a bad repair that has to be blocked, a good one, undo, and every case that once broke. It needs Python 3.9 or later, no packages and no Claude login. CI runs it on Ubuntu, Windows and macOS.

To run the plugin from your checkout: `claude --plugin-dir .`, then `/farrier:fix scan`.

## What a change needs

- **A fix for lost or damaged files, or for something that slipped through**: a step in `scripts/demo.py` that fails without it.
- **A new check in the scan**: run it on a few real setups first and read every line it prints. A false alarm costs more trust than a fault it misses.
- **A new rule in the checklist**: a source in `skills/fix/references/sources.json` with a short phrase that is on the page. `python scripts/check_sources.py` looks for it.
- **A change to the skill, the agent or the script**: a new version in `.claude-plugin/plugin.json` and a line in `CHANGELOG.md`.

Never put a real setup, prompt or path into an issue, an example or a test. Rebuild the case with made-up names.
