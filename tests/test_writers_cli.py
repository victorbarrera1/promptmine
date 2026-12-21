import importlib.util
import json
from pathlib import Path

import pytest

from promptmine.cli import main
from promptmine.exports import load
from promptmine.mine import mine
from promptmine.writers import to_espanso, to_markdown, to_raycast

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    spec = importlib.util.spec_from_file_location("demo_exports", ROOT / "scripts" / "demo_exports.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    dest = tmp_path_factory.mktemp("exports")
    module.build(dest)
    return dest


@pytest.fixture(scope="module")
def result(demo):
    return mine(load([demo]).conversations)


def test_demo_finds_the_planted_habits(result):
    texts = [t.text for t in result.templates]
    assert "Translate this to English and keep the tone:\n\n{{text}}" in texts
    assert "Write a LinkedIn post about {{topic}}. Keep it under 150 words." in texts
    assert any(t.text == "run the tests and fix whatever fails" and t.sources == ["claude-code"] for t in result.templates)
    rules = [r.text for r in result.rules]
    assert "make it shorter" in rules and "don't use em dashes" in rules


def test_markdown_front_matter(result):
    text = to_markdown(result.templates[0])
    assert text.startswith("---\nname: translate-english-keep\nuses: ")
    assert "{{text}}" in text


def test_espanso_uses_forms_for_variables(result):
    yml = to_espanso(result.templates)
    assert 'trigger: ":translate-english-keep"' in yml
    assert "[[text]]" in yml and "multiline: true" in yml
    assert "replace: |" in yml  # prompts without variables expand directly


def test_raycast_snippets(result):
    snippets = json.loads(to_raycast(result.templates))
    by_key = {s["keyword"]: s for s in snippets}
    assert by_key["!translate-english-keep"]["text"].endswith("{clipboard}")
    assert '{argument name="topic"}' in by_key["!write-linkedin-post"]["text"]


def test_cli_scan(demo, capsys):
    assert main([str(demo)]) == 0
    out = capsys.readouterr().out
    assert "You keep retyping" in out
    assert "make it shorter" in out


def test_cli_json(demo, capsys):
    assert main(["scan", str(demo), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["templates"][0]["name"] == "translate-english-keep"
    assert "- Make it shorter." in data["custom_instructions"]


def test_cli_export(demo, tmp_path, capsys):
    out = tmp_path / "prompts"
    assert main(["export", str(demo), "--out", str(out), "--format", "md,espanso"]) == 0
    assert (out / "README.md").exists() and (out / "promptmine.yml").exists()
    assert not (out / "raycast-snippets.json").exists()
    with pytest.raises(SystemExit):
        main(["export", str(demo), "--format", "docx"])


def test_cli_instructions(demo, capsys):
    assert main(["instructions", str(demo)]) == 0
    assert "- Make it shorter." in capsys.readouterr().out


def test_cli_source_filter_and_errors(demo, capsys):
    assert main([str(demo), "--source", "codex", "--min-uses", "2"]) == 0
    assert "codex 8" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["scan"])
