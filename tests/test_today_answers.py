"""The answers of the owner in a list: how a line is written and read back, and when an item returns."""

from __future__ import annotations

import datetime as dt
import json
import random
from pathlib import Path

import pytest

from wiki_core.today_answers import (
    LEAVE_UNTIL, Answered, back_on, clean_text, is_answer_line, read_answer, replace_answers,
    write_answer,
)

ROOT = Path(__file__).resolve().parents[1]
AT = dt.datetime(2026, 3, 17, 7, 12)
LANGUAGES = ["en", "es", "pt"]
SAID = {
    "nothing special": "export the photos first",
    "line breaks": "one\ntwo\r\nthree\n\nfour\u2028five",
    "the sign of a break": "a ↵ b ↵ and \\n",
    "Markdown": "**bold** _slanted_ `code` ~~gone~~ | cell | # no title\n- no bullet\n1. no number [ ] \\ \\\\ \\*",
    "HTML": "<b>hi</b> <!-- all --> &amp; &lt; 1 < 2 > 0 && <br/>",
    "links": "[plan](missing/plan.md) ![photo](x.png) [[wiki]] [a][b] <https://example.org/a> (see (this))",
    "addresses": "see https://example.org/a_b_(c)?x=1&y=2, or HTTP://example.org/*. Not https:// nor https://&",
    "paths": "it is in docs/old/plan.md, `scripts/none.py` and /home/dana/x.txt",
    "a known name": "Lee Moss said yes",
    "emoji and accents": "👍🏽 👨‍👩‍👧 🇧🇷 ñ ção ü 漢字",
    "quotes": "«this» “that” 'one' \"two\" »«",
    "the end of a line": "(done) (2026-03-18, 7:12, on the desk)",
    "a whole answer": "**Answered:** **Cancel.** «yes» (2026-03-18, 7:12, on the desk)",
    "2,000 characters": ("A long *text* with_all_of [this](x) & <that>. " * 50)[:2000],
}


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("text", SAID.values(), ids=SAID.keys())
def test_the_words_of_the_owner_stay_in_one_line_and_come_back(text: str, language: str) -> None:
    for label in ("", "Cancel", f"It *is* {text[:20]}"):
        answer = Answered(at=AT, label=clean_text(label), text=clean_text(text))
        written = write_answer(answer, language)
        assert len(written.splitlines()) == 1 and read_answer(written) == answer
        assert is_answer_line(f"  - {written}") and not is_answer_line(f"- {written}")


@pytest.mark.parametrize("language", LANGUAGES)
def test_any_mix_of_signs_comes_back(language: str) -> None:
    chance = random.Random(7)
    pieces = list("\\`*_[]~|()<>&«»\"'.,:;#-! \n↵é") + ["https://", "http://a.b", "&amp;", "](", " ↵ ", ").", ".**", "\\↵", "x"]
    for _ in range(3000):
        text = clean_text("".join(chance.choices(pieces, k=chance.randint(1, 14))))
        if text:
            answer = Answered(at=AT, label=text if chance.random() < 0.3 else "", text=text)
            assert read_answer(write_answer(answer, language)) == answer, text


def test_the_lines_are_the_documented_ones() -> None:
    at = dt.datetime(2026, 3, 18, 7, 12)
    chosen = Answered(at=at, label="Cancel", text="export the photos")
    assert [write_answer(chosen, language) for language in LANGUAGES] == [
        "**Answered:** **Cancel.** «export the photos» (2026-03-18, 07:12, on the desk)",
        "**Respondido:** **Cancel.** «export the photos» (18/03/2026, 7:12, en la pantalla)",
        "**Respondido:** **Cancel.** «export the photos» (18/03/2026, 7h12, na tela)",
    ]
    later = Answered(at=at.replace(hour=10, minute=0), label=LEAVE_UNTIL["pt"], day=dt.date(2026, 3, 20), time=dt.time(9))
    written = write_answer(later, "pt")
    assert written == "**Respondido:** **Deixar para.** 20/03/2026 9h (18/03/2026, 10h, na tela)"
    assert read_answer(written) == later and later.leaves_until and not chosen.leaves_until


def test_nothing_hidden_enters_a_line() -> None:
    assert clean_text(" a\u202eb\u200f\x00\x1b[31m\td\ud800 e\u0301 ") == "ab[31m d é"
    with pytest.raises(ValueError, match="needs a name or a text"):
        write_answer(Answered(at=AT, text=" \u200e\n"), "en")


@pytest.mark.parametrize("line_", [
    "**Answered:** yes (2026-03-18, 7:12, on the desk)",  # the words are not between their marks
    "**Answered:** «yes» (2026-03-18, 7:12)",
    "**Answered:** «yes» (2026-03-18, 7:12, na tela)",
    "**Answered:** «yes» (18/03/2026, 7:12, on the desk)",
    "**Answered:** «yes» (2026-02-30, 7:12, on the desk)",
    "**Answered:** «yes» (2026-03-18, 27:12, on the desk)",
    "**Answered:** «[plan](plan.md)» (2026-03-18, 7:12, on the desk)",
    "**Answered:** «a & b» (2026-03-18, 7:12, on the desk)",
    "**Answered:** «yes»  (2026-03-18, 7:12, on the desk)",
    "**Answered:** «yes» (2026-03-18, 7:12, on the desk) and more",
    "**Answered:** (2026-03-18, 7:12, on the desk)",
    "**Handled:** I found it. (2026-03-18, 7:12)",
])
def test_a_line_that_the_writer_would_not_write_is_not_an_answer(line_: str) -> None:
    assert read_answer(line_) is None and not is_answer_line(f"  - {line_}")


def test_a_change_to_the_answers_leaves_every_other_line_in_its_place() -> None:
    answer = "  - " + write_answer(Answered(at=AT, text="see docs/old/plan.md"), "en")
    page = f"- one\n{answer}\r\n  - **Answered:** by phone\n  - two\n{answer}\n"
    changed = replace_answers(page, lambda found: found.text.upper())
    assert changed == "- one\nSEE DOCS/OLD/PLAN.MD\n  - **Answered:** by phone\n  - two\nSEE DOCS/OLD/PLAN.MD\n"
    assert not [found for found in changed.split("\n") if is_answer_line(found)]


def test_the_name_that_puts_an_item_off_is_the_same_on_the_screen() -> None:
    strings = (ROOT / "apps/wiki-desk/strings.js").read_text(encoding="utf-8")
    assert f'"a_later":{json.dumps(list(LEAVE_UNTIL.values()), ensure_ascii=False, separators=(",", ":"))}' in strings


# --- when an item returns -----------------------------------------------------


@pytest.mark.parametrize(("chosen", "handled", "deadlines", "back"), [
    ("2026-03-25", False, [], "2026-03-25"),
    ("2026-03-25", True, ["2026-03-20"], "2026-03-25"),  # the day that was chosen counts, even after the deadline
    (None, False, ["2026-03-20"], "2026-03-20"),
    (None, False, ["2026-03-10", "2026-03-20"], "2026-03-20"),
    (None, False, ["2026-03-17"], "2026-03-18"),  # already due when it was answered
    (None, False, ["2026-03-10"], "2026-03-18"),
    ("2026-03-17", False, ["2026-03-20"], "2026-03-20"),  # a day that is not ahead is no day
    (None, False, [], None),
    (None, True, ["2026-03-20"], "2026-03-17"),
    (None, True, [], "2026-03-17"),
])
def test_the_day_an_answered_item_is_back(chosen, handled, deadlines, back) -> None:
    day = dt.date.fromisoformat
    answer = Answered(at=AT, label="Cancel", day=day(chosen) if chosen else None)
    assert back_on(answer, handled, map(day, deadlines)) == (day(back) if back else None)
