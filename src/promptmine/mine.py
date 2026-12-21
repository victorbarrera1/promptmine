"""Find the prompts you type again and again, and turn each group into a template.

The pipeline:

1. collect what you typed (user messages only) from every conversation;
2. split each message into the *instruction* you wrote and the *payload* you pasted
   (an email, a log, a paragraph to translate);
3. group instructions that say the same thing in slightly different words, using
   MinHash over word shingles to find candidates and a word-level comparison to confirm;
4. for each group, keep the words every version shares and turn the words that change
   into ``{{variables}}``;
5. separately, find the short follow-ups you keep sending ("make it shorter", "answer
   in Spanish"): those belong in your custom instructions, not in a template.
"""

from __future__ import annotations

import re
import zlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from difflib import SequenceMatcher

from .exports import Conversation

TRIVIAL = {
    "ok",
    "okay",
    "thanks",
    "thank you",
    "thx",
    "yes",
    "no",
    "continue",
    "go on",
    "next",
    "more",
    "great",
    "perfect",
    "gracias",
    "si",
    "sí",
    "dale",
    "sigue",
    "listo",
    "obrigado",
    "sim",
    "cool",
    "nice",
    "y",
    "n",
    "retry",
    "again",
}
STOPWORDS = {
    "a",
    "an",
    "the",
    "this",
    "that",
    "to",
    "of",
    "and",
    "or",
    "in",
    "on",
    "for",
    "with",
    "me",
    "my",
    "it",
    "is",
    "be",
    "please",
    "can",
    "you",
    "could",
    "would",
    "i",
    "your",
    "el",
    "la",
    "los",
    "las",
    "de",
    "del",
    "y",
    "en",
    "un",
    "una",
    "por",
    "para",
    "con",
    "que",
    "mi",
    "este",
    "esta",
    "esto",
    "lo",
    "se",
    "al",
}
LANGUAGES = {
    "english",
    "spanish",
    "portuguese",
    "french",
    "german",
    "italian",
    "chinese",
    "japanese",
    "korean",
    "dutch",
    "inglés",
    "ingles",
    "español",
    "espanol",
    "portugués",
    "portugues",
    "francés",
    "frances",
    "alemán",
    "aleman",
}
NUM_WORDS = {
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "uno",
    "dos",
    "tres",
    "cuatro",
    "cinco",
    "seis",
    "siete",
    "ocho",
    "nueve",
    "diez",
}

_WORD = re.compile(r"\{\{\w+\}\}|[\w'’-]+|[^\w\s]", re.UNICODE)
_URL = re.compile(r"https?://\S+")
_FENCE = re.compile(r"```")

MAX_INSTRUCTION = 400  # characters; longer first paragraphs are treated as one-off content
FOLLOW_UP_MAX = 120


@dataclass
class Use:
    """One time you typed a prompt."""

    instruction: str
    payload: str
    source: str
    time: datetime | None
    conversation: str
    title: str
    url: str | None
    follow_up: bool


@dataclass
class Template:
    text: str
    uses: list[Use]
    variables: list[str]
    name: str = ""
    examples: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.uses)

    @property
    def conversations(self) -> int:
        return len({u.conversation for u in self.uses})

    @property
    def sources(self) -> list[str]:
        return [s for s, _ in Counter(u.source for u in self.uses).most_common()]

    @property
    def first_used(self) -> datetime | None:
        times = [u.time for u in self.uses if u.time]
        return min(times) if times else None

    @property
    def last_used(self) -> datetime | None:
        times = [u.time for u in self.uses if u.time]
        return max(times) if times else None

    @property
    def chars_typed(self) -> int:
        return sum(len(u.instruction) for u in self.uses)


STYLE_WORDS = re.compile(
    r"\b(short|shorter|long|longer|brief|concise|detail|detailed|simple|simpler|spanish|english|portuguese|french|"
    r"german|italian|language|bullet|bullets|table|tables|list|prose|format|markdown|tone|formal|casual|friendly|"
    r"emoji|emojis|dash|dashes|em|words|paragraph|paragraphs|español|inglés|corto|breve|tabla|viñetas|formal)\b",
    re.I,
)


QUESTION_START = re.compile(r"^\s*(how|what|which|why|when|where|who|is|are|does|do|qué|cómo|cuál|cuánto|por qué)\b", re.I)


def is_style_rule(text: str) -> bool:
    """A follow-up that changes how answers should look, rather than asking something new."""
    return bool(STYLE_WORDS.search(text)) and len(text) <= 80 and not QUESTION_START.match(text)


def as_instruction(text: str) -> str:
    """Turn "can you make it shorter please?" into "Make it shorter."."""
    clean = text.strip().rstrip("?.!¿¡ ")
    clean = re.sub(r"^(can|could|would) you\s+|^please\s+|^por favor\s+", "", clean, flags=re.I)
    clean = re.sub(r"[,\s]+(please|por favor)$", "", clean, flags=re.I)
    return clean[:1].upper() + clean[1:] + "." if clean else ""


@dataclass
class Result:
    templates: list[Template]
    preferences: list[Template]
    prompts_read: int
    conversations_read: int
    sources: Counter

    @property
    def rules(self) -> list[Template]:
        return [t for t in self.preferences if is_style_rule(t.text)]

    @property
    def questions(self) -> list[Template]:
        return [t for t in self.preferences if not is_style_rule(t.text)]

    def custom_instructions(self) -> str:
        """The style follow-ups as a block you can paste into ChatGPT, Claude or Gemini."""
        lines = list(dict.fromkeys(as_instruction(rule.text) for rule in self.rules))
        return "\n".join(f"- {line}" for line in lines if line)

    @property
    def repeated_uses(self) -> int:
        return sum(t.count for t in self.templates)

    @property
    def minutes_saved(self) -> float:
        """Typing time the templates would have saved, at 40 words (200 characters) a minute,
        counting every use after the first."""
        chars = sum(t.chars_typed - (t.chars_typed / t.count) for t in self.templates + self.preferences)
        return chars / 200


# ---------------------------------------------------------------------------
# splitting and normalising


def split_message(text: str) -> tuple[str, str]:
    """Return (instruction, payload). The instruction is what you wrote; the payload is
    the material you pasted after it."""
    text = text.strip().replace("\r\n", "\n")
    if not text:
        return "", ""
    fence = _FENCE.search(text)
    if fence and fence.start() > 0:
        head = text[: fence.start()].strip()
        if 0 < len(head) <= MAX_INSTRUCTION:
            return head, text[fence.start() :].strip()
    parts = re.split(r"\n\s*\n", text, maxsplit=1)
    if len(parts) == 2 and len(parts[0]) <= MAX_INSTRUCTION and (len(parts[1]) > 40 or parts[0].rstrip().endswith(":")):
        return parts[0].strip(), parts[1].strip()
    first_line, _, rest = text.partition("\n")
    if rest.strip() and first_line.rstrip().endswith(":") and len(first_line) <= MAX_INSTRUCTION:
        return first_line.strip(), rest.strip()
    head, colon, tail = text.partition(": ")
    if colon and head and len(head) <= 160 and len(tail) > 80 and "\n" not in head:
        return head.strip() + ":", tail.strip()
    return text, ""


def normalise(text: str) -> list[str]:
    text = _URL.sub(" zzurlzz ", text.lower())
    tokens = []
    for token in _WORD.findall(text):
        if token == "zzurlzz":
            tokens.append("<url>")
        elif token.isdigit() or token in NUM_WORDS:
            tokens.append("<num>")
        elif re.match(r"^[\w'’-]+$", token):
            tokens.append(token.strip("'’-"))
    return [t for t in tokens if t]


def _shingles(tokens: list[str]) -> set[str]:
    words = {t for t in tokens if t not in STOPWORDS}
    return words or set(tokens)


def is_trivial(text: str) -> bool:
    cleaned = re.sub(r"[^\w\s]", "", text.lower()).strip()
    return len(cleaned) < 6 or cleaned in TRIVIAL


# ---------------------------------------------------------------------------
# grouping


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, i: int) -> int:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def _minhash(shingles: set[str], seeds: range) -> list[int]:
    encoded = [s.encode("utf-8") for s in shingles] or [b""]
    return [min(zlib.crc32(e, seed * 2654435761 & 0xFFFFFFFF) for e in encoded) for seed in seeds]


def similar(a: list[str], b: list[str]) -> float:
    """Word-level similarity between two normalised prompts, ignoring filler words: the
    higher of word overlap (Jaccard) and word-order similarity."""
    ca = [t for t in a if t not in STOPWORDS] or a
    cb = [t for t in b if t not in STOPWORDS] or b
    sa, sb = set(ca), set(cb)
    union = len(sa | sb)
    jaccard = len(sa & sb) / union if union else 0.0
    if jaccard >= 0.6 or jaccard < 0.35:
        return jaccard  # word order only matters for the borderline cases
    return max(jaccard, SequenceMatcher(None, ca, cb, autojunk=False).ratio())


def _cohesive(members: list[int], items: list[list[str]], threshold: float) -> list[list[int]]:
    """Union-find chains A~B~C even when A and C have nothing in common. Rebuild each
    group around its centre, adding a member only if it is close to the group on average."""
    if len(members) <= 2:
        return [members]
    sample = members[:25]
    centre = max(sample, key=lambda i: sum(similar(items[i], items[j]) for j in sample))
    ranked = sorted((m for m in members if m != centre), key=lambda m: -similar(items[m], items[centre]))
    inside = [centre]
    outside = []
    for m in ranked:
        if len(inside) > 12:  # compare with the centre and a spread of members, not all of them
            probe = [centre, *inside[1 :: max(1, len(inside) // 10)]]
        else:
            probe = inside
        close = sum(similar(items[m], items[i]) for i in probe) / len(probe) >= threshold
        (inside if close else outside).append(m)
    if not outside:
        return [inside]
    if len(outside) == len(members) - 1:
        return [inside] + [[i] for i in outside]
    return [inside] + _cohesive(outside, items, threshold)


def group(items: list[list[str]], threshold: float = 0.6, bands: int = 16, rows: int = 3) -> list[list[int]]:
    """Group near-duplicate token lists. Exact duplicates are merged first, then MinHash
    buckets propose candidates that :func:`similar` confirms."""
    uf = _UnionFind(len(items))
    exact: dict[str, int] = {}
    for i, tokens in enumerate(items):
        key = " ".join(tokens)
        if key in exact:
            uf.union(exact[key], i)
        else:
            exact[key] = i
    reps = list(exact.values())
    seeds = range(bands * rows)
    buckets: dict[tuple, list[int]] = defaultdict(list)
    for i in reps:
        signature = _minhash(_shingles(items[i]), seeds)
        for band in range(bands):
            buckets[(band, *signature[band * rows : (band + 1) * rows])].append(i)
    checked: set[tuple[int, int]] = set()
    budget: Counter = Counter()  # comparisons per prompt, so huge similar-looking histories stay fast
    for members in buckets.values():
        if len(members) < 2:
            continue
        if len(members) > 60:  # a very common bucket: compare each member with a few neighbours only
            members = sorted(members, key=lambda i: items[i])
            pairs = [(members[x], members[x + d]) for x in range(len(members)) for d in (1, 2, 3) if x + d < len(members)]
        else:
            pairs = [(members[x], members[y]) for x in range(len(members)) for y in range(x + 1, len(members))]
        for a, b in pairs:
            if a > b:
                a, b = b, a
            if (a, b) in checked or budget[a] > 40 or budget[b] > 40 or uf.find(a) == uf.find(b):
                continue
            checked.add((a, b))
            budget[a] += 1
            budget[b] += 1
            if similar(items[a], items[b]) >= threshold:
                uf.union(a, b)
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(items)):
        groups[uf.find(i)].append(i)
    final: list[list[int]] = []
    for members in groups.values():
        final.extend(_cohesive(members, items, threshold))
    return sorted(final, key=len, reverse=True)


# ---------------------------------------------------------------------------
# templating


def _slot_name(words: list[str], before: str, taken: Counter) -> str:
    lower = [w.lower() for w in words]
    if lower and all(w.isdigit() or w in NUM_WORDS for w in lower):
        base = "number"
    elif lower and all(w in LANGUAGES for w in lower):
        base = "language"
    elif before.lower() in ("about", "sobre", "on"):
        base = "topic"
    elif before.lower() in ("for", "para") and len(lower) <= 4:
        base = "subject"
    else:
        base = "input"
    taken[base] += 1
    return base if taken[base] == 1 else f"{base}{taken[base]}"


def _tokens_with_space(text: str) -> list[tuple[str, str]]:
    """Split into (token, following whitespace) pairs so the template keeps your layout."""
    out = []
    for match in re.finditer(r"(\S+)(\s*)", text):
        out.append((match.group(1), match.group(2)))
    return out


def build_template(instructions: list[str]) -> tuple[str, list[str]]:
    """Keep the words most versions share and replace the rest with ``{{slots}}``."""
    counts = Counter(" ".join(normalise(i)) for i in instructions)
    best_norm = max(counts, key=lambda k: (counts[k], -len(k)))
    base = min((i for i in instructions if " ".join(normalise(i)) == best_norm), key=len)
    base_tokens = _tokens_with_space(base)
    base_words = [re.sub(r"[^\w'’-]", "", t).lower() for t, _ in base_tokens]
    if len(set(instructions)) == 1 or len(instructions) < 3:
        return base, []
    kept = [0] * len(base_tokens)
    for other in instructions:
        other_words = [re.sub(r"[^\w'’-]", "", t).lower() for t, _ in _tokens_with_space(other)]
        matcher = SequenceMatcher(None, base_words, other_words, autojunk=False)
        for tag, i1, i2, _, _ in matcher.get_opcodes():
            if tag == "equal":
                for k in range(i1, i2):
                    kept[k] += 1
    share = [k / len(instructions) for k in kept]
    pieces: list[str] = []
    variables: list[str] = []
    taken: Counter = Counter()
    k = 0
    while k < len(base_tokens):
        if share[k] >= 0.5 or not base_words[k]:
            pieces.append(base_tokens[k][0] + base_tokens[k][1])
            k += 1
            continue
        start = k
        while k < len(base_tokens) and share[k] < 0.5 and base_words[k]:
            k += 1
        words = [base_tokens[j][0] for j in range(start, k)]
        trailing = re.match(r"^[\w'’-]*(.*)$", words[-1]).group(1)
        before = base_words[start - 1] if start else ""
        name = _slot_name([re.sub(r"[^\w'’-]", "", w) for w in words], before, taken)
        variables.append(name)
        pieces.append("{{" + name + "}}" + trailing + base_tokens[k - 1][1])
    return "".join(pieces).strip(), variables


def _payload_slot(uses: list[Use]) -> str:
    payloads = [u.payload for u in uses if u.payload]
    if len(payloads) * 2 < len(uses):
        return ""
    if sum(p.startswith("```") for p in payloads) * 2 >= len(payloads):
        return "\n\n```\n{{code}}\n```"
    return "\n\n{{text}}"


def _name(text: str) -> str:
    words = [re.sub(r"[^a-z0-9]", "", w) for w in normalise(re.sub(r"\{\{\w+\}\}", " ", text)) if w not in STOPWORDS and w != "<num>"]
    words = [w for w in words if w]
    return "-".join(words[:3]) or "prompt"


# ---------------------------------------------------------------------------
# public entry point


def collect(conversations: list[Conversation], since: datetime | None = None) -> list[Use]:
    uses = []
    for conv in conversations:
        for position, message in enumerate(conv.user_messages):
            if since and message.time and message.time < since:
                continue
            if is_trivial(message.text):
                continue
            instruction, payload = split_message(message.text)
            if not instruction or len(instruction) > MAX_INSTRUCTION:
                continue
            follow_up = position > 0 and not payload and len(instruction) <= FOLLOW_UP_MAX and conv.source not in ("claude-code", "codex")
            uses.append(Use(instruction, payload, conv.source, message.time or conv.created, conv.id, conv.title, conv.url, follow_up))
    return uses


def _templates(uses: list[Use], min_uses: int) -> list[Template]:
    groups = group([normalise(u.instruction) for u in uses])
    out = []
    for members in groups:
        if len(members) < min_uses:
            continue
        chosen = [uses[i] for i in members]
        if len({u.conversation for u in chosen}) < min(min_uses, 2):
            continue  # the same prompt repeated inside one chat is a retry, not a habit
        text, variables = build_template([u.instruction for u in chosen])
        slot = _payload_slot(chosen)
        if slot:
            text += slot
            variables.append("code" if "code" in slot else "text")
        examples = list(dict.fromkeys(u.instruction for u in chosen))[:3]
        out.append(Template(text=text, uses=chosen, variables=variables, examples=examples))
    names: Counter = Counter()
    for template in out:
        base = _name(template.text)
        names[base] += 1
        template.name = base if names[base] == 1 else f"{base}-{names[base]}"
    return sorted(out, key=lambda t: (-t.count, -t.chars_typed, t.name))


def mine(conversations: list[Conversation], min_uses: int = 3, since: datetime | None = None) -> Result:
    uses = collect(conversations, since)
    prompts = [u for u in uses if not u.follow_up]
    follow_ups = [u for u in uses if u.follow_up]
    return Result(
        templates=_templates(prompts, min_uses),
        preferences=_templates(follow_ups, min_uses),
        prompts_read=len(uses),
        conversations_read=len(conversations),
        sources=Counter(c.source for c in conversations),
    )
