"""Read request lists: one Markdown line per item, with an optional card.

The format is in docs/references/guides/today.md. A line that looks like an item
and cannot be read is always reported with its number; it never disappears.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from wiki_core.detectors.secrets import scan_secrets
from wiki_core.ids import slugify
from wiki_core.today_answers import ANSWER_WORDS, Answered, read_answer
from wiki_core.today_dates import (
    Deadline, Moment, UnreadableDate, normalized, only_when, opening_day, read_deadline, sign_of_a_date,
)

# Links and code are single characters while a line is being split, so a dot, a
# pipe or a middle dot inside them never cuts the text.
_INLINE_RE = re.compile(
    r"(?P<ticks>(?<!`)`+(?!`))(?P<code>.+?)(?<!`)(?P=ticks)(?!`)"
    r"|(?P<image>!)?\[(?P<label>(?:[^\[\]\\]|\\.|\[[^\[\]]*\])*)\]"
    r"\(\s*(?P<href><[^<>\n]*>|(?:[^\s()\\]|\\.|\((?:[^\s()\\]|\\.)*\))*)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
    r"|<(?P<auto>[A-Za-z][A-Za-z0-9+.-]*:[^\s<>]+)>"
    r"|(?P<private>[\ue000-\uf8ff])"
)
_TOKEN = "[\ue000-\uf8ff]"
_CODE_RE = re.compile(r"[^\W_][\w.-]{0,159}")
_BULLET_RE = re.compile(r"^[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]+(?:\[ \][ \t]+)?(?P<text>\S.*)$")  # "- [ ] " too
_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
# A code block may open right after a bullet, and "```x```" is code in a line and opens nothing.
_FENCE_RE = re.compile(r"^[ \t]*(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)*(`{3,}(?=[^`]*$)|~{3,})")
_TABLE_RULE_RE = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
_QUOTE_RE = re.compile(r"^(?:>[ \t]*)+")

# Everything below is what an author writes; every language is always accepted.
_RESOLVE = r"(?:Resolve|Resolver)"
_VERIFY = r"(?:Verify|Check|Verificar|Conferir|Comprobar)"
# "Resolve", "Resolve: chat with the shop" or "Resolve, on this computer".
_ROLE_RE = re.compile(rf"^(?:(?P<resolve>{_RESOLVE})|(?P<verify>{_VERIFY}))(?P<own>\s*[:,]\s*\S.*)?$")
_ROLE_WORD_RE = re.compile(rf"^(?:{_RESOLVE}|{_VERIFY})(?![\w-])", re.IGNORECASE)
_TEXT_RESOLVE_RE = re.compile(
    rf"(?:^|(?<=[.!?…»”)\]\ue000-\uf8ff]\s))(?P<label>{_RESOLVE})\s*:\s+(?P<how>\S.*)$"
)
_SINCE = r"(?:since|desde)"
_CODE_END_RE = re.compile(
    rf"(?P<token>{_TOKEN})(?:\s*,?\s*\(?\s*{_SINCE}\s+(?P<since>[^()·\ue000-\uf8ff]+?)\)?)?\s*\.?$", re.IGNORECASE
)
_CODE_SINCE_RE = re.compile(rf"(?P<token>{_TOKEN})\s*,?\s*{_SINCE}\s+(?P<since>[^.·()]+)", re.IGNORECASE)
_LINK_END_RE = re.compile(rf"(?P<token>{_TOKEN})\.?$")
# "[Resolve](file:///my page.html)" and "[Resolve][1]" are not links that anyone here can follow.
_BROKEN_ROLE_RE = re.compile(rf"\[(?P<label>(?:{_RESOLVE}|{_VERIFY})(?![\w-])[^\[\]]*)\]\s?[\[(]")
_BOLD_RE = re.compile(r"(?:\[[xX]\][ \t]+)?\*\*(?P<lead>(?:(?!\*\*).)+)")
_LAST_CODE_RE = re.compile(rf"·\s*{_TOKEN}\s*\.?$")
# Where a bold text or a bullet may say when, and where its title is.
_WHEN_FIRST_RE = re.compile(r"^(?P<when>.+?)(?: · |: | [–—-] )(?P<title>.+)$")
_WHEN_LAST_RE = re.compile(r"^(?P<title>.+)(?: · |: | [–—-] )(?P<when>.+)$")

_CARD_LABELS = {
    "question": "question", "pregunta": "question", "pergunta": "question",
    "why now": "why", "por que ahora": "why", "por que agora": "why",
    "already checked": "checked", "ya comprobe": "checked", "ya verifique": "checked", "ja conferi": "checked",
    "i would": "recommendation", "yo haria": "recommendation", "eu faria": "recommendation",
    "answers": "answers", "respuestas": "answers", "respostas": "answers",
}
CARD_HEADINGS = {"card", "tarjeta", "cartao"}
_ANSWERED = {answered.lower() for answered, _handled, _place in ANSWER_WORDS.values()}
_HANDLED = {handled.lower() for _answered, handled, _place in ANSWER_WORDS.values()}
_CARD_FIELD_RE = re.compile(r"^\*\*(?P<label>[^*]+?)(?:\s*:\s*\*\*|\*\*\s*:)\s*(?P<rest>.*)$", re.DOTALL)
_ASKS = {
    "date": "date", "day": "date", "fecha": "date", "dia": "date", "data": "date",
    "time": "time", "hour": "time", "hora": "time",
    "text": "text", "texto": "text",
}
_ASKS_RE = re.compile(r"\s*\(\s*(?:asks|pide|pede)\s*:\s*(?P<kind>[^()]*)\)\s*\.?\s*$", re.IGNORECASE)

_CLOSED_COLUMNS = {
    "code": {"id", "code", "codigo"},
    "title": {"title", "item", "request", "titulo", "solicitud", "pedido", "assunto", "asunto"},
    "closed": {
        "closed", "closed at", "closed on", "resolved", "resolved at", "resolved on", "done", "done on",
        "cerrado", "cerrado el", "resuelto", "resuelto el",
        "encerrado", "encerrado em", "fechado", "fechado em", "resolvido", "resolvido em",
        "concluido", "concluido em",
    },
    "evidence": {"evidence", "proof", "evidencia", "prueba", "prova"},
}


@dataclass(frozen=True)
class Link:
    label: str
    href: str


@dataclass(frozen=True)
class Problem:
    """Something the author has to fix, at its line."""

    code: str
    line: int
    excerpt: str = ""


@dataclass(frozen=True)
class Checked:
    text: str
    at: Moment | None = None
    links: tuple[Link, ...] = ()


@dataclass(frozen=True)
class Answer:
    label: str
    effect: str = ""
    asks: str | None = None


@dataclass
class Card:
    question: str = ""
    why: str = ""
    checked: list[Checked] = field(default_factory=list)
    recommendation: str = ""
    answers: list[Answer] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)

    def merged(self, other: "Card") -> "Card":
        """This card, with what it lacks taken from the other one."""
        return Card(
            question=self.question or other.question,
            why=self.why or other.why,
            checked=self.checked or other.checked,
            recommendation=self.recommendation or other.recommendation,
            answers=self.answers or other.answers,
            links=[*self.links, *other.links],
        )


@dataclass(frozen=True)
class Record:
    """One line of the history of an item: an answer of the owner, or how an agent handled it."""

    line: int
    raw: str  # as written, without its bullet
    answered: Answered | None = None
    handled: Checked | None = None


@dataclass
class ListItem:
    line: int
    title: str
    text: str = ""
    deadline: Deadline = field(default_factory=Deadline)
    code: str = ""
    since: dt.date | None = None
    section: str | None = None
    group: str | None = None
    resolve: Link | None = None
    resolve_text: str | None = None
    verify: Link | None = None
    links: list[Link] = field(default_factory=list)
    card: Card = field(default_factory=Card)
    history: list[Record] = field(default_factory=list)
    next_answer: tuple[int, int] = (0, 0)  # the line that a new answer takes, and its indentation


def without_answers(items: Iterable[ListItem]) -> list[ListItem]:
    """The same items as if nobody had answered them, wherever they are in the page."""
    return [replace(item, line=0, next_answer=(0, 0), history=[]) for item in items]


@dataclass(frozen=True)
class ClosedItem:
    line: int
    code: str
    title: str
    closed_at: dt.date
    evidence: str  # Markdown, as written


@dataclass
class RequestList:
    items: list[ListItem] = field(default_factory=list)
    closed: list[ClosedItem] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    unread_tables: dict[int, int] = field(default_factory=dict)  # header line -> nonempty rows


# --- inline Markdown ----------------------------------------------------------


class Masked:
    """A line whose links and code spans are one private character each."""

    def __init__(self, text: str) -> None:
        self.tokens: list[re.Match[str]] = []
        self.text = _INLINE_RE.sub(self._mask, text)

    def _mask(self, match: re.Match[str]) -> str:
        if len(self.tokens) >= 0x1900:
            return match.group()
        self.tokens.append(match)
        return chr(0xE000 + len(self.tokens) - 1)

    def __getitem__(self, token: str) -> re.Match[str]:
        return self.tokens[ord(token) - 0xE000]

    def restore(self, text: str) -> str:
        return re.sub(_TOKEN, lambda found: self[found.group()].group(), text)

    def link(self, token: str) -> Link | None:
        match = self[token]
        if match["href"] is None or match["image"]:
            return None
        return Link(plain_text(match["label"]), match["href"].strip("<>"))

    def links(self, text: str) -> list[Link]:
        return [link for token in re.findall(_TOKEN, text) if (link := self.link(token))]

    def code(self, token: str) -> str | None:
        value = self[token]["code"]
        return value.strip() if value and _CODE_RE.fullmatch(value.strip()) else None


def own_label(link: Link) -> bool:
    """Whether a Resolve or Verify link says more than that word."""
    role = _ROLE_RE.match(link.label)
    return bool(role and role["own"])


# The control characters of ASCII and of Latin-1, and the halves of a pair, which nothing can print. The end of a line is not here.
_CONTROL_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\ud800-\udfff]")
_TERMINAL_ORDER_RE = re.compile(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]")  # such as a colour, which has letters after the control character


def without_controls(text: str) -> str:
    """Text without what a terminal would obey, or would use to hide what is beside it. Only the end of a line stays.

    All text that somebody else wrote passes here before it is shown, and before a secret is looked for in it.
    """
    if _CONTROL_RE.search(text) is None:
        return text
    text = re.sub(r"\r\n?|[\x0b\x0c\x85]", "\n", _TERMINAL_ORDER_RE.sub("", text)).replace("\t", " ")
    return _CONTROL_RE.sub("", text)


def plain_text(markdown: str) -> str:
    """Visible text only: a link is its label and code has no backticks."""

    def visible(match: re.Match[str]) -> str:
        if match["code"] is not None:
            return keep(match["code"].strip())
        if match["label"] is not None:
            return keep(plain_text(match["label"]))
        return keep(match["auto"] or match.group())

    kept: list[str] = []

    def keep(text: str) -> str:
        kept.append(text)
        return f"\x00{len(kept) - 1}\x00"

    text = _INLINE_RE.sub(visible, markdown)
    text = re.sub(r"\[\[(?:[^\[\]|]*\|)?([^\[\]|]+)\]\]", r"\1", text)
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|<>~])", lambda match: keep(match.group(1)), text)
    text = re.sub(r"(?<=\d)\*+(?=\d)", lambda match: keep(match.group()), text)  # "3*12" is a size
    text = re.sub(r"(?<=\S)\*+|\*+(?=\S)|~~", "", text)
    text = re.sub(r"(?<!\w)_+(\S(?:.*?\S)?)_+(?!\w)", r"\1", text)
    text = re.sub("\x00(\\d+)\x00", lambda match: kept[int(match.group(1))], text)
    return " ".join(text.split())


def rewrite_links(markdown: str, address) -> str:
    """The same Markdown with every link destination passed through ``address``."""

    def rewrite(match: re.Match[str]) -> str:
        if match["href"] is None:
            return match.group()
        href = address(match["href"].strip("<>"))
        label = match["label"]
        if href is None:
            return label
        return f"{match['image'] or ''}[{label}]({markdown_href(href)})"

    return _INLINE_RE.sub(rewrite, markdown)


def markdown_href(href: str) -> str:
    """A destination that stays one clickable link, even with spaces in it."""
    href = without_controls(href)
    balanced = href.count("(") == href.count(")") and not re.search(r"\([^()]*\(", href)
    return href if balanced and not re.search(r"[\s<>]", href) else f"<{re.sub(r'[<>]', '', href)}>"


_ABBREVIATION_RE = re.compile(
    r"(?:\b(?:Sr|Sra|Srta|Dr|Dra|Mr|Mrs|Ms|St|Jr|vs|approx|aprox|art|cf|ej|ex|fig|núm|no|nº|pág|p|tel|e\.g|i\.e|p\. ?ej|p\. ?ex)"
    r"|\b[A-Z])\.$",
    re.IGNORECASE,
)


def first_sentences(text: str, limit: int = 280) -> str:
    """Whole sentences up to about ``limit`` characters, never a cut one."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    taken = 0
    for match in re.finditer(r"[.!?…]+[\"'»”’)\]]*(?=\s|$)", text):
        end = match.end()
        rest = text[end:].lstrip()
        if rest and (rest[0].islower() or _ABBREVIATION_RE.search(text[:end])):
            continue
        if taken and end > limit:
            break
        taken = end
        if taken >= limit:
            break
    return text[:taken] if taken else text


# --- cards --------------------------------------------------------------------


@dataclass
class _Node:
    """A bullet with its wrapped lines and the bullets below it."""

    line: int
    text: str
    bullet: bool = True
    children: list["_Node"] = field(default_factory=list)
    indent: int = 0


def _bullet_tree(lines: list[tuple[int, str]]) -> list[_Node]:
    roots: list[_Node] = []
    stack: list[tuple[int, _Node]] = []
    after_blank = False
    for number, raw in lines:
        text = raw.expandtabs(4)
        if not text.strip():
            after_blank = True
            continue
        indent = len(text) - len(text.lstrip())
        bullet = _BULLET_RE.match(text)
        if bullet or after_blank:
            while stack and stack[-1][0] >= indent:
                stack.pop()
        after_blank = False
        if stack and not bullet:
            stack[-1][1].text += " " + text.strip()
            continue
        node = _Node(number, bullet["text"].strip() if bullet else text.strip(), bullet=bool(bullet), indent=indent)
        (stack[-1][1].children if stack else roots).append(node)
        stack.append((indent, node))
    return roots


def _walk(nodes: list[_Node]):
    for node in nodes:
        yield node
        yield from _walk(node.children)


def _markdown(nodes: list[_Node], depth: int = 0) -> str:
    return "\n".join(
        f"{'  ' * depth}{'- ' if node.bullet else ''}{node.text}"
        + (f"\n{_markdown(node.children, depth + 1)}" if node.children else "")
        for node in nodes
    )


def _checked(text: str, reader: "_Reader", opened: dt.date | None = None) -> Checked:
    """``What was seen. (day, hour, [where](link))``; other notes stay in the text."""
    masked = Masked(text)
    links = tuple(masked.links(masked.text))
    match = re.match(r"^(?P<text>.*?)\s*\((?P<proof>[^()]*)\)\s*\.?\s*$", masked.text, re.DOTALL)
    if match is None:
        return Checked(plain_text(text), None, links)
    pieces = [piece.strip() for piece in match["proof"].split(",") if piece.strip()]
    numbers = [piece for piece in pieces if re.search(r"\d", piece)]
    notes = [piece for piece in pieces if piece not in numbers and not re.fullmatch(_TOKEN, piece)]
    moment = reader.seen(", ".join(numbers), opened) if numbers else None
    if (numbers and moment is None) or not (numbers or links):
        return Checked(plain_text(text), None, links)
    kept = match["text"] + (f" ({', '.join(notes)})" if notes else "")
    return Checked(plain_text(masked.restore(kept)), moment, links)


def _answer(node: _Node, reader: "_Reader") -> Answer:
    text = " ".join([node.text, *(child.text for child in node.children)])
    asks = None
    match = _ASKS_RE.search(text)
    if match:
        text = text[: match.start()]
        asks = _ASKS.get(normalized(match["kind"]).strip())
        if asks is None:
            reader.problem("unparsed_card", node.line, match.group())
    named = re.match(r"^\*\*(?P<label>.+?)\*\*(?P<effect>.*)$", text, re.DOTALL)
    if named is None:
        label = first_sentences(text, 1)
        return Answer(plain_text(label).rstrip(".:"), plain_text(text[len(label):]), asks)
    return Answer(plain_text(named["label"]).rstrip(".: "), plain_text(named["effect"]).lstrip(".: "), asks)


def _field(node: _Node) -> tuple[str, str]:
    """The bold label of a bullet, ready to compare, and the text after it."""
    match = _CARD_FIELD_RE.match(node.text)
    return (" ".join(normalized(match["label"]).split()), match["rest"].strip()) if match else ("", "")


def _read_card(nodes: list[_Node], reader: "_Reader", *, strict: bool) -> tuple[Card, list[_Node]]:
    """Split bullets into the card and whatever is not part of it.

    ``strict`` is for a card section, where a bullet with an unknown label is a
    typing mistake. Below a list item it may simply be a detail of the text.
    """
    card = Card()
    other: list[_Node] = []
    for node in nodes:
        label, rest = _field(node)
        name = _CARD_LABELS.get(label)
        if name is None:
            other.append(node)
            if strict and node.bullet:
                reader.problem("unparsed_card", node.line, node.text)
            continue
        if name == "answers":
            card.answers.extend(_answer(child, reader) for child in node.children)
            if rest:
                masked = Masked(rest)
                card.answers.extend(
                    Answer(plain_text(masked.restore(label)).rstrip("."))
                    for label in masked.text.split(" · ") if label.strip()
                )
            card.links.extend(link for child in node.children for link in _links(child.text))
        elif name == "checked":
            if rest:
                card.checked.append(_checked(rest, reader))
            card.checked.extend(_checked(child.text, reader) for child in node.children)
        else:
            text = " ".join([rest, *(child.text for child in node.children)]).strip()
            previous = getattr(card, name)
            setattr(card, name, f"{previous} {plain_text(text)}".strip())
            card.links.extend(_links(text))
    return card, other


def _links(markdown: str) -> list[Link]:
    masked = Masked(markdown)
    return masked.links(masked.text)


def read_card_section(
    body: str, *, language: str, page_date: dt.date, zone: dt.tzinfo | None = None, first_line: int = 1
) -> tuple[Card | None, list[Problem]]:
    """The ``## Card`` section of a page, or ``None`` when it has none."""
    reader = _Reader(language, page_date, zone)
    inside: int | None = None
    lines: list[tuple[int, str]] = []
    found = False
    for number, line, code in _lines(body, first_line):
        heading = None if code else _HEADING_RE.match(line)
        if heading:
            level = len(heading.group(1))
            if inside is not None and level <= inside:
                inside = None
            if inside is None and normalized(plain_text(heading.group(2))).rstrip(":") in CARD_HEADINGS:
                inside, found = level, True
            continue
        if inside is not None and not code and line.strip():
            lines.append((number, line))
    if not found:
        return None, []
    card, _other = _read_card(_bullet_tree(lines), reader, strict=True)
    return card, reader.result.problems


# --- lists --------------------------------------------------------------------


def _indent(line: str) -> int:
    wide = line.expandtabs(4)
    return len(wide) - len(wide.lstrip())


def _closes(line: str, fence: str) -> bool:
    return line.strip().startswith(fence) and not line.strip().strip(fence[0])


def _lines(body: str, first_line: int, unclosed: list[int] | None = None):
    """Number, text and whether the line is code; HTML comment blocks become blank.

    Only a closed comment that opens a line counts: a stray ``<!--`` in a
    sentence must not hide the items after it, and one inside code is code. A
    code block of a bullet that is not closed before the next one ends with its
    bullet, as in Markdown: at the first line with less indentation than its text.
    Any other that never closes hides the rest of the page; its line goes to
    ``unclosed``.
    """
    lines = [line.rstrip("\r") for line in body.split("\n")]
    last_end = max((number for number, line in enumerate(lines, first_line) if "-->" in line), default=0)
    fence, opened, column, comment = "", first_line, 0, False
    bullets, after_blank = [0], False  # the indentation of what is below each open bullet
    for number, line in enumerate(lines, first_line):
        if fence and line.strip() and _indent(line) < column:
            fence = ""
        if fence:
            after_blank = True
            yield number, line, True
            if _closes(line, fence):
                fence = ""
            continue
        before, mark, rest = line.partition("<!--")
        if not comment and mark and not before.strip() and ("-->" in rest or number < last_end):
            comment, line = True, rest
        if comment:
            _hidden, end, line = line.partition("-->")
            comment = not end
        match, bullet = _FENCE_RE.match(line), _BULLET_RE.match(line)
        if line.strip() and (match or bullet or after_blank or _HEADING_RE.match(line)):
            bullets = [below for below in bullets if below <= _indent(line)]
        after_blank = not line.strip()
        if bullet:
            bullets.append(_indent(line) + 2)
        if match:
            fence, opened = match.group(1), number
            marker = line[: match.start(1)]
            column = len(marker.expandtabs(4)) if marker.strip() else bullets[-1]
            # Code may be pasted out of its column, so a fence before the next bullet still closes the block.
            for later in lines[number - first_line + 1:]:
                if _closes(later, fence):
                    column = 0
                if not column or (_indent(later) < column and _BULLET_RE.match(later)):
                    break
        yield number, line, bool(match)
    if fence and unclosed is not None:
        unclosed.append(opened)


class _Reader:
    def __init__(self, language: str, page_date: dt.date, zone: dt.tzinfo | None) -> None:
        self.language = language
        self.page_date = page_date
        self.zone = zone
        self.result = RequestList()

    def problem(self, code: str, line: int, text: str = "") -> None:
        self.result.problems.append(Problem(code, line, plain_text(text)))

    def record(self, text: str, opened: dt.date | None = None) -> Moment | None:
        """A date that already happened, or ``None`` when it cannot be read."""
        try:
            read = read_deadline(
                text, language=self.language, page_date=self.page_date, zone=self.zone, record=True, opened=opened
            )
        except UnreadableDate:
            return None
        return read.moments[0] if read and read.moments else None

    def seen(self, text: str, opened: dt.date | None = None) -> Moment | None:
        """Like :meth:`record`, and an hour alone belongs to the day of the page."""
        return self.record(text, opened) or self.record(f"{self.page_date.isoformat()}, {text}")

    def looks_like_item(self, text: str, place: str) -> bool:
        """Signs of a request in a line that does not follow the format.

        The place decides what a sign is worth: a ``bullet`` of its own, one
        ``below`` an item, where bold is only a detail, a ``row`` of a table, or
        the ``text`` of a paragraph or heading, where a day alone is a heading.
        """
        masked = Masked(text)
        if any(masked.code(match["token"]) for match in _CODE_SINCE_RE.finditer(masked.text)):
            return True
        bold = _BOLD_RE.match(masked.text)
        role = bool(_BROKEN_ROLE_RE.search(masked.text) or _TEXT_RESOLVE_RE.search(masked.text)) or any(
            link and _ROLE_RE.match(link.label) for link in map(masked.link, re.findall(_TOKEN, masked.text))
        )
        if role and (bold or place in ("bullet", "text")):
            return True
        if bold and (place == "bullet" or _LAST_CODE_RE.search(masked.text)):
            return True
        lead = bold["lead"] if bold else masked.text
        if place == "bullet" and " · " in lead:
            when, where = lead.partition(" · ")[0], {"language": self.language, "page_date": self.page_date}
            try:
                if read_deadline(when, **where) or only_when(when, **where, title=True):
                    return True
            except UnreadableDate:
                return True
        return self.opens_with_when(lead, place, bold=bool(bold))

    def opens_with_when(self, lead: str, place: str, *, bold: bool) -> bool:
        """Whether a text gives a day and then its title. Outside a list, a day that went by is a note."""
        titled = _WHEN_FIRST_RE.match(lead)
        day = opening_day(lead, language=self.language, page_date=self.page_date)
        if titled and only_when(titled["when"], language=self.language, page_date=self.page_date):
            day = day or "ahead"
        if place == "bullet":
            return bool(day)
        if bold and " · " in lead:
            return bool(day)
        return day == "ahead" and (place == "below" or bool(titled and (bold or " · " in lead)))

    # -- one line --------------------------------------------------------------

    def item(self, line: int, text: str, below: list[tuple[int, str]], end: int) -> ListItem | None:
        nodes = _bullet_tree(below)
        paragraphs = [text]
        while nodes and not nodes[0].bullet:
            paragraph = nodes.pop(0)
            paragraphs.append(paragraph.text)
            nodes = paragraph.children + nodes
        masked = Masked("\n\n".join(paragraphs))
        match = re.match(r"^\*\*(?P<lead>(?:(?!\*\*).)+)\*\*(?P<rest>.*)$", masked.text, re.DOTALL)
        if match is None or not match["lead"].strip():
            self.problem("unparsed_item", line, text)
            return None
        item = ListItem(line=line, title="")
        self._broken_roles(line, masked)
        # The end first: the day an item was opened helps to read its deadline.
        rest = re.sub(r"^[\s.:–—-]+", "", match["rest"])
        texts = [self._tail(item, paragraph.strip(), masked) for paragraph in rest.split("\n\n")]
        self._lead(item, match["lead"].strip(), masked)
        item.next_answer = _next_answer(nodes, end)
        item.history, nodes = self._history(nodes)
        item.card, other = _read_card(nodes, self, strict=False)
        for node in _walk(other):
            loose = self.looks_like_item(node.text, "below" if node.bullet else "text")
            if loose:
                self.problem("unparsed_item", node.line, node.text)
            else:
                self._broken_roles(node.line, Masked(node.text))
            for link in _links(node.text):
                self._other_link(item, link, None if loose else node.line)
        details = _markdown(other)
        item.text = "\n\n".join(part for part in (*texts, details) if part)
        item.links.extend(item.card.links)
        if not item.code or scan_secrets(item.code):
            item.code = _code_from(item.title, line)
            self.problem("missing_code", line, item.title)
        return item

    def _history(self, nodes: list[_Node]) -> tuple[list[Record], list[_Node]]:
        """What was answered and handled, in the order it came, and the bullets that are something else."""
        history: list[Record] = []
        other: list[_Node] = []
        given: dt.date | None = None
        for node in nodes:
            label, rest = _field(node)
            if label in _ANSWERED and (answered := read_answer(node.text)):
                history.append(Record(node.line, node.text, answered=answered))
                given = answered.at.date()
            elif label in _HANDLED and rest:
                rest = " ".join([rest, *(child.text for child in node.children)])
                history.append(Record(node.line, node.text, handled=_checked(rest, self, given)))
            else:
                if label in _ANSWERED | _HANDLED:
                    self.problem("unparsed_answer", node.line, node.text)
                other.append(node)
        return history, other

    def _lead(self, item: ListItem, lead: str, masked: Masked) -> None:
        """``Date · Title.`` or only the title."""
        head, separator, rest = lead.partition(" · ")
        when = plain_text(masked.restore(head)) if separator else ""
        try:
            read = read_deadline(
                when, language=self.language, page_date=self.page_date, zone=self.zone, opened=item.since
            )
        except UnreadableDate:
            read = Deadline(raw=when, unreadable=True)
        read, title = (read, rest) if read else self._unread(lead, masked)
        if read.unreadable:
            self.problem("unparsed_date", item.line, read.raw)
        elif read.doubtful_year:
            self.problem("doubtful_year", item.line, read.raw)
            read = replace(read, moments=(), opens=None, unreadable=True)
        elif read.wrong_weekday:
            self.problem("weekday_mismatch", item.line, read.raw)
        item.deadline = read
        item.title = re.sub(r"(?<!\.)[.:]$", "", plain_text(masked.restore(title))) or plain_text(masked.restore(lead))
        item.links[:0] = masked.links(title)

    def _unread(self, lead: str, masked: Masked) -> tuple[Deadline, str]:
        """A bold text that says when in some other form, as in ``Today: pay``, and its title."""
        where = {"language": self.language, "page_date": self.page_date}
        for pattern in (_WHEN_FIRST_RE, _WHEN_LAST_RE):
            match = pattern.match(lead)
            # At the end, "Pages: 10-12" is not about a day, and "Pay · 10-12" is.
            if match and only_when(match["when"], **where, title=pattern is _WHEN_FIRST_RE or " · " in lead):
                return Deadline(raw=match["when"].strip(" .:"), unreadable=True), match["title"]
        sign = sign_of_a_date(plain_text(masked.restore(lead)), **where).rstrip(".")
        return Deadline(raw=sign, unreadable=bool(sign)), lead

    def _tail(self, item: ListItem, rest: str, masked: Masked) -> str:
        """Take ``[Resolve] · [Verify] · `code`, since …`` from the end; return the text."""
        text = rest
        while True:
            text = re.sub(r"[\s·,;]+$", "", text)
            code = None if item.code else _CODE_END_RE.search(text)
            if code and masked.code(code["token"]) and (
                code["since"] or re.search(r"(?:^|·)\s*$", text[: code.start()])
            ):
                self._take_code(item, code, masked)
                text = text[: code.start()]
                continue
            last = _LINK_END_RE.search(text)
            if last and self._role(item, last["token"], masked):
                text = text[: last.start()]
                continue
            if last and text[: last.start()].endswith("· ") and (link := masked.link(last["token"])):
                self._other_link(item, link, item.line)
                text = text[: last.start()]
                continue
            break
        if item.resolve is None and (found := list(_TEXT_RESOLVE_RE.finditer(text))):
            how = found[-1]
            item.resolve = Link(how["label"], "")
            item.resolve_text = plain_text(masked.restore(how["how"])).rstrip(".")
            item.links.extend(masked.links(how["how"]))
            text = text[: how.start()].rstrip()
        # Out of place they still count, and the text stays as it was written.
        for code in () if item.code else _CODE_SINCE_RE.finditer(text):
            if masked.code(code["token"]):
                self._take_code(item, code, masked)
                break
        for token in re.findall(_TOKEN, text):
            if not self._role(item, token, masked) and (link := masked.link(token)):
                self._other_link(item, link, item.line)
        return masked.restore(text)

    def _broken_roles(self, line: int, masked: Masked) -> None:
        for broken in _BROKEN_ROLE_RE.finditer(masked.text):
            self.problem("unread_role", line, broken["label"])

    def _other_link(self, item: ListItem, link: Link, line: int | None) -> None:
        """A link of the text. One that seems to be a Resolve or Verify is reported, or nobody would miss it."""
        item.links.append(link)
        if line and _ROLE_WORD_RE.match(link.label):
            self.problem("unread_role", line, link.label)

    def _take_code(self, item: ListItem, match: re.Match[str], masked: Masked) -> None:
        item.code = masked.code(match["token"]) or ""
        if match["since"]:
            since = self.record(match["since"])
            item.since = since.date if since else None
            if since is None:
                self.problem("unparsed_date", item.line, match["since"])

    def _role(self, item: ListItem, token: str, masked: Masked) -> bool:
        link = masked.link(token)
        role = _ROLE_RE.match(link.label) if link else None
        if link is None or role is None:
            return False
        name = "resolve" if role["resolve"] else "verify"
        if getattr(item, name) is not None:
            return False
        setattr(item, name, link)
        return True

    # -- tables ----------------------------------------------------------------

    def loose_row(self, line: int, cells: list[str]) -> None:
        if any(self.looks_like_item(cell, "row") for cell in cells):
            self.problem("unparsed_item", line, " | ".join(cells))

    def closed_row(self, line: int, columns: dict[str, int], cells: list[str]) -> None:
        if not columns:
            # Keep the stronger, line-specific error for malformed requests.
            self.loose_row(line, cells)
            return

        def cell(name: str) -> str:
            index = columns.get(name)
            return cells[index].strip() if index is not None and index < len(cells) else ""

        if not any(value.strip() for value in cells):
            return
        code = plain_text(cell("code"))
        evidence = cell("evidence")
        closed_at = self.record(plain_text(cell("closed")))
        title = plain_text(cell("title")) or first_sentences(plain_text(evidence), 1).rstrip(".") or code.replace("-", " ")
        if closed_at is None or not (code or title):
            self.problem("unparsed_closed", line, " | ".join(cells))
            return
        self.result.closed.append(ClosedItem(line, code or _code_from(title, line), title, closed_at.date, evidence))


def _next_answer(nodes: list[_Node], end: int) -> tuple[int, int]:
    """Where one more answer goes: below the last line of the history, or else between the text and the card.

    It has the indentation of the bullet that it goes before, or of the last one, so none ends up below another.
    """
    labels = [_field(node)[0] for node in nodes]
    after = max((index for index, label in enumerate(labels, 1) if label in _ANSWERED | _HANDLED), default=0)
    at = after or next((index for index, label in enumerate(labels) if label in _CARD_LABELS), len(nodes))
    line, beside = (nodes[at].line, nodes[at]) if at < len(nodes) else (end, nodes[-1] if nodes else None)
    return line, max(2, beside.indent) if beside else 2


def _code_from(title: str, line: int) -> str:
    """A code for what has none. It is shown everywhere, so it never carries an access secret of the title."""
    return f"line-{line}" if scan_secrets(title) else "-".join(slugify(title).split("-")[:8])


def _cells(row: str) -> list[str]:
    masked = Masked(row.strip())
    text = re.sub(r"^\||(?<!\\)\|$", "", masked.text)
    return [masked.restore(cell).replace("\\|", "|").strip() for cell in re.split(r"(?<!\\)\|", text)]


def _closed_columns(header: list[str]) -> dict[str, int]:
    columns: dict[str, int] = {}
    for index, name in enumerate(header):
        for column, names in _CLOSED_COLUMNS.items():
            if normalized(plain_text(name)) in names:
                columns.setdefault(column, index)
    return columns if "closed" in columns and ("code" in columns or "title" in columns) else {}


def read_request_list(
    body: str, *, language: str, page_date: dt.date, zone: dt.tzinfo | None = None, first_line: int = 1
) -> RequestList:
    """Every item, closed row and unreadable line of a list page."""
    reader = _Reader(language, page_date, zone)
    result = reader.result
    section: str | None = None
    group: str | None = None
    current: tuple[int, str, list[tuple[int, str]]] | None = None
    end = 0  # the line after the last one of the open item
    in_list = False  # a bullet is open, so an indented bullet is below it
    after_blank = True
    columns: dict[str, int] | None = None  # None outside a table
    header = 0
    quoted = False
    quote_depth, quote_fence = 0, ""
    previous = ""
    unclosed: list[int] = []

    def close() -> None:
        nonlocal current
        if current is not None:
            item = reader.item(*current, end)
            if item is not None:
                item.section, item.group = section, group
                result.items.append(item)
        current = None

    for number, line, code in _lines(body, first_line, unclosed):
        text = line.strip()
        quote = _QUOTE_RE.match(text)
        table_line = text[quote.end():] if quote else text
        depth = quote[0].count(">") if quote else 0
        # A quoted fence is code only inside its own block quote.
        if code or depth < quote_depth:
            quote_depth = 0
        if quote_depth:
            code = True
            if depth == quote_depth and _closes(table_line, quote_fence):
                quote_depth = 0
        elif depth and not code and (opening := _FENCE_RE.match(table_line)):
            quote_depth, quote_fence = depth, opening.group(1)
            code = True
        if code or not text:
            if current is not None:
                current[2].append((number, ""))
                end = number + 1 if code else end
            after_blank, columns, previous = True, None, ""
            continue
        in_quote = bool(quote)
        # Markdown permits short rows with no pipes. A new block starts
        # ordinary list parsing again, even without an intervening blank.
        if (columns is not None and quoted == in_quote and table_line
                and not _BULLET_RE.match(table_line) and not _HEADING_RE.match(table_line)
                and ("|" in table_line or not columns)):
            cells = _cells(table_line)
            if not columns and any(cells):
                result.unread_tables[header] = result.unread_tables.get(header, 0) + 1
            reader.closed_row(number, columns, cells)
            continue
        if (_TABLE_RULE_RE.match(table_line) and "|" in previous
                and in_quote == previous.lstrip().startswith(">")):
            header = number - 1
            quoted = in_quote
            # A quoted example is never evidence that a wiki item was closed.
            columns = {} if quoted else _closed_columns(_cells(previous))
            continue
        columns = None
        indent = _indent(line)
        heading, bullet = _HEADING_RE.match(line), _BULLET_RE.match(line)
        if heading:
            close()
            in_list = False
            level, name = len(heading.group(1)), plain_text(heading.group(2))
            if reader.looks_like_item(heading.group(2), "text"):
                reader.problem("unparsed_item", number, heading.group(2))
            if level <= 2:
                section, group = (None if level == 1 else name), None
            else:
                group = name
        elif bullet and (indent < 2 or (not in_list and indent < 4)):
            close()
            in_list = True
            if reader.looks_like_item(bullet["text"], "bullet"):
                current, end = (number, bullet["text"].strip(), []), number + 1
        elif current is not None and (indent >= 2 or (not after_blank and text[0] not in "|>")):
            end = number + 1
            bold = None if bullet else _BOLD_RE.match(text)
            if bold and reader.opens_with_when(bold["lead"], "text", bold=True):
                reader.problem("unparsed_item", number, text)
            elif bullet or after_blank or current[2]:
                current[2].append((number, line))
            else:
                current = (current[0], f"{current[1]} {text}", [])
        else:
            close()
            in_list = in_list and (indent >= 2 or not after_blank)
            text = table_line
            bullet = _BULLET_RE.match(text)
            if text.startswith("|"):
                reader.loose_row(number, _cells(text))
            elif reader.looks_like_item(bullet["text"] if bullet else text, "bullet" if bullet else "text"):
                reader.problem("unparsed_item", number, text)
        after_blank, previous = False, line
    close()
    for number in unclosed:
        reader.problem("unclosed_code", number)
    return result
