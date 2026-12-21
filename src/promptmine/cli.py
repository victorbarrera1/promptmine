"""Command line: ``promptmine [scan|export|instructions] EXPORT...``."""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .exports import SOURCES, default_local_paths, load
from .mine import Result, Template, mine
from .writers import FORMATS, to_json, write

COMMANDS = ("scan", "export", "instructions")


class Style:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text

    def bold(self, text: str) -> str:
        return self._wrap("1", text)

    def dim(self, text: str) -> str:
        return self._wrap("2", text)

    def green(self, text: str) -> str:
        return self._wrap("32", text)

    def yellow(self, text: str) -> str:
        return self._wrap("33", text)

    def cyan(self, text: str) -> str:
        return self._wrap("36", text)


def _style(stream) -> Style:
    if os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return Style(False)
    return Style(bool(os.environ.get("FORCE_COLOR")) or (hasattr(stream, "isatty") and stream.isatty()))


def _date(value: str) -> datetime:
    try:
        return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"not a date (use YYYY-MM-DD): {value}") from exc


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="promptmine",
        description="Find the prompts you keep retyping in your ChatGPT, Claude, Gemini, Claude Code and Codex history, "
        "and turn them into reusable templates.",
    )
    parser.add_argument("--version", action="version", version=f"promptmine {__version__}")
    sub = parser.add_subparsers(dest="command")

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("paths", nargs="*", help="export files, folders or .zip archives")
        p.add_argument("--local", action="store_true", help="also read Claude Code and Codex logs on this machine")
        p.add_argument("--min-uses", type=int, default=3, metavar="N", help="how often a prompt must repeat (default 3)")
        p.add_argument("--since", type=_date, metavar="DATE", help="only prompts sent on or after this date")
        p.add_argument("--source", action="append", choices=SOURCES, help="only these apps (repeatable)")

    scan = sub.add_parser("scan", help="show your repeated prompts (default)")
    common(scan)
    scan.add_argument("--top", type=int, default=12, metavar="N", help="how many templates to list (default 12)")
    scan.add_argument("--examples", action="store_true", help="show how you phrased each prompt")
    scan.add_argument("--json", action="store_true", help="print JSON instead of a report")

    export = sub.add_parser("export", help="write templates as Markdown, espanso, Raycast or JSON files")
    common(export)
    export.add_argument("--out", type=Path, default=Path("prompts"), help="folder to write to (default ./prompts)")
    export.add_argument("--format", default="md,espanso,raycast,json", help=f"comma-separated: {', '.join(FORMATS)} (default: all)")

    instructions = sub.add_parser("instructions", help="print the style rules you keep repeating, ready to paste")
    common(instructions)
    return parser


def _load(args) -> tuple[Result, list[str], int]:
    paths = list(args.paths)
    if args.local:
        paths += [str(p) for p in default_local_paths()]
    if not paths:
        raise SystemExit("promptmine: give an export file or folder, or use --local. Try: promptmine --help")
    loaded = load(paths, sources=args.source)
    return mine(loaded.conversations, min_uses=args.min_uses, since=args.since), loaded.warnings, loaded.skipped


def _short(text: str, width: int) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= width else flat[: width - 1] + "…"


def _row(style: Style, i: int, t: Template, width: int) -> str:
    last = t.last_used.date().isoformat() if t.last_used else "—"
    return f"  {i:>2}  {t.count:>4}  {t.conversations:>5}  {last:<10}  {style.cyan(_short(t.text, width))}"


def report(result: Result, style: Style, top: int, examples: bool) -> str:
    out = []
    apps = ", ".join(f"{name} {count}" for name, count in result.sources.most_common())
    out.append(style.bold("promptmine") + style.dim(f" · {result.prompts_read} prompts in {result.conversations_read} chats ({apps})"))
    out.append("")
    if not result.templates and not result.preferences:
        out.append("No prompt repeats yet. Try --min-uses 2, or add more exports.")
        return "\n".join(out)
    if result.templates:
        minutes = round(result.minutes_saved)
        out.append(
            style.bold(f"You keep retyping {len(result.templates)} prompts")
            + f" ({result.repeated_uses} times). As templates they would save about {minutes} min of typing."
        )
        out.append(style.dim("   #  uses  chats  last used   template"))
        for i, template in enumerate(result.templates[:top], 1):
            out.append(_row(style, i, template, 78))
            if examples and len(template.examples) > 1:
                for example in template.examples:
                    out.append(style.dim(f"                               · {_short(example, 70)}"))
        if len(result.templates) > top:
            out.append(style.dim(f"  … and {len(result.templates) - top} more (--top {len(result.templates)})"))
        out.append("")
    if result.rules:
        out.append(style.bold("You correct the answers the same way again and again:"))
        for rule in result.rules[:8]:
            out.append(f"  {style.yellow(f'{rule.count:>3}×')}  {rule.text}")
        out.append(style.dim("  Put these in your custom instructions once: promptmine instructions <exports>"))
        out.append("")
    if result.questions:
        out.append(style.bold("Follow-up questions you ask often:"))
        for question in result.questions[:5]:
            out.append(f"  {question.count:>3}×  {question.text}")
        out.append("")
    out.append(style.green("Next: ") + "promptmine export <exports> --out prompts/   (Markdown, espanso, Raycast, JSON)")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] not in COMMANDS and argv[0] not in ("-h", "--help", "--version"):
        argv.insert(0, "scan")
    args = _parser().parse_args(argv)
    if args.command is None:
        _parser().print_help()
        return 0
    result, warnings, skipped = _load(args)
    for warning in warnings:
        print(f"promptmine: {warning}", file=sys.stderr)
    if args.command == "scan":
        if args.json:
            sys.stdout.write(to_json(result))
        else:
            print(report(result, _style(sys.stdout), args.top, args.examples))
            if skipped:
                print(_style(sys.stdout).dim(f"({skipped} Gemini activity records were not prompts and were skipped)"))
        return 0
    if args.command == "export":
        formats = [f.strip() for f in args.format.split(",") if f.strip()]
        unknown = [f for f in formats if f not in FORMATS]
        if unknown:
            raise SystemExit(f"promptmine: unknown format {', '.join(unknown)} (use {', '.join(FORMATS)})")
        written = write(result, args.out, formats)
        print(f"Wrote {len(written)} files to {args.out}/ for {len(result.templates)} templates.")
        for path in written[-4:]:
            print(f"  {path}")
        return 0
    block = result.custom_instructions()
    if not block:
        print("No style rule repeats often enough yet.", file=sys.stderr)
        return 1
    print(block)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
