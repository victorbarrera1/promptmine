# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-21

### Added

- Readers for ChatGPT, Claude and Gemini exports, and for Claude Code and Codex session logs, from
  files, folders or `.zip` archives.
- Grouping of prompts that say the same thing in different words, with the changing words turned
  into `{{variables}}` and pasted material into `{{text}}` or `{{code}}`.
- Separate lists of style corrections you keep sending and follow-up questions you keep asking,
  and `promptmine instructions` to print the corrections as custom instructions.
- `promptmine export` to Markdown, espanso, Raycast snippets and JSON.
- Filters: `--min-uses`, `--since`, `--source`, `--local`.
