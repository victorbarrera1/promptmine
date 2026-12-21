# promptmine

**You have typed "translate this to English and keep the tone" 36 times. promptmine finds those prompts in your chat history and turns them into templates.**

![promptmine reads six months of ChatGPT, Claude, Gemini, Claude Code and Codex history, lists the prompts that repeat and prints the style corrections to move into custom instructions](docs/demo.gif)

[![ci](https://github.com/victorbarrera1/promptmine/actions/workflows/ci.yml/badge.svg)](https://github.com/victorbarrera1/promptmine/actions/workflows/ci.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
![offline](https://img.shields.io/badge/runs-offline-brightgreen)

Most people who use AI every day retype the same dozen prompts, and correct the answers the same way
after almost every reply ("make it shorter", "answer in Spanish", "no bullet points"). promptmine reads
the export files ChatGPT, Claude and Gemini give you, plus the local logs of Claude Code and Codex, and tells you:

- **which prompts you keep retyping**, grouped even when you worded them a little differently, with
  the parts that change turned into `{{variables}}`;
- **which corrections you keep making**, as a block you paste once into your custom instructions;
- how much typing that would save.

Then it writes the templates as files you can use right away: Markdown, an
[espanso](https://espanso.org) match file, a [Raycast](https://www.raycast.com) snippet import, or JSON.

Everything runs on your machine. promptmine has no dependencies and never opens a network connection.

## Install

```bash
pipx install git+https://github.com/victorbarrera1/promptmine
```

`uv tool install git+https://github.com/victorbarrera1/promptmine` works too. Python 3.10 or newer.

## Use it

1. Export your history (you get an email with a download link for the first two):
   - **ChatGPT**: Settings → Data controls → Export data. Keep the `.zip`.
   - **Claude**: Settings → Privacy → Export data. Keep the `.zip`, or the `conversations.json` inside.
   - **Gemini**: [Google Takeout](https://takeout.google.com) → My Activity → Gemini Apps (JSON or HTML).
   - **Claude Code and Codex**: nothing to export. Add `--local` and promptmine reads
     `~/.claude/projects` and `~/.codex/sessions`.
2. Point promptmine at the files or folders, as many as you like:

```bash
promptmine ~/Downloads/chatgpt-export.zip ~/Downloads/claude-export.zip --local
```

```text
You keep retyping 13 prompts (157 times). As templates they would save about 46 min of typing.
   #  uses  chats  last used   template
   1    36     36  2026-12-18  Translate this to English and keep the tone: {{text}}
   2    24     24  2026-12-19  Summarize this in 5 bullet points: {{text}}
   7    11     11  2026-12-17  Write a LinkedIn post about {{topic}}. Keep it under 150 words.

You correct the answers the same way again and again:
   19×  make it shorter
    9×  answer in Spanish
    7×  don't use em dashes
```

3. Get the corrections as custom instructions, ready to paste into ChatGPT, Claude or Gemini:

```bash
promptmine instructions ~/Downloads/*.zip
```

```text
- Make it shorter.
- Answer in Spanish.
- Don't use em dashes.
- No bullet points, just prose.
```

4. Write the templates as files:

```bash
promptmine export ~/Downloads/*.zip --local --out prompts/
```

| File | What it is |
| --- | --- |
| `prompts/<name>.md` | One Markdown file per template, with how often and where you used it in the front matter. |
| `prompts/README.md` | An index of your prompts and your custom instructions block. |
| `prompts/promptmine.yml` | An espanso match file. Type `:translate-english-keep` anywhere and a form asks for the text. |
| `prompts/raycast-snippets.json` | Import with Raycast's **Import Snippets** command. Pasted text comes from `{clipboard}`, other variables become `{argument}` fields. |
| `prompts/promptmine.json` | Everything above as data, for your own tools. |

## Options

```text
promptmine [scan] PATH... [--local] [--min-uses N] [--since YYYY-MM-DD] [--source APP] [--top N] [--examples] [--json]
promptmine export PATH... [--out DIR] [--format md,espanso,raycast,json]
promptmine instructions PATH...
```

- `--min-uses N`: how many times a prompt must appear, in at least two chats (default 3).
- `--since`: only look at recent habits.
- `--source chatgpt|claude|gemini|claude-code|codex`: one app at a time (repeatable).
- `--examples`: show the different ways you phrased each prompt.

## How it works

1. **What you typed, not what you pasted.** Each message is split into the instruction you wrote and the
   material you pasted after it (an email, a stack trace, a paragraph to translate). Only the instruction is
   compared; the pasted part becomes `{{text}}` or `{{code}}` in the template.
2. **Same request, different words.** Instructions are compared word by word, ignoring filler words. MinHash
   buckets find candidates quickly (30,000 prompts take a few seconds), and each group is rebuilt around its
   centre so that "A looks like B, B looks like C" does not chain unrelated prompts together.
3. **Variables from your own words.** The words most versions share stay; the words that change become
   slots, named `{{language}}`, `{{number}}`, `{{topic}}` or `{{input}}` from what they contain.
4. **Habits, not retries.** A prompt only counts if it shows up in at least two different chats.
   Short follow-ups after an answer are kept apart: style corrections go to your custom instructions,
   questions you often ask afterwards are listed separately.

Supported formats: ChatGPT `conversations.json` and the sharded `conversations-000.json` files (also inside the
dated folder of the `.zip`), Claude `conversations.json` including edited branches, Gemini Takeout
`MyActivity.json` and `MyActivity.html`, Claude Code session `.jsonl` files and Codex rollout `.jsonl` files.

## Limits

- Gemini Takeout only marks prompts in English exports ("Prompted …"). Activity from other languages is
  skipped and counted, not misread.
- Grouping works on words, so "translate" and "traducir" are different prompts.
- The apps change their export formats without notice. If an export is read wrong, please open an issue
  with the JSON keys of one conversation (with the text replaced by `"x"`).

## Similar tools

| | promptmine | Prompt managers (Raycast, espanso, prompt libraries) | claude-code-prompt-plunderer |
| --- | --- | --- | --- |
| Finds your repeated prompts for you | yes | no, you write them | lists prompts, no grouping |
| ChatGPT, Claude, Gemini exports | yes | no | no |
| Claude Code and Codex logs | yes | no | Claude Code only |
| Variables from your own wording | yes | manual | no |
| Writes espanso and Raycast files | yes | n/a | no |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). `python scripts/demo_exports.py ./demo-exports` builds the synthetic
history used in the demo and the tests.

## License

[MIT](LICENSE)
