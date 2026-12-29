# Security policy

## What this project is

farrier is a Claude Code plugin: a skill, an agent and a Python script without dependencies. It reads the text files of your Claude Code setup, copies them to `~/.farrier`, lets Claude repair the copies, runs test sessions with your own Claude login and writes the repaired files back after your yes. It has no server and collects nothing.

Realistic concerns:

1. **Your files.** A repair or an undo that loses, damages or misplaces one, also through links, or through a crash halfway.
2. **More rights than before.** A repaired skill, command or agent that may do more than the original, a hook or a setting that slips in, without `farrier diff` saying so.
3. **Text that gives orders.** A file in a setup you got from someone else can hold instructions aimed at Claude while it repairs them, or a command that runs when a skill loads.
4. **What leaves your computer.** Test sessions send the copies and the test prompts to Claude, as your normal sessions do. Prompts from your history stay in the run folder otherwise. The run folder is readable for you alone.
5. **Supply chain.** The workflows pin every action to a commit; the script needs nothing but Python.

## Reporting a vulnerability

Do not open a public issue or pull request. Report it through GitHub private vulnerability reporting:

<https://github.com/Sagargupta16/farrier/security/advisories/new>

Say what you found, how to reproduce it (the example in `examples/messy-setup` is a good start), the impact and a fix if you have one. Do not attach your real setup, prompts or tokens. Expect a first response within 7 days, and please allow time for a fix before any public disclosure.

## In scope

- A file lost, damaged, or changed without a yes, or an undo that does not restore.
- A change of rights, a hook or a setting that reaches a live setup unreported.
- A command from a setup file that runs during a scan, a repair or a test session.
- A secret written, shown or sent where it was not before.
