"""The answers of the owner in a request list: how one is written, read back and counted.

An answer is one line below its item, and an agent adds another line when it has
been handled. The words of the owner are kept exactly, so they are escaped here,
by :func:`write_answer`, and restored here, by :func:`read_answer`, and nowhere
else. The format is in docs/references/guides/today.md.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from wiki_core.today_dates import hour_label

# What names an answer, what names the line of the agent, and where the answer was given.
ANSWER_WORDS = {
    "en": ("Answered", "Handled", "on the desk"),
    "es": ("Respondido", "Atendido", "en la pantalla"),
    "pt": ("Respondido", "Tratado", "na tela"),
}
# The answer that only puts an item off. No agent has anything to do about it.
LEAVE_UNTIL = {"en": "Leave until", "es": "Dejar para", "pt": "Deixar para"}

_BREAK_RE = re.compile(r"\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]")
# Control characters, marks that turn the direction of the text, and halves of a character.
_HIDDEN_RE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")
# An address ends before the punctuation of the sentence it is in.
_ESCAPE_RE = re.compile(
    r"(?P<url>(?i:https?)://(?=\w)(?:\([^\s<>()\[\]\\`]*\)|[^\s<>()\[\]\\`])+(?<![.,;:!?'\"»”’*_~|]))"
    r"|(?P<sign>[&<>])|(?P<mark>[\\`*_\[\]~|↵]|(?<=\])\()|\n"
)
_ESCAPED_RE = re.compile(r"<(?P<url>(?i:https?)://[^\s<>]+)>|&(?P<sign>amp|lt|gt);|\\(?P<mark>.)| ↵ ")
_SIGNS = {"&": "amp", "<": "lt", ">": "gt"}
_CHARACTERS = {name: sign for sign, name in _SIGNS.items()}

_DAY = r"(?:\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})"
_HOUR = r"\d{1,2}(?::\d{2}|h(?:\d{2})?)"
_LANGUAGES = {place: language for language, (_answered, _handled, place) in ANSWER_WORDS.items()}
_ANSWER_RE = re.compile(
    r"\*\*(?:Answered|Respondido):\*\*(?: \*\*(?P<label>(?:<[^<>]*>|\\.|[^\\*<])+?)\.\*\*)?"
    rf"(?: (?P<day>{_DAY}))?(?: (?P<time>{_HOUR}))?(?: «(?P<text>.*)»)?"
    rf" \((?P<on>{_DAY}), (?P<at>{_HOUR}), (?P<place>{'|'.join(_LANGUAGES)})\)"
)
_LINE_RE = re.compile(r"^ {2,}- (?P<answer>\*\*(?:Answered|Respondido):\*\* .*?)\r?$", re.MULTILINE)


@dataclass(frozen=True)
class Answered:
    """One answer: the name of the one that was chosen, what it asked for and the owner's own words."""

    at: dt.datetime  # in the time zone of the owner, to the minute
    label: str = ""
    day: dt.date | None = None
    time: dt.time | None = None
    text: str = ""

    @property
    def leaves_until(self) -> bool:
        """Whether it only puts the item off, until a day that it says."""
        return self.day is not None and self.label in LEAVE_UNTIL.values()


def clean_text(text: str) -> str:
    """The words of a person without what nobody sees. What :func:`read_answer` gives back is this."""
    text = _BREAK_RE.sub("\n", text).replace("\t", " ")
    return unicodedata.normalize("NFC", _HIDDEN_RE.sub("", text)).strip()


def _escaped(text: str) -> str:
    def escape(found: re.Match[str]) -> str:
        if found["url"]:
            return f"<{found['url']}>"
        if found["sign"]:
            return f"&{_SIGNS[found['sign']]};"
        return f"\\{found['mark']}" if found["mark"] else " ↵ "

    return _ESCAPE_RE.sub(escape, clean_text(text))


def _unescaped(text: str) -> str:
    return _ESCAPED_RE.sub(
        lambda found: found["url"] or _CHARACTERS.get(found["sign"] or "") or found["mark"] or "\n", text
    )


def _written_day(day: dt.date, language: str) -> str:
    return day.isoformat() if language == "en" else f"{day:%d/%m/%Y}"


def _read_day(text: str) -> dt.date:
    return dt.date.fromisoformat(text if "-" in text else "-".join(reversed(text.split("/"))))


def _read_hour(text: str) -> dt.time:
    hour, _, minute = text.replace("h", ":").partition(":")
    return dt.time(int(hour), int(minute or 0))


def written_moment(at: dt.datetime, language: str) -> str:
    """A day and an hour as these lines have them, with the year, because the page may be read much later."""
    return f"{_written_day(at.date(), language)}, {hour_label(at.time(), language)}"


def write_answer(answer: Answered, language: str) -> str:
    """The line of an answer, without its bullet. Whatever the text is, it stays one line of plain text."""
    word, _handled, place = ANSWER_WORDS[language]
    label, text = _escaped(answer.label), _escaped(answer.text)
    if not label and not text:
        raise ValueError("an answer needs a name or a text")
    parts = [
        f"**{word}:**",
        f"**{label}.**" if label else "",
        _written_day(answer.day, language) if answer.day else "",
        hour_label(answer.time, language) if answer.time else "",
        f"«{text}»" if text else "",
        f"({written_moment(answer.at, language)}, {place})",
    ]
    return " ".join(part for part in parts if part)


def read_answer(line: str) -> Answered | None:
    """An answer from its line, without its bullet, or ``None`` when :func:`write_answer` did not write it.

    A line with a loose link or a sign that is not escaped is somebody else's
    text. It is not taken for the words of the owner.
    """
    found = _ANSWER_RE.fullmatch(line)
    if found is None:
        return None
    try:
        answer = Answered(
            at=dt.datetime.combine(_read_day(found["on"]), _read_hour(found["at"])),
            label=_unescaped(found["label"] or ""),
            day=_read_day(found["day"]) if found["day"] else None,
            time=_read_hour(found["time"]) if found["time"] else None,
            text=_unescaped(found["text"] or ""),
        )
        return answer if write_answer(answer, _LANGUAGES[found["place"]]) == line else None
    except ValueError:  # such as November 31
        return None


def is_answer_line(line: str) -> bool:
    """Whether a whole line of a page, with its bullet, is an answer of the owner."""
    found = _LINE_RE.fullmatch(line)
    return bool(found and read_answer(found["answer"]))


def replace_answers(page: str, change: Callable[[Answered], str]) -> str:
    """The same page, line by line, with ``change(answer)`` in the place of each answer."""

    def replace(found: re.Match[str]) -> str:
        answer = read_answer(found["answer"])
        return found.group() if answer is None else change(answer)

    return _LINE_RE.sub(replace, page)


def back_on(answer: Answered, handled: bool, deadlines: Iterable[dt.date]) -> dt.date | None:
    """The day an answered item is in front again, or ``None`` while only an agent can bring it back.

    It is the day the owner chose. Without one, it is the deadline, or the next
    day when the deadline had already come. Once handled, it is back at once.
    """
    given = answer.at.date()
    if answer.day and (answer.day > given or answer.leaves_until):
        return answer.day
    if handled:
        return given
    days = sorted(deadlines)
    return next((day for day in days if day > given), given + dt.timedelta(days=1)) if days else None


def item_mark(content: object, lines: Iterable[str]) -> str:
    """What an item says, and the lines recorded in it, as ``<16 hex>-<16 hex>``.

    The owner answers the item that is on the screen. When the mark is another
    one, the item is no longer the same. The two parts are apart so that whoever
    wrote the last lines can leave them out of the comparison.
    """
    return "-".join(
        hashlib.sha256(json.dumps(part, ensure_ascii=False).encode()).hexdigest()[:16] for part in (content, list(lines))
    )
