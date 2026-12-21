from datetime import datetime, timedelta, timezone

import pytest

from promptmine.exports import Conversation, Message
from promptmine.mine import (
    as_instruction,
    build_template,
    collect,
    group,
    is_style_rule,
    is_trivial,
    mine,
    normalise,
    similar,
    split_message,
)

T0 = datetime(2026, 9, 1, tzinfo=timezone.utc)


def chat(*user_texts, source="chatgpt", cid=None, day=0):
    messages = []
    for i, text in enumerate(user_texts):
        messages.append(Message("user", text, T0 + timedelta(days=day, minutes=i)))
        messages.append(Message("assistant", "ok here you go", T0 + timedelta(days=day, minutes=i)))
    return Conversation(source=source, id=cid or f"{source}-{day}-{user_texts[0][:10]}", title="t", messages=messages)


@pytest.mark.parametrize(
    ("text", "instruction", "payload"),
    [
        ("Translate this to English:\n\nHola, ¿cómo estás?", "Translate this to English:", "Hola, ¿cómo estás?"),
        ("Explain this error\n```\nTypeError: x is undefined\n```", "Explain this error", "```\nTypeError: x is undefined\n```"),
        ("Summarize: " + "word " * 30, "Summarize:", ("word " * 30).strip()),
        ("What is a good name for a bakery?", "What is a good name for a bakery?", ""),
        ("Fix this:\nline one\nline two", "Fix this:", "line one\nline two"),
    ],
)
def test_split_message(text, instruction, payload):
    assert split_message(text) == (instruction, payload)


def test_long_single_paragraph_is_not_split():
    text = "I need help planning " + "a long trip " * 40
    assert split_message(text) == (text.strip(), "")


def test_normalise_replaces_numbers_and_urls():
    assert normalise("Summarize https://x.com/a in 5 bullets, or three!") == ["summarize", "<url>", "in", "<num>", "bullets", "or", "<num>"]


def test_trivial_messages():
    assert is_trivial("thanks!")
    assert is_trivial("ok")
    assert not is_trivial("make it shorter")


def test_similar_paraphrases_and_unrelated():
    a = normalise("Translate this to English and keep the tone:")
    b = normalise("Translate this into English, keep the same tone:")
    c = normalise("Give me 10 name ideas for a bakery")
    assert similar(a, b) >= 0.6
    assert similar(a, c) < 0.3


def test_group_merges_paraphrases_only():
    items = [
        normalise(t)
        for t in [
            "Translate this to English and keep the tone:",
            "Translate this into English, keep the same tone:",
            "translate this to english and keep the tone:",
            "Give me 10 name ideas for a bakery",
            "Give me 10 name ideas for a podcast",
            "What is the capital of Peru?",
        ]
    ]
    groups = sorted(sorted(g) for g in group(items))
    assert [0, 1, 2] in groups
    assert [3, 4] in groups
    assert [5] in groups


def test_group_does_not_chain_unrelated_prompts():
    # a~b and b~c, but a and c share almost nothing: they must not end up together.
    items = [
        normalise(t)
        for t in [
            "write a short poem about the sea",
            "write a short poem about the sea and the mountains at night",
            "the sea and the mountains at night in winter photos",
        ]
    ]
    assert all(not ({0, 2} <= set(g)) for g in group(items, threshold=0.45))


def test_build_template_finds_variables():
    text, variables = build_template(
        [
            "Write a LinkedIn post about remote work. Keep it under 150 words.",
            "Write a LinkedIn post about burnout. Keep it under 150 words.",
            "Write a LinkedIn post about pricing. Keep it under 150 words.",
        ]
    )
    assert text == "Write a LinkedIn post about {{topic}}. Keep it under 150 words."
    assert variables == ["topic"]


def test_build_template_names_languages_and_numbers():
    text, variables = build_template(
        [
            "Summarize this in 3 bullet points and translate it to Spanish",
            "Summarize this in 5 bullet points and translate it to French",
            "Summarize this in 4 bullet points and translate it to German",
        ]
    )
    assert text == "Summarize this in {{number}} bullet points and translate it to {{language}}"
    assert variables == ["number", "language"]


def test_build_template_keeps_identical_prompt():
    assert build_template(["run the tests"] * 4) == ("run the tests", [])


def test_mine_end_to_end_with_payload_and_follow_ups():
    convs = []
    for day in range(6):
        convs.append(chat("Translate this to English:\n\nHola equipo " * 3 + str(day), "make it shorter", day=day))
    convs.append(chat("Translate this to English:\n\nhola", "make it shorter", day=7, source="claude"))
    convs.append(chat("What is the capital of Peru?", day=8))
    result = mine(convs)
    [template] = result.templates
    assert template.text == "Translate this to English:\n\n{{text}}"
    assert template.count == 7
    assert template.sources == ["chatgpt", "claude"]
    assert [r.text for r in result.rules] == ["make it shorter"]
    assert result.custom_instructions() == "- Make it shorter."
    assert result.minutes_saved > 0


def test_retries_inside_one_chat_are_not_a_habit():
    conv = chat("Translate this to English: hola", day=0)
    conv.messages += [Message("user", "Translate this to English: hola", T0)] * 4
    assert mine([conv]).templates == []


def test_since_and_min_uses():
    convs = [chat("Give me 10 name ideas for a shop", day=d) for d in range(4)]
    assert mine(convs, min_uses=5).templates == []
    assert mine(convs, since=T0 + timedelta(days=2)).templates == []
    assert mine(convs).templates[0].count == 4


def test_agent_prompts_are_never_follow_ups():
    conv = chat("start the dev server", "run the tests and fix whatever fails", source="claude-code")
    uses = collect([conv])
    assert all(not u.follow_up for u in uses)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("make it shorter", True),
        ("answer in Spanish", True),
        ("Can you put that in a table?", True),
        ("How long would that take?", False),
        ("What are the risks?", False),
        ("And for a client in Peru?", False),
    ],
)
def test_style_rules(text, expected):
    assert is_style_rule(text) is expected


def test_as_instruction():
    assert as_instruction("can you make it shorter please?") == "Make it shorter."
    assert as_instruction("respond in Spanish please") == "Respond in Spanish."
