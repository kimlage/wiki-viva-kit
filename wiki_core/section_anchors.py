"""The sections a page has, as GitHub names them, for the links that point to one with ``#``.

GitHub gives each heading an anchor: the text that the reader sees, in small letters, without
punctuation, with a dash for each space, and ``-1``, ``-2`` after a name that came before. A tag
with ``id`` or ``name`` gives one too. A link to a section that the page no longer has still opens
the page, so nobody sees that it is wrong.

Use that asked for it: a section of a page changed its name, and the link to it from another page
passed the whole check.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import get_close_matches
from urllib.parse import unquote

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_ATX = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(?P<text>.*?))?(?:[ \t]+#+)?[ \t]*$")
_SETEXT = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")
_NOT_A_PARAGRAPH = re.compile(r"^\s*(?:$|#|>|[-*+][ \t]|\d{1,9}[.)][ \t]|\||<|```|~~~)")
_HTML_ID = re.compile(r"<[A-Za-z][^>]*?\s(?:id|name)\s*=\s*([\"'])(?P<id>[^\"']+)\1", re.IGNORECASE)
_IMAGE_OR_LINK = re.compile(r"!?\[(?P<label>[^\]]*)\](?:\([^)]*\)|\[[^\]]*\])?")
_AUTOLINK = re.compile(r"<(?P<url>[A-Za-z][\w+.-]*:[^<>\s]*)>")
_TAG = re.compile(r"</?[A-Za-z][^>]*>")
_EMPHASIS = re.compile(r"(?<![\w\\])(?:\*{1,3}|_{1,3}|~~)|(?:\*{1,3}|_{1,3}|~~)(?![\w])")
_ENTITY = re.compile(r"&(?:#\d+|#x[0-9A-Fa-f]+|\w+);")
# A link to a line works only in the plain view of a file; it is no section.
_LINE = re.compile(r"L\d+(?:C\d+)?(?:-L\d+(?:C\d+)?)?")


def slug(text: str) -> str:
    """The anchor that GitHub gives to a heading with this text, before ``-1`` is added to a repeated one."""
    text = _AUTOLINK.sub(lambda found: found["url"], text)
    text = _IMAGE_OR_LINK.sub(lambda found: found["label"], text)
    text = _TAG.sub("", text).replace("`", "")
    text = _EMPHASIS.sub("", text)
    text = _ENTITY.sub("", re.sub(r"\\(.)", r"\1", text))
    kept = (char for char in text.lower()
            if char in " -_" or unicodedata.category(char)[0] in "LNM")
    return "".join(kept).replace(" ", "-")


def anchors(text: str) -> set[str]:
    """Every anchor of a Markdown page: its headings, in their order, and the ``id`` or ``name`` of its tags."""
    found: set[str] = set()
    seen: dict[str, int] = {}

    def add(name: str) -> None:
        original = name
        while name in seen:
            seen[original] += 1
            name = f"{original}-{seen[original]}"
        seen[name] = 0
        found.add(name)

    lines = text.splitlines()
    start = 0
    if lines and lines[0] == "---" and "---" in lines[1:]:
        start = lines.index("---", 1) + 1
    fence = ""
    previous = ""
    for line in lines[start:]:
        opened = _FENCE.match(line)
        if fence:
            if opened and opened[1][0] == fence[0] and len(opened[1]) >= len(fence) and not line.strip()[len(opened[1]):].strip("`~"):
                fence = ""
            previous = ""
            continue
        if opened:
            fence, previous = opened[1], ""
            continue
        for tag in _HTML_ID.finditer(line):
            found.add(tag["id"])
        if heading := _ATX.match(line):
            add(slug(heading["text"] or ""))
            previous = ""
            continue
        if _SETEXT.match(line) and previous and not _NOT_A_PARAGRAPH.match(previous):
            add(slug(previous.strip()))
            previous = ""
            continue
        previous = line
    return found


def missing(anchor: str, names: set[str]) -> tuple[bool, str | None]:
    """Whether the page lacks the section of ``#anchor``, and the name it has that is most like it."""
    wanted = unquote(anchor)
    if not wanted or _LINE.fullmatch(wanted):
        return False, None
    known = {name.casefold(): name for name in names}
    if wanted.casefold() in known:
        return False, None
    closest = get_close_matches(wanted.casefold(), list(known), n=1, cutoff=0.5)
    return True, known[closest[0]] if closest else None
