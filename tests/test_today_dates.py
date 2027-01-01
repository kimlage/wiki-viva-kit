"""Dates of a request list: read from the page and written for the day of the run."""

from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

import pytest

from wiki_core.today_dates import (
    MONTHS, Moment, UnreadableDate, ages, day_label, end_of_week, long_day_label, moment_label, only_when,
    opening_day, read_deadline, read_field, sign_of_a_date,
)

WEDNESDAY = dt.date(2026, 3, 18)
BOGOTA = ZoneInfo("America/Bogota")  # UTC-5 all year


def read(text: str, language: str, page_date: dt.date = WEDNESDAY, **extra):
    return read_deadline(text, language=language, page_date=page_date, zone=BOGOTA, **extra)


@pytest.mark.parametrize(
    ("language", "text", "moments"),
    [
        ("en", "Wednesday, 2026-03-18, 17:40", ["2026-03-18T17:40"]),
        ("en", "Friday, March 20", ["2026-03-20"]),
        ("en", "March 20th, 2026, 6 p.m.", ["2026-03-20T18:00"]),
        ("en", "Fri, 20 Mar, 9:20 am", ["2026-03-20T09:20"]),
        ("en", "by April 2 at 12 a.m.", ["2026-04-02T00:00"]),
        ("es", "Miércoles, 18/03, 17:40", ["2026-03-18T17:40"]),
        ("es", "Viernes 20 de marzo de 2026, a las 9:00", ["2026-03-20T09:00"]),
        ("es", "Antes del viernes, 20/03/26, a las 18 h", ["2026-03-20T18:00"]),
        ("es", "Jueves, 2 de abril, 9:20 p. m.", ["2026-04-02T21:20"]),
        ("pt", "Quarta-feira, 18/03, 17h40", ["2026-03-18T17:40"]),
        ("pt", "Sexta, 20 de março, às 9h", ["2026-03-20T09:00"]),
        ("pt", "até sexta-feira, 20/03/2026", ["2026-03-20"]),
        ("pt", "1º de abril, 14:30", ["2026-04-01T14:30"]),
        ("pt", "1º/04", ["2026-04-01"]), ("pt", "Quarta-feira, 1º/04/2026, 9h", ["2026-04-01T09:00"]),
        ("es", "1.º de abril", ["2026-04-01"]), ("es", "1er de abril", ["2026-04-01"]), ("es", "1ro de abril", ["2026-04-01"]),
        # ISO days and full names are read in any page.
        ("pt", "2026-03-20, 8h", ["2026-03-20T08:00"]),
        # The name of the month leaves no doubt, whatever is before it.
        ("pt", "18/mar", ["2026-03-18"]), ("en", "20-Mar-2026, 9:20", ["2026-03-20T09:20"]),
        ("es", "18 de setiembre", ["2026-09-18"]),
        # In the morning, and not tomorrow
        ("es", "Hoy, 9:00 de la mañana", ["2026-03-18T09:00"]), ("es", "Mañana a las 9:00 de la mañana", ["2026-03-19T09:00"]),
        ("es", "Hoy por la mañana", ["2026-03-18"]), ("es", "20 de marzo, 10 h de la mañana", ["2026-03-20T10:00"]),
        ("en", "miércoles, 2026-03-18", ["2026-03-18"]),
    ],
)
def test_reads_days_and_hours_as_people_write_them(language: str, text: str, moments: list[str]) -> None:
    found = read(text, language)
    assert found is not None
    assert [moment.iso() for moment in found.moments] == moments
    assert (found.opens, found.approximate, found.wrong_weekday, found.unreadable) == (None, False, False, False)
    assert found.raw == text


@pytest.mark.parametrize(
    ("today", "tomorrow", "week", "language"),
    [
        ("Today", "Tomorrow", "This week", "en"),
        ("Hoy", "Mañana", "Esta semana", "es"),
        ("Hoje", "Amanhã", "Esta semana", "pt"),
    ],
)
def test_relative_words_count_from_the_page_and_not_from_the_run(today, tomorrow, week, language) -> None:
    assert read(today, language).moments == (Moment(WEDNESDAY),)
    assert read(f"{tomorrow}, 9:20", language).moments == (Moment(dt.date(2026, 3, 19), dt.time(9, 20)),)
    both = read(f"{today} {'and' if language == 'en' else 'y' if language == 'es' else 'e'} {tomorrow.lower()}", language)
    assert [moment.iso() for moment in both.moments] == ["2026-03-18", "2026-03-19"] and both.opens is None
    this_week = read(week, language)
    assert this_week.moments == (Moment(dt.date(2026, 3, 20)),)
    assert this_week.approximate
    # A written day wins over the word next to it, which ages with the page.
    assert read(f"{today}, 2026-03-17", language).moments == (Moment(dt.date(2026, 3, 17)),)


def test_end_of_week_is_the_next_friday() -> None:
    assert end_of_week(dt.date(2026, 3, 20)) == dt.date(2026, 3, 20)
    assert end_of_week(dt.date(2026, 3, 21)) == dt.date(2026, 3, 27)


@pytest.mark.parametrize(
    ("language", "guess", "to_confirm"),
    [
        ("en", "Friday, March 20 (inferred)", "Deadline to be confirmed"),
        ("es", "Viernes, 20/03 (inferencia)", "Fecha por confirmar"),
        ("pt", "Sexta-feira, 20/03 (inferência)", "Data-limite a confirmar"),
    ],
)
def test_guesses_and_missing_dates_are_marked(language: str, guess: str, to_confirm: str) -> None:
    guessed = read(guess, language)
    assert guessed.approximate and guessed.moments == (Moment(dt.date(2026, 3, 20)),)
    missing = read(to_confirm, language)
    assert missing.moments == () and missing.raw == to_confirm and not missing.unreadable


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The review is tomorrow.", True), ("It expires next week", True), ("Hoy no se puede.", True),
        ("Vence mañana, a las 9", True), ("A reunião de amanhã", True), ("Chega na semana que vem", True),
        ("It expires on March 20.", False), ("A las 9 de la mañana", False), ("O amanhecer", False), ("", False),
    ],
)
def test_words_that_are_true_only_on_the_day_they_were_written(text: str, expected: bool) -> None:
    assert ages(text) is expected


@pytest.mark.parametrize(
    ("language", "text", "approximate", "note"),
    [
        ("en", "2026-03-20 (estimate)", True, ""),
        ("en", "2026-03-20, 15:00 (Lisbon time)", False, "Lisbon time"),
        ("es", "20/03 (estimación)", True, ""),
        ("es", "20/03, 15:00 (hora de Lisboa) (por confirmar)", True, "hora de Lisboa"),
        ("pt", "20/03 (estimativa)", True, ""),
        ("pt", "De 16/03 a 20/03 (segundo turno)", False, "segundo turno"),
    ],
)
def test_a_note_beside_the_date_is_a_mark_or_is_kept(language: str, text: str, approximate: bool, note: str) -> None:
    found = read(text, language)
    assert (found.moments[0].date, found.approximate, found.note) == (dt.date(2026, 3, 20), approximate, note)


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "From Monday, March 30, to Friday, April 10"),
        ("en", "Between 2026-03-30 and 2026-04-10"),
        ("en", "2026-03-30 – 2026-04-10"),
        ("es", "Del lunes, 30/03, al viernes, 10/04"),
        ("es", "Entre el lunes, 30/03, y el viernes, 10/04"),
        ("pt", "De segunda-feira, 30/03, a sexta-feira, 10/04"),
        ("pt", "De 30/03 até 10/04"),
    ],
)
def test_a_range_opens_on_a_day_and_is_due_on_the_other(language: str, text: str) -> None:
    found = read(text, language)
    assert found.opens == dt.date(2026, 3, 30)
    assert found.moments == (Moment(dt.date(2026, 4, 10)),)


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "Tuesday, March 24, 10:15, and Thursday, March 26, 19:00"),
        ("es", "Martes, 24/03, 10:15, y jueves, 26/03, a las 19:00"),
        ("pt", "Terça-feira, 24/03, 10h15, e quinta-feira, 26/03, 19h"),
    ],
)
def test_the_first_of_two_dates_still_ahead_counts(language: str, text: str) -> None:
    found = read(text, language)
    first, second = found.moments
    assert (first.iso(), second.iso()) == ("2026-03-24T10:15", "2026-03-26T19:00")
    assert found.current(dt.datetime(2026, 3, 24, 10, 14)) == first
    assert found.current(dt.datetime(2026, 3, 24, 10, 16)) == second
    assert found.current(dt.datetime(2026, 4, 1)) == second


@pytest.mark.parametrize(
    ("page_date", "expected", "en", "es", "pt"),
    [
        # The year turns between the page and the date.
        ("2026-12-22", "2027-01-01", "Friday, January 1", "Viernes, 01/01", "Sexta-feira, 01/01"),
        ("2026-12-22", "2026-12-31", "December 31", "Jueves, 31/12", "Quinta-feira, 31/12"),
        ("2026-12-22", "2027-02-09", "February 9", "9 de febrero", "09/02"),
        ("2027-01-05", "2026-12-30", "December 30", "30/12", "30/12"),
        # Up to sixty days back it is an overdue date of this year.
        ("2026-12-22", "2026-10-23", "October 23", "23/10", "23/10"),
        ("2026-12-22", "2027-10-22", "October 22", "22/10", "22/10"),
        ("2027-12-22", "2028-02-29", "February 29", "29/02", "29/02"),
        # A written year is never changed.
        ("2026-12-22", "2026-01-01", "January 1, 2026", "01/01/2026", "01/01/2026"),
    ],
)
def test_a_day_without_a_year_takes_the_one_near_the_page(page_date: str, expected: str, en: str, es: str, pt: str) -> None:
    for language, text in (("en", en), ("es", es), ("pt", pt)):
        found = read(text, language, dt.date.fromisoformat(page_date))
        assert [moment.iso() for moment in found.moments] == [expected], text


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "From Monday, December 28, to Friday, January 8"),
        ("es", "Del lunes, 28/12, al viernes, 08/01"),
        ("pt", "De segunda-feira, 28/12, a sexta-feira, 08/01"),
    ],
)
def test_a_range_may_cross_the_year(language: str, text: str) -> None:
    found = read(text, language, dt.date(2026, 12, 22))
    assert (found.opens, found.moments) == (dt.date(2026, 12, 28), (Moment(dt.date(2027, 1, 8)),))


YEAR_END = dt.date(2027, 12, 20)  # a Monday


@pytest.mark.parametrize("end", [YEAR_END, dt.date(2027, 12, 21), dt.date(2028, 1, 9)], ids=["today", "tomorrow", "next-year"])
@pytest.mark.parametrize("ago", [61, 90, 200])
@pytest.mark.parametrize("language", ["en", "es", "pt"])
def test_a_range_that_began_long_ago_keeps_its_end(language: str, ago: int, end: dt.date) -> None:
    start = YEAR_END - dt.timedelta(days=ago)
    said = {
        "en": "From {0} {1.day} to {2} {3.day}", "es": "Del {1.day} de {0} al {3.day} de {2}", "pt": "De {1:%d/%m} a {3:%d/%m}",
    }[language].format(MONTHS[language][start.month - 1], start, MONTHS[language][end.month - 1], end)
    for opened in (None, start):
        found = read(said, language, YEAR_END, opened=opened)
        assert (found.opens, found.moments, found.doubtful_year) == (start, (Moment(end),), False), said


def test_the_year_of_one_date_gives_the_year_of_the_other() -> None:
    def days(text: str) -> tuple:
        found = read(text, "pt", YEAR_END)
        return found.opens, *(moment.date for moment in found.moments)

    assert days("De 01/10/2027 a 05/01") == (dt.date(2027, 10, 1), dt.date(2028, 1, 5))
    assert days("De 01/10 a 05/01/2028") == (dt.date(2027, 10, 1), dt.date(2028, 1, 5))
    assert days("De 05/01/2027 a 10/02") == (dt.date(2027, 1, 5), dt.date(2027, 2, 10))
    # Two days are read in the order they were written, and the first one may be long gone.
    assert days("01/10, 9h, e 22/12, 9h") == (None, dt.date(2027, 10, 1), dt.date(2027, 12, 22))
    assert days("22/12 e 15/07") == (None, dt.date(2027, 12, 22), dt.date(2028, 7, 15))


@pytest.mark.parametrize(
    ("text", "opened", "expected", "doubtful"),
    [
        # October 7, 2027 is a Thursday, and in 2028 it is a Saturday.
        ("Quinta-feira, 07/10", None, "2027-10-07", False),
        ("Quinta-feira, 07/10", "2027-10-01", "2027-10-07", False),
        ("Sábado, 07/10", None, "2028-10-07", False),
        ("Sábado, 07/10", "2027-10-01", "2028-10-07", True),
        ("De quinta-feira, 07/10, a 15/10", None, "2027-10-15", False),
        # Nothing is due before the day it was asked for.
        ("07/10", "2027-10-01", "2027-10-07", False),
        ("07/10", "2027-10-07", "2027-10-07", False),
        ("07/10", "2027-10-08", "2028-10-07", False),
        ("07/10", None, "2028-10-07", True),
        ("20/04", None, "2028-04-20", False),
        ("20/04", "2027-03-01", "2028-04-20", True),
        # Near the page, a wrong weekday is a mistake and not another year.
        ("Domingo, 09/01", "2027-01-02", "2028-01-09", False),
        ("Sábado, 09/01", "2027-01-02", "2028-01-09", False),
    ],
)
def test_a_deadline_long_past_is_overdue_and_not_a_year_away(
    text: str, opened: str | None, expected: str, doubtful: bool
) -> None:
    found = read(text, "pt", YEAR_END, opened=dt.date.fromisoformat(opened) if opened else None)
    assert (found.moments[-1].iso(), found.doubtful_year) == (expected, doubtful)


@pytest.mark.parametrize(
    ("page_date", "text", "opened", "expected", "doubtful"),
    [
        # Who writes February 29 in a year without one means the end of that February, and not years later.
        ("2027-01-20", "29/02", None, "2028-02-29", True),
        ("2027-01-20", "29/02", "2027-01-10", "2028-02-29", True),
        ("2027-03-10", "29/02", "2027-02-01", "2028-02-29", True),
        ("2028-05-10", "29/02", None, "2032-02-29", True),
        ("2028-05-10", "29/02", "2028-02-10", "2028-02-29", False),
        ("2027-01-20", "Terça-feira, 29/02", None, "2028-02-29", False),
        ("2027-01-20", "29/02/2028", None, "2028-02-29", False),
    ],
)
def test_a_leap_day_that_is_years_ahead_is_to_be_checked(
    page_date: str, text: str, opened: str | None, expected: str, doubtful: bool
) -> None:
    found = read(text, "pt", dt.date.fromisoformat(page_date), opened=dt.date.fromisoformat(opened) if opened else None)
    assert (found.moments[-1].iso(), found.doubtful_year) == (expected, doubtful)


@pytest.mark.parametrize(
    ("language", "text", "only", "sign"),
    [
        ("en", "Due tonight", True, "tonight"), ("en", "Today", True, "Today"), ("en", "March 20", True, "March 20"),
        ("en", "Pay by Friday", False, "Friday"), ("en", "Pay the bill of March 2", False, ""),
        ("en", "Pay by March 2", False, "March 2"), ("en", "Kitchen", False, ""), ("en", "Version 2.10", False, ""),
        ("en", "Two tins of 3/4", False, ""), ("en", "Support 24/7", False, ""), ("en", "Friday review", False, ""),
        ("es", "Pasado mañana", True, "Pasado mañana"), ("es", "20.03", True, ""), ("es", "Hoy a mediodía", True, "Hoy"),
        ("es", "Correr por la mañana", False, ""), ("es", "Pagar antes del 02/03", False, "02/03"),
        ("pt", "Hoje à noite", True, "Hoje"), ("pt", "Depois de amanhã", True, "Depois de amanhã"),
        ("pt", "Vence hoje", True, "hoje"), ("pt", "Recibo de 02/03", False, ""), ("pt", "Recibo de 20/04/2025", False, ""), ("pt", "31/11", True, "31/11"),
        ("pt", "1º/04", True, "1º/04"), ("pt", "Pagar até 1º/03", False, "1º/03"), ("pt", "Recibo de 1º/03", False, ""),
        ("pt", "Reunião de sexta-feira", False, ""), ("pt", "Pagar até sexta-feira", False, "sexta-feira"),
    ],
)
def test_words_that_say_when_and_are_not_a_deadline(language: str, text: str, only: bool, sign: str) -> None:
    where = {"language": language, "page_date": WEDNESDAY}
    assert (only_when(text, **where), sign_of_a_date(text, **where)) == (only, sign)


@pytest.mark.parametrize(
    ("language", "texts"),
    [
        ("en", ["This Wednesday, 6 pm", "Next Wednesday", "Friday 20", "18-03-2026", "3-18-2026", "03-18", "Yesterday",
                "The 18th", "End of the month"]),
        ("es", ["El próximo viernes", "El viernes que viene", "Miércoles 18", "18, miércoles", "18-03", "Ayer, 9:20", "El 18", "Fin de mes"]),
        ("pt", ["Nesta sexta-feira, 18h", "Próxima sexta", "Sexta que vem", "18-3-2026", "Ontem", "Até dia 18", "Fim do mês"]),
    ],
)
def test_beside_a_title_more_words_say_when(language: str, texts: list[str]) -> None:
    where = {"language": language, "page_date": WEDNESDAY}
    assert [text for text in texts if not only_when(text, **where, title=True)] == []
    # In a note they are about something else.
    assert [text for text in texts if only_when(text, **where)] == []


@pytest.mark.parametrize(
    ("language", "text", "sign"),
    [
        ("en", "Pay by the end of the month", "end of the month"), ("en", "Pay before the 18th", "the 18th"),
        ("es", "Pagar antes del 18-03", "18-03"), ("pt", "Pagar até dia 18", "dia 18"), ("pt", "Pagar até 20.03", "20.03"),
        ("en", "Buy the book before the 1st lesson", ""), ("en", "Read pages 10-12", ""), ("pt", "Fotos de ontem", ""),
    ],
)
def test_a_title_with_a_loose_day_needs_a_word_that_makes_it_a_deadline(language: str, text: str, sign: str) -> None:
    assert sign_of_a_date(text, language=language, page_date=WEDNESDAY) == sign


@pytest.mark.parametrize(
    ("language", "text", "sign"),
    [
        ("en", "Serve until 10-12 people", ""), ("en", "Upgrade before 3.12 ships", ""), ("en", "Save by 10-12%", ""),
        ("es", "Invitar hasta 10-12 personas", ""), ("es", "Subir hasta el 3 piso", ""), ("es", "Leer hasta el 15 capítulo", ""),
        ("es", "Subir hasta el 1.º piso", ""), ("es", "Pagar hasta el 1.º", "el 1.º"), ("pt", "Pagar até dia 1º", "dia 1º"),
        ("pt", "Convidar até 10-12 pessoas", ""), ("pt", "Orçamento até 5-10 mil", ""), ("pt", "Orçamento até 5-10mil", ""),
        ("pt", "Obra até 2.10 metros", ""),
        # At the end, with its year or named as a day, it says when.
        ("pt", "Pagar até 18-03", "18-03"), ("pt", "Pagar até 18-03, sem falta", "18-03"), ("es", "Pagar hasta el 18", "el 18"),
        ("pt", "Pagar até 18-03-2026 o aluguel", "18-03-2026"), ("pt", "Pagar até 20.03.2026 o aluguel", "20.03.2026"),
        ("pt", "Pagar até dia 18 o aluguel", "dia 18"), ("en", "Pay by the end of the month the rent", "end of the month"),
        ("pt", "Convidar até 10-12 pessoas até 18-03", "18-03"),
        # A word that joins, a weekday or an hour after it goes on about the day.
        ("en", "Pay by 03-18 at noon", "03-18"), ("en", "Pay by 03-18 Wednesday", "03-18"), ("es", "Pagar hasta el 18 a las 10:00", "el 18"),
        ("es", "Vence el 20 la factura", "el 20"), ("pt", "Pagar até 18-03 às 10h", "18-03"), ("pt", "Pagar até 18-03 o aluguel", "18-03"),
        # And so may a number that was written in words before it.
        ("en", "Pay the two bills by 03-18", "03-18"), ("es", "Pagar las dos cuentas hasta el 18", "el 18"), ("pt", "Pagar as duas contas até 18-03", "18-03"),
        ("en", "Save by 10-12 %", ""), ("es", "Ahorrar hasta 10-12 €", ""), ("pt", "Orçamento até 10-12 %", ""), ("pt", "Orçamento até 5-10 $", ""),
    ],
)
def test_a_number_that_counts_something_is_not_a_deadline(language: str, text: str, sign: str) -> None:
    assert sign_of_a_date(text, language=language, page_date=WEDNESDAY) == sign


def test_a_text_may_open_with_a_day() -> None:
    def opens(text: str) -> str:
        return opening_day(text, language="pt", page_date=WEDNESDAY)

    assert [opens(text) for text in ("Quarta-feira, 18/03: pagar", "Até 20 de março, pagar", "9h, 20/03, dentista")] == ["ahead"] * 3
    assert [opens(text) for text in ("12/03: pago", "Pagar em 20/03", "Quarta-feira", "3/4 de xícara")] == ["past", "", "", ""]


def test_a_record_is_in_the_past_of_the_page() -> None:
    january = dt.date(2027, 1, 5)
    assert read("20/12", "pt", january, record=True).moments == (Moment(dt.date(2026, 12, 20)),)
    assert read("10/03", "pt", january, record=True).moments == (Moment(dt.date(2026, 3, 10)),)
    # The page date may lag a few days behind its content.
    assert read("08/01", "pt", january, record=True).moments == (Moment(dt.date(2027, 1, 8)),)


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "Kitchen"),
        ("en", "Part 2"),
        ("es", "Casa"),
        ("pt", "Local a confirmar"),
        ("pt", "Vídeos do curso"),
    ],
)
def test_words_that_are_not_a_date_stay_in_the_title(language: str, text: str) -> None:
    assert read(text, language) is None


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "03/04"),  # March in one country and April in another
        ("en", "Friday"),
        ("en", "18:00"),
        ("en", "Today and tomorrow, 9:20"),  # of one of them, or of both
        ("pt", "De hoje a amanhã"),
        ("en", "from March 30"),
        ("en", "February 30"),
        ("en", "2026-13-01"),
        ("en", "around March 20"),
        ("pt", "32/01"),
        ("pt", "sexta-feira"),
        ("pt", "20/03, 25h"),
        ("es", "Viernes, 20/03, quizá"),
        ("pt", "De 10/04/2026 a 30/03/2026"),
    ],
)
def test_a_date_that_cannot_be_read_is_never_guessed(language: str, text: str) -> None:
    with pytest.raises(UnreadableDate):
        read(text, language)


def test_a_wrong_weekday_is_reported_and_the_day_kept() -> None:
    found = read("Friday, 2026-03-18", "en")
    assert found.wrong_weekday and found.moments == (Moment(WEDNESDAY),)


def test_fields_accept_a_day_or_an_instant_in_the_owners_zone() -> None:
    assert read_field(None, BOGOTA) is None
    assert read_field(dt.date(2026, 3, 18), BOGOTA) == Moment(WEDNESDAY)
    assert read_field("2026-03-18", BOGOTA) == Moment(WEDNESDAY)
    late = Moment(WEDNESDAY, dt.time(22, 30))
    assert read_field("2026-03-19T03:30:00Z", BOGOTA) == late
    assert read_field("2026-03-19T00:30:00-03:00", BOGOTA) == late
    assert read_field(dt.datetime(2026, 3, 19, 3, 30, tzinfo=dt.timezone.utc), BOGOTA) == late
    with pytest.raises(UnreadableDate):
        read_field("next week", BOGOTA)


def test_an_iso_instant_in_a_line_moves_to_the_owners_zone() -> None:
    assert read("2026-03-19T03:30:00Z", "en").moments == (Moment(WEDNESDAY, dt.time(22, 30)),)


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", ["yesterday", "today, 17:40", "tomorrow, 09:20", "Thursday, December 24", "Friday, January 1",
                "on Monday, January 4", "Saturday, December 18, 2027"]),
        ("es", ["ayer", "hoy, 17:40", "mañana, 9:20", "jueves, 24/12", "viernes, 01/01",
                "el lunes, 04/01", "sábado, 18/12/2027"]),
        ("pt", ["ontem", "hoje, 17h40", "amanhã, 9h20", "quinta-feira, 24/12", "sexta-feira, 01/01",
                "na segunda-feira, 04/01", "sábado, 18/12/2027"]),
    ],
)
def test_writes_dates_relative_to_the_day_of_the_run(language: str, expected: list[str]) -> None:
    today = dt.date(2026, 12, 22)
    assert [
        moment_label(Moment(dt.date(2026, 12, 21)), today, language),
        moment_label(Moment(today, dt.time(17, 40)), today, language),
        moment_label(Moment(dt.date(2026, 12, 23), dt.time(9, 20)), today, language),
        moment_label(Moment(dt.date(2026, 12, 24)), today, language),
        moment_label(Moment(dt.date(2027, 1, 1)), today, language),
        moment_label(Moment(dt.date(2027, 1, 4)), today, language, form="on"),
        moment_label(Moment(dt.date(2027, 12, 18)), today, language),
    ] == expected


def test_portuguese_and_spanish_articles() -> None:
    today = dt.date(2026, 12, 22)
    assert day_label(dt.date(2026, 12, 27), today, "pt", form="on") == "no domingo, 27/12"
    assert day_label(dt.date(2026, 12, 27), today, "es", form="until") == "el domingo, 27/12"
    assert day_label(today, today, "es", form="until") == "hoy"
    assert day_label(today, today, "pt", relative=False) == "terça-feira, 22/12"


@pytest.mark.parametrize(
    ("language", "expected"),
    [("en", "Wednesday, March 18"), ("es", "Miércoles, 18 de marzo"), ("pt", "Quarta-feira, 18 de março")],
)
def test_the_heading_writes_the_day_in_full(language: str, expected: str) -> None:
    assert long_day_label(WEDNESDAY, language) == expected
