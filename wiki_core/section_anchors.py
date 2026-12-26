"""The sections a page has, as GitHub names them, for the links that point to one with ``#``.

GitHub gives each heading an anchor: the text that the reader sees, in small letters, without
punctuation, with a dash for each space, and ``-1``, ``-2`` after a name that came before. A tag
with ``id`` or ``name`` gives one too. A link to a section that the page no longer has still opens
the page, so nobody sees that it is wrong.

Use that asked for it: a section of a page changed its name, and the link to it from another page
passed the whole check.

A right link that is called wrong stops the work of somebody, and a name too many stops nobody. So
a heading counts wherever its line may be one: in a quote, in an item of a list and also in a block
of code, which is not read apart. And only a heading of plain words has a sure anchor. One with
code, a tag, a link, an image or an emoji is read in several ways, and a link to it is compared by
its letters and numbers alone.
"""

from __future__ import annotations

import html
import re
import unicodedata
from difflib import get_close_matches
from itertools import product
from typing import NamedTuple
from urllib.parse import unquote

_IN_A_QUOTE_OR_AN_ITEM = re.compile(r"^(?:[ \t]*(?:>|[-*+][ \t]|\d{1,9}[.)][ \t]))*[ \t]*")
_ATX = re.compile(r"^#{1,6}(?:[ \t]+(?P<text>.*?))?(?:[ \t]+#+)?[ \t]*$")
_SETEXT = re.compile(r"^(?:=+|-+)[ \t]*$")
_FENCE = re.compile(r"(?P<mark>`{3,}|~{3,})(?P<after>.*)$")
_ITEM = re.compile(r" {0,3}(?:(?:[-*+]|\d{1,9}[.)])(?:[ \t]|$)|\[\^[^\[\]\s]+\]:)")  # Or the text of a note at the foot.
_LINES_OF_A_TITLE = 8  # A title written with a line below it may have more than one line. This many are enough.
_HTML_HEADING = re.compile(r"<h([1-6])\b[^<>]*>(?P<text>.{0,2000}?)</h\1\s*>", re.IGNORECASE | re.DOTALL)
_HTML_TAG = re.compile(r"<[A-Za-z][^<>]*>")
_HTML_ID = re.compile(r"\s(?:id|name)\s*=\s*(?:\"([^\"]+)\"|'([^']+)'|([^\s\"'>]+))", re.IGNORECASE)
_CODE = re.compile(r"(?<!`)(`+)(?!`)(?P<code>.+?)(?<!`)\1(?!`)")
# A label may have brackets in it, and an address may have parentheses: `[Mercury](https://a.example/Mercury_(planet))`.
_LABEL = r"\[(?P<label>(?:[^\[\]\\]|\\.|\[[^\[\]]*\])*)\]"
_ADDRESS = r"(?:\((?:[^()\\]|\\.|\([^()]*\))*\)|\[[^\[\]]*\])?"
_IMAGE = re.compile("!" + _LABEL + _ADDRESS)
_LINK = re.compile(_LABEL + _ADDRESS)
_NOTE = re.compile(r"\[\^(?P<label>[^\[\]\s]+)\](?!:)")
_TEXT_OF_A_NOTE = re.compile(r"^ {0,3}\[\^([^\[\]\s]+)\]:", re.MULTILINE)
_AUTOLINK = re.compile(r"<(?P<url>[A-Za-z][\w+.-]*:[^<>\s]*)>")
_TAG_OR_COMMENT = re.compile(  # Only what is a tag: `Map<K, V>` has none, and the reader sees it whole.
    r"<!--.*?-->|</?[A-Za-z][\w-]*(?:\s+[A-Za-z_:][\w:.-]*(?:\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s\"'=<>`]+))?)*\s*/?>")
_EMPHASIS = re.compile(r"(?<![\w\\])(?:\*{1,3}|_{1,3}|~~)|(?:\*{1,3}|_{1,3}|~~)(?![\w])")
_MARKUP = re.compile(r"[`<>\[\]&\\*_~$\t]|:\w+:|  ")
# A link to a line works only in the plain view of a file, and the name of a note at the foot comes from its mark.
_NO_SECTION = re.compile(r"L\d+(?:C\d+)?(?:-L\d+(?:C\d+)?)?|top|fn(?:ref)?-.+", re.IGNORECASE)


class Anchors(NamedTuple):
    """The names of the sections of a page: the sure ones, and the letters and numbers of the others."""

    names: frozenset[str]
    letters: frozenset[str]


def _folded(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def _letters(name: str) -> str:
    """What stays of a name in any reading of it: its letters and its numbers."""
    return "".join(char for char in _folded(name) if unicodedata.category(char)[0] == "L" or char.isdecimal())


def _seen(text: str, *, tags: bool = False, images: bool = False, references: bool = True,
          notes: dict[str, str] | None = None) -> str:
    """The text of a heading that a reader sees, with the number of each of the ``notes`` that it calls.

    ``tags`` and the text of ``images`` stay in it when asked for. Without ``references``, ``[a][b]`` is no link.
    """
    codes: list[str] = []

    def keep(found: re.Match[str]) -> str:  # Nothing inside a code is a tag, a link or a mark of emphasis.
        codes.append(found["code"])
        return chr(0xE000 + len(codes) - 1)

    text = _CODE.sub(keep, text)
    text = _NOTE.sub(lambda found: (notes or {}).get(found["label"], found[0]), text)
    text = _AUTOLINK.sub(lambda found: found["url"], text)
    text = _IMAGE.sub(lambda found: found["label"] if images else "", text)
    text = _LINK.sub(lambda found: found["label"] if references or found[0].endswith(")") else found[0], text)
    text = text if tags else _TAG_OR_COMMENT.sub("", text)
    text = html.unescape(re.sub(r"\\(\W)", r"\1", _EMPHASIS.sub("", text)))
    return "".join(codes[ord(char) - 0xE000] if 0 <= ord(char) - 0xE000 < len(codes) else char for char in text)


def slug(text: str, notes: dict[str, str] | None = None) -> str:
    """The anchor that GitHub gives to a heading with this text, before ``-1`` is added to a repeated one."""
    kept = (char for char in _seen(text, notes=notes).lower()
            if char in " -_" or unicodedata.category(char)[0] in "LM" or char.isdecimal())
    return "".join(kept).replace(" ", "-")


def _is_plain(text: str) -> bool:
    """Whether a heading has one reading only: words, numbers and punctuation."""
    return not _MARKUP.search(text) and all(
        char.isascii() or unicodedata.category(char)[0] in "LP" or char.isdecimal()
        for char in unicodedata.normalize("NFC", text))


def anchors(text: str) -> Anchors:
    """Every anchor of a Markdown page: its headings, in their order, and the ``id`` or ``name`` of its tags."""
    names: set[str] = set()
    letters: set[str] = set()
    times: dict[str, int] = {}
    notes: dict[str, str] = {}  # The number that a reader sees in place of `[^label]`, which is part of the name.
    if with_text := set(_TEXT_OF_A_NOTE.findall(text)):
        examples = example_lines(text)
        for number, line in enumerate(text.splitlines(), 1):
            for note in _NOTE.finditer(_CODE.sub("", line)) if number not in examples else ():
                if note["label"] in with_text:
                    notes.setdefault(note["label"], str(len(notes) + 1))

    def add(heading: str, *, sure: bool = True) -> None:
        sure = sure and _is_plain(heading)
        names.add(slug(heading, notes))
        readings = {_letters(heading)} if sure else {
            _letters(heading), _letters(html.unescape(heading)),
            *(_letters(_seen(heading, tags=tags, images=images, references=references, notes=numbers))
              for tags, images, references, numbers in product((False, True), (False, True), (False, True), (None, notes)))}
        for reading in readings:
            name = reading
            while name in times:
                if name != reading:  # GitHub counts only the headings of one name, so this may be the name of this one.
                    letters.add(name)
                times[reading] += 1
                name = f"{reading}{times[reading]}"
            times[name] = 0
            if name != reading or not sure:
                letters.add(name)

    lines = text.splitlines()
    start = 0
    if lines and lines[0] == "---" and "---" in lines[1:]:
        start = lines.index("---", 1) + 1
    before: list[str] = []
    for line in lines[start:]:
        line = _IN_A_QUOTE_OR_AN_ITEM.sub("", line)
        if heading := _ATX.match(line):
            add(heading["text"] or "")
            before = []
        elif before and _SETEXT.match(line):
            add(before[-1].strip())
            for first in range(len(before) - 1):  # Any of the lines before may be the first one of the title.
                add(" ".join(before[first:]), sure=False)
            before = []
        else:
            before = [*before[1 - _LINES_OF_A_TITLE:], line] if line else []
    body = "\n".join(lines[start:])
    for heading in _HTML_HEADING.finditer(body):
        add(" ".join(heading["text"].split()), sure=False)
    for tag in _HTML_TAG.finditer(body):
        names.update(next(filter(None, found)) for found in _HTML_ID.findall(tag[0]))
    return Anchors(frozenset(names), frozenset(letters))


_CODE_OR_COMMENT = re.compile(_CODE.pattern + r"|<!--.*?(?:-->|$)")


def in_an_example(line: str, start: int) -> bool:
    """Whether what starts there in a line is inside a code or a comment."""
    return any(span.start() < start < span.end() for span in _CODE_OR_COMMENT.finditer(line))


def example_lines(text: str) -> set[int]:
    """The numbers of the lines in a block of code or in a comment, where a link is written and leads nowhere.

    A line with four spaces is code only after an empty line and out of a list, because in a list it is its text.
    """
    found: set[int] = set()
    fence = ""  # Only a mark as long as this one, or longer, closes the block.
    quoted = in_item = comment = after_empty = in_list = in_code = False
    indent = 0
    for number, raw in enumerate(text.splitlines(), 1):
        line = _IN_A_QUOTE_OR_AN_ITEM.sub("", raw)
        before = raw[:len(raw) - len(line)]
        if fence and (quoted and ">" not in before or in_item and raw.strip() and raw[0] not in " \t"):
            fence = ""  # The quote or the item ended, and the block in it too.
        if fence:
            found.add(number)
            closing = _FENCE.match(line if quoted else raw.strip())
            if (closing and closing["mark"].startswith(fence) and not closing["after"].strip()
                    and len(before) < indent + 4):
                fence = ""
        elif comment:
            found.add(number)
            comment = "-->" not in raw
        elif not raw.strip():
            after_empty = True
            continue
        elif raw.startswith(("    ", "\t")) and not in_list:
            in_code = in_code or after_empty
            if in_code:
                found.add(number)
        else:
            in_code = False
            in_list = bool(_ITEM.match(raw)) or in_list and (raw[0] in " \t" or not after_empty)
            mark = _FENCE.match(line)
            if mark and "`" not in mark["after"]:
                fence, indent, quoted = mark["mark"], len(before), ">" in before
                in_item = in_list and indent > 1 and not quoted
                found.add(number)
            # In the middle of a text, a comment that does not end in it is only text.
            comment = line.startswith("<!--") and "-->" not in line
        after_empty = False
    return found


def missing(anchor: str, page: Anchors) -> tuple[bool, str | None]:
    """Whether the page lacks the section of ``#anchor``, and the name it has that is most like it."""
    wanted = unquote(anchor).partition(":~:")[0].removeprefix("user-content-")  # After `:~:` comes a text to find.
    if not _letters(wanted) or _NO_SECTION.fullmatch(wanted) or _letters(wanted) in page.letters:
        return False, None
    known = {_folded(name): name for name in sorted(page.names)}
    if _folded(wanted) in known:
        return False, None
    closest = get_close_matches(_folded(wanted), list(known), n=1, cutoff=0.5)
    return True, known[closest[0]] if closest else None
