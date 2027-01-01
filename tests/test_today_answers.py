"""The answers of the owner in a list: how a line is written and read back, and when an item returns."""

from __future__ import annotations

import datetime as dt
import json
import random
import re
from pathlib import Path

import pytest

from test_today import NOW, Wiki, by_code, codes, line, problems, run
from wiki_core.today_answers import (
    ANSWER_WORDS, LEAVE_UNTIL, Answered, back_on, clean_text, is_answer_line, item_mark, read_answer, replace_answers,
    write_answer,
)
from wiki_core.today_text import render_all, render_answers, render_check, render_item, render_list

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


@pytest.fixture
def wiki(tmp_path: Path) -> Wiki:
    return Wiki(tmp_path)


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


def test_the_signs_of_a_text_are_written_as_documented() -> None:
    text = "[a](b.md) f(x) *b* _c_ `d` ~e~ | \\ & <i>\ntyped ↵, see https://example.org/a_b?c=1&d=2."
    assert write_answer(Answered(at=AT, text=text), "en") == (
        r"**Answered:** «\[a\]\(b.md) f(x) \*b\* \_c\_ \`d\` \~e\~ \| \\ &amp; &lt;i&gt; ↵ typed \↵, "
        "see <https://example.org/a_b?c=1&d=2>.» (2026-03-17, 07:12, on the desk)"
    )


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
    # To leave it until the same day is to leave it where it is. Without a day there is something to understand.
    same = Answered(at=AT, label="Leave until", day=AT.date())
    assert back_on(same, False, []) == AT.date() and same.leaves_until
    assert not Answered(at=AT, label="Leave until", text="after the trip").leaves_until


def said(text: str = "", label: str = "", day: str = "", at: dt.datetime = AT, language: str = "en") -> str:
    """One answer as a line of a list."""
    chosen = dt.date.fromisoformat(day) if day else None
    return "  - " + write_answer(Answered(at=at, label=label, day=chosen, text=text), language)


HANDLED = "  - **Handled:** I found the [receipt](receipts/hose.md). (2026-03-17, 9:40, [mail](https://example.org/mail))"


def test_an_answered_item_leaves_the_front_and_returns(wiki: Wiki) -> None:
    wiki.requests(
        line("Paint", "paint", "2026-03-20"), said("white", "Buy"),
        line("Violin", "violin"), said("sell it"),
        line("Hose", "hose"), said("I did it"), HANDLED,
        line("Lamp", "lamp", "2026-03-19"), said(label="Leave until", day="2026-03-25"),
        line("Rug", "rug", "2026-03-17"), said("yes"),
        line("Bed", "bed"), said("yes"), HANDLED, said("no, the other one", at=dt.datetime(2026, 3, 18, 6, 0)),
    )
    payload = wiki.today()
    assert problems(payload) == []
    items = by_code(payload)
    assert {code: (item["comes_back"], item["after_due"]) for code, item in items.items()} == {
        "paint": ("2026-03-20", False), "violin": (None, False), "hose": (None, False),
        "lamp": ("2026-03-25", True), "rug": (None, False), "bed": (None, False),
    }
    # Yesterday was the deadline of the rug, so its answer put it off for one day.
    assert codes(payload)[:2] == ["rug", "hose"] == payload["front"]
    assert payload["answered"] == ["lamp", "paint", "bed", "violin"]
    assert payload["to_handle"] == ["rug", "paint", "bed", "violin"]
    counts = payload["counts"]
    assert (counts["open"], counts["answered"], counts["to_handle"]) == (2, 4, 4)
    assert [row["pending"] for row in items["bed"]["history"]] == [False, False, True]

    def front(day: int) -> set[str]:
        return set(wiki.today(dt.datetime(2026, 3, day, 7, 0))["front"])

    assert front(19) == {"rug", "hose"}
    assert front(20) == {"rug", "hose", "paint"}
    assert front(25) == {"rug", "hose", "paint", "lamp"}


def test_to_put_an_item_off_waits_for_nobody(wiki: Wiki) -> None:
    later = said(label="Leave until", day="2026-03-25")
    wiki.requests(line("Lamp", "lamp"), later, said("sell it"), line("Rug", "rug"), said("sell it"), later)
    items = by_code(wiki.today())
    # The last word counts: what was said before the owner put it off is not done meanwhile.
    assert [row["pending"] for row in items["lamp"]["history"]] == [False, True]
    assert [row["pending"] for row in items["rug"]["history"]] == [False, False]


def test_the_history_has_every_fact_in_the_order_it_came(wiki: Wiki) -> None:
    wiki.requests(
        line("Hose", "hose", "2026-03-20", "It leaks."), said("a & b\n[c](d.md)", "Mend it", "2026-03-19"), HANDLED,
        "  - **Question:** Which tap?", "  - **Why now:** It leaks more.", "  - **Answers:**", "    - **Mend it.** I call.",
    )
    item = wiki.today()["items"][0]
    assert item["history"] == [
        {"kind": "answered", "label": "Mend it", "day": "2026-03-19", "time": None, "text": "a & b\n[c](d.md)",
         "at": "2026-03-17T07:12", "links": [], "pending": False},
        {"kind": "handled", "label": "", "day": None, "time": None, "text": "I found the receipt.", "at": "2026-03-17T09:40",
         "links": [{"label": "receipt", "url": "https://github.com/example/wiki/blob/main/memories/home/receipts/hose.md"},
                   {"label": "mail", "url": "https://example.org/mail"}], "pending": False},
    ]
    # The lines are neither the text of the item nor its card.
    assert (item["question"], item["why"], item["text"]) == ("Which tap?", "It leaks more.", "It leaks.")
    assert item["links"] == [] and [answer["label"] for answer in item["answers"]] == ["Mend it"]


def test_what_was_done_about_an_answer_is_dated_from_the_answer(tmp_path: Path) -> None:
    """Neither line changes the day of the page, which may be far behind them."""
    wiki = Wiki(tmp_path, "pt")
    given = said(label="Cancelar", at=dt.datetime(2027, 1, 5, 9, 10), language="pt")
    done = [f"  - **Tratado:** Feito. ({day})" for day in ("06/01, 9h40", "04/01", "03/03", "20/12/2026", "10/12", "10/10")]
    wiki.requests("- **Aula.** `aula`, desde 2026-12-01", done[0], given, *done, updated_at="2026-12-20")
    [item] = wiki.today(dt.datetime(2027, 3, 7, 9))["items"]
    assert [row["at"] for row in item["history"]] == [
        "2026-01-06T09:40", "2027-01-05T09:10", "2027-01-06T09:40", "2027-01-04", "2027-03-03", "2026-12-20", "2026-12-10", "2026-10-10"]


def test_what_was_done_long_after_an_answer_is_of_the_day_that_the_page_reached(tmp_path: Path) -> None:
    wiki = Wiki(tmp_path, "pt")
    given = said(label="Cancelar", at=dt.datetime(2026, 5, 10, 9, 10), language="pt")
    wiki.requests("- **Aula.** `aula`, desde 2026-05-01", given, "  - **Tratado:** Feito. (10/12)", updated_at="2026-12-10")
    [item] = wiki.today(dt.datetime(2026, 12, 11, 9))["items"]
    assert item["history"][-1]["at"] == "2026-12-10"


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_language_reads_its_own_lines(tmp_path: Path, language: str) -> None:
    wiki = Wiki(tmp_path, language)
    since = "since 2026-03-10" if language == "en" else "desde 10/03/2026"
    handled = ANSWER_WORDS[language][1]
    wiki.requests(
        f"- **Violin.** `violin`, {since}", said("yes", language=language),
        f"- **Hose.** `hose`, {since}", said("yes", language=language), f"  - **{handled}:** ok",
        f"- **Rug.** `rug`, {since}", said(label=LEAVE_UNTIL[language], day="2026-03-19", language=language),
    )
    payload = wiki.today()
    assert problems(payload) == []
    assert (payload["front"], payload["answered"], payload["to_handle"]) == (["hose"], ["rug", "violin"], ["violin"])


def test_a_line_that_cannot_be_read_is_an_error_and_the_item_stays(wiki: Wiki) -> None:
    wiki.requests(line("Violin", "violin"), "  - **Answered:** by phone, yes", "  - **Handled:**")
    wiki.action("asked", "## Card\n\n- **Question:** Go?\n- **Answered:** yes\n")
    payload = wiki.today()
    assert problems(payload) == [("unparsed_card", "asked.md"), ("unparsed_answer", "requests.md"), ("unparsed_answer", "requests.md")]
    assert set(payload["front"]) == {"violin", "action-asked"} and "by phone, yes" in by_code(payload)["violin"]["text"]
    text, passed = render_check(payload)
    assert not passed and "requests.md:8: this line should be an answer or how it was handled" in text


def test_an_answer_that_nobody_handles_is_reported_after_two_days(wiki: Wiki) -> None:
    old = dt.datetime(2026, 3, 16, 23, 0)
    wiki.requests(
        line("Violin", "violin"), said("yes", at=old), said("and today", at=AT),
        line("Hose", "hose"), said("yes", at=old), HANDLED,
        line("Rug", "rug"), said(label="Leave until", day="2026-04-20", at=old),
    )
    assert problems(wiki.today()) == []
    payload = wiki.today(dt.datetime(2026, 3, 19, 7, 0))
    assert problems(payload) == [("unhandled_answer", "requests.md")] and payload["warnings"][0]["line"] == 8
    text, passed = render_check(payload)
    assert passed and "the owner answered more than two days ago, and no agent has handled it: Violin" in text


def test_an_answer_does_not_make_the_page_newer(wiki: Wiki) -> None:
    wiki.requests(line("Violin", "violin", "", "It is out of tune."), said("sell it"), HANDLED, updated_at="2026-03-10")
    payload = wiki.today()
    assert payload["content"]["oldest_list"] == "2026-03-10" and payload["items"][0]["written_at"] == "2026-03-10"


# --- the mark of an item ------------------------------------------------------


def test_the_mark_changes_with_what_is_asked_and_not_with_its_place(wiki: Wiki) -> None:
    def mark(*card: str, title: str = "Paint", code: str = "paint", when: str = "2026-03-20", more: str = "[Verify](plan.md) ·",
             above: tuple[str, ...] = (), updated_at: str = "2026-03-18") -> str:
        wiki.requests(*above, line(title, code, when, more), *card, updated_at=updated_at)
        return by_code(wiki.today())[code]["mark"]

    question, checked = "  - **Question:** White or green?", "  - **Already checked:** two walls (2026-03-17, [photo](a.png))"
    first = mark(question, checked)
    content, lines = first.split("-")
    assert re.fullmatch(r"[0-9a-f]{16}", content) and lines == item_mark("", []).split("-")[1]
    # What was checked, where to look and where the item is in the page say nothing new to answer.
    assert mark(question) == first == mark(question, "  - **Already checked:** three walls")
    assert mark(question, more="[Verify](other.md) · [Resolve](https://example.org/x) ·") == first
    assert mark(question, above=("## This week", line("Violin", "violin")), updated_at="2026-03-17") == first
    for other in (
        mark("  - **Question:** White or blue?"), mark(question, title="Paint it"), mark(question, when="2026-03-21"),
        mark(question, when=""), mark(question, more="Two rooms."), mark(question, "  - **I would:** white"),
        mark(question, when="2026-03-20 (Lisbon time)"), mark(question, when="2026-03-20 (inference)"),
        mark(question, "  - **Answers:**", "    - **White.** I buy it."),
    ):
        assert other.split("-")[0] != content
    # A recorded line changes only the second part, so whoever wrote it can leave it out.
    answered = mark(said("white"), question)
    assert answered == item_mark("", [said("white")[4:]]).replace(item_mark("", []).split("-")[0], content)
    assert mark(said("green"), question) != answered


# --- what is written ----------------------------------------------------------


def answers_wiki(wiki: Wiki) -> dict:
    wiki.requests(
        line("Plan", "plan", "2026-03-20", "[Verify](https://example.org/plan) ·"), said("export the [photos]", "Cancel"),
        "  - **Question:** Keep the plan?", "  - **Why now:** It renews.", "  - **I would:** cancel",
        "  - **Answers:**", "    - **Cancel.** I export the files and cancel.", "    - **Keep.** Nothing changes.",
        line("Violin", "violin"), said("sell it"),
        line("Lamp", "lamp", "2026-03-18"), said(label="Leave until", day="2026-03-25"),
        line("Hose", "hose"), said("I did it"), HANDLED,
    )
    return wiki.today()


def test_what_waits_for_an_agent(wiki: Wiki) -> None:
    text = render_answers(answers_wiki(wiki))
    assert text.startswith("**This does not authorize paying, sending, deleting or publishing.** 2 answered items are waiting")
    assert "1. **Plan** · Friday, March 20" in text and "Keep the plan?" in text
    assert "**Answered:** Cancel. «export the \\[photos\\]» (yesterday, 07:12)" in text
    # The card may be another one by now, so what it says is not called what the owner accepted.
    assert "**The card says now:** I export the files and cancel." in text and "agreed" not in text
    assert "`plan`" in text and "2. **Violin**" in text and "Lamp" not in text and "Hose" not in text
    assert text.endswith("`- **Handled:** what was done. (2026-03-18, 07:00, [proof](…))`\n")
    wiki.requests(line("Violin", "violin"))
    assert render_answers(wiki.today()) == (
        "**This does not authorize paying, sending, deleting or publishing.** No answer is waiting for an agent.\n"
    )


def test_the_other_lists_say_what_was_answered(wiki: Wiki) -> None:
    payload = answers_wiki(wiki)
    text = render_list(payload)
    assert "Set aside: 3 answered." in text and "Answered, and waiting for an agent: `plan`, `violin`." in text
    assert "Snoozed, but already due: `lamp`." in text
    # An item that is back shows the last thing that happened.
    assert "**Hose**" in text and "**Handled:** I found the receipt. (yesterday, 09:40, [receipt](" in text
    text = render_all(payload)
    assert "### Answered (3)" in text and "comes back Wednesday, March 25, after its date" in text
    assert "answered, not handled yet · comes back when an agent handles it" in text
    text = render_item(payload, "plan")
    assert text.index("**Answered:** Cancel.") < text.index("**Why now:**") and "comes back Friday, March 20" in text


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_answers_in_every_language(tmp_path: Path, language: str) -> None:
    wiki = Wiki(tmp_path, language)
    since = "since 2026-03-10" if language == "en" else "desde 10/03/2026"
    wiki.requests(f"- **Violin.** `violin`, {since}", said("yes", language=language))
    text = render_answers(wiki.today())
    assert text.startswith({"en": "**This does not", "es": "**No autoriza", "pt": "**Não autoriza"}[language])
    word, handled, _place = ANSWER_WORDS[language]
    assert f"**{word}:** «yes»" in text and f"`- **{handled}:** " in text
    assert not re.search(r"\{\w*\}", text)
    # The line that is proposed can be read once its text is written.
    proposed = text.rsplit("`", 2)[1].replace("(…)", "(https://example.org/proof)")
    wiki.requests(f"- **Violin.** `violin`, {since}", said("yes", language=language), f"  {proposed}")
    done = wiki.today()
    assert problems(done) == [] and done["to_handle"] == [] and done["items"][0]["history"][1]["at"] == "2026-03-18T07:00"


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_answer_that_could_not_be_read_is_not_left_out_in_silence(tmp_path: Path, language: str) -> None:
    wiki = Wiki(tmp_path, language)
    since = "since 2026-03-10" if language == "en" else "desde 10/03/2026"
    broken = said("yes", language=language).replace("7", "007", 1)
    wiki.requests(f"- **Violin.** `violin`, {since}", broken)
    payload = wiki.today()
    assert problems(payload) == [("unparsed_answer", "requests.md")]
    said_so = {
        "en": "1 line could not be read and may be missing here.", "es": "1 línea no se pudo leer y puede faltar aquí.",
        "pt": "1 linha não pôde ser lida e pode faltar aqui.",
    }[language]
    assert f"{said_so} `memories/home/requests.md:8`" in render_answers(payload)
    assert said_so in render_list(payload) and "requests.md:8" not in render_list(payload)


def test_a_list_that_is_not_there_is_said_with_the_answers(wiki: Wiki) -> None:
    text = render_answers(wiki.today())
    assert "No answer is waiting for an agent. 1 line could not be read" in text and "`memories/home/requests.md:1`" in text
    wiki.requests(line("Violin", "violin"), said("sell it"), "```", line("Hose", "hose"), said("yes"))
    text = render_answers(wiki.today())
    assert "1 answered item is waiting" in text and "Part of a list could not be read" in text and "requests.md:9`" in text


def test_the_command_lists_the_answers(wiki: Wiki, capsys: pytest.CaptureFixture[str]) -> None:
    answers_wiki(wiki)
    code, out, _err = run(wiki, capsys, "--answers")
    assert code == 0 and out.startswith("**This does not authorize") and "`violin`" in out
    assert NOW.date().isoformat() in out
