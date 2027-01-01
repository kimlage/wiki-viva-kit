"""Read and write the dates of a request list in English, Spanish and Portuguese.

People write a deadline as an ISO day, a day without a year, ``today``, a range
or two dates. This module turns that text into days, always counted from the day
the page was written, and writes them back relative to the moment of the run.
Text that has a date in it but cannot be read raises :class:`UnreadableDate`:
the caller reports the line instead of guessing.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from dataclasses import dataclass

# A deadline without a year, this near to the day of the page, is that one and no other.
DEADLINE_NEAR_DAYS = 60
# A record (since, checked, closed) is in the past. A few days ahead of the page
# date only means that the page date was not bumped.
RECORD_SLACK_DAYS = 7
# Farther than this, a written day carries its year.
YEAR_SHOWN_AFTER_DAYS = 180

WEEKDAYS: dict[str, tuple[str, ...]] = {
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    "es": ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"),
    "pt": (
        "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira",
        "sábado", "domingo",
    ),
}
MONTHS: dict[str, tuple[str, ...]] = {
    "en": (
        "January", "February", "March", "April", "May", "June", "July", "August",
        "September", "October", "November", "December",
    ),
    "es": (
        "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
        "septiembre", "octubre", "noviembre", "diciembre",
    ),
    "pt": (
        "janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
        "setembro", "outubro", "novembro", "dezembro",
    ),
}
_SHORT_WEEKDAYS: dict[str, tuple[tuple[str, ...], ...]] = {
    "en": (("mon",), ("tue", "tues"), ("wed",), ("thu", "thur", "thurs"), ("fri",), ("sat",), ("sun",)),
    "es": (("lun",), ("mar",), ("mie",), ("jue",), ("vie",), ("sab",), ("dom",)),
    "pt": (("seg",), ("ter",), ("qua",), ("qui",), ("sex",), ("sab",), ("dom",)),
}
# Words that may surround a date without changing it.
_JOINERS = {
    "en": "and at before between by due from on or the through till to until",
    "es": "a al antes de del desde e el en entre hasta la las los o y",
    "pt": "a ao antes as ate da das de do dos e em entre na no o os ou",
}
_ALL_JOINERS = {word for words in _JOINERS.values() for word in words.split()}
_RANGE_WORDS = {"to", "until", "till", "through", "a", "ao", "al", "ate", "hasta"}
_BETWEEN_WORDS = {"between", "entre"}
_OPENING_WORDS = {"from", "desde"}
_RELATIVE = {
    "today": 0, "hoy": 0, "hoje": 0,
    "tomorrow": 1, "manana": 1, "amanha": 1,
    "this week": None, "esta semana": None,
}
_INFERRED = set(
    "approx approximate approximately estimate estimated inference inferred probable probably "
    "aprox aproximada aproximadamente aproximado estimacion estimada estimado estimativa "
    "inferencia inferida inferido probablemente provavel provavelmente".split()
)
_TO_CONFIRM = r"(?:to be confirmed|to confirm|unconfirmed|tbc|tbd|(?:por|a|sin|sem) confirmar)"
# "Deadline to confirm" is a missing date; "Venue to confirm" is part of a title.
_DEADLINE_WORDS = set(
    "date day deadline due hour limit time data dia hora limite prazo fecha plazo".split()
)


# Words in a sentence that were true only on the day it was written.
_AGING_RE = re.compile(
    r"\b(?:today|tonight|tomorrow|yesterday|(?:this|next|last) (?:week|month)"
    r"|hoy|ayer|anoche|(?<!la )manana|hoje|amanha|ontem|anteontem"
    r"|n?esta semana|n?este mes|semana (?:que viene|que vem|proxima|pasada|passada)|proxima semana)\b"
)


# Text about a day to come. A title that says one of these was not read as a deadline.
_SOON_RE = re.compile(
    r"\b(?:today|tonight|(?:day after )?tomorrow|(?:this|next) (?:week|month)"
    r"|hoy|esta noche|(?:pasado )?(?<!la )manana|(?:esta|proxima) semana|(?:este|proximo) mes|(?:semana|mes) que viene"
    r"|hoje|(?:depois de )?amanha|n?esta (?:noite|semana)|n?este mes|proxim[ao] (?:semana|mes)|(?:semana|mes) que vem)\b"
)
_DOTTED_RE = re.compile(r"\b(?:0?[1-9]|[12]\d|3[01])\.(?:0[1-9]|1[0-2])(?:\.(?:\d{4}|\d{2}))?\b(?!\.?\d)")
# Before a title these say when too, though not which day. In a note they may be about the past or a number of pages.
_LOOSE_DAY_RE = re.compile(
    r"(?<![\d-])(?:\d{4}-(?:\d-\d{1,2}|\d{2}-\d)|\d{1,2}-\d{1,2}-(?:\d{4}|\d{2})|\d{1,2}-(?:0[1-9]|1[0-2])|(?:0?[1-9]|1[0-2])-(?:[12]\d|3[01]))(?![\d-])"
    r"|\b(?:dia|el) \d{1,2}(?:\.?o|°)?(?!\w)|\b(?:the )?\d{1,2}(?:st|nd|rd|th)\b(?! \w)|\b(?:yesterday|(?:ante)?ayer|(?:ante)?ontem)\b"
    r"|\b(?:end of (?:the )?|fin de |fim d[eo] )(?:week|month|semana|mes)\b|\bweekend\b"
)
# With these before it, even a day that has passed is a deadline.
_DUE_RE = re.compile(
    r"\b(?:by|before|until|till|due(?: on| by)?|expires(?: on)?|deadline|ate|antes d[aeo]l?|vence(?: em| el| no| na)?"
    r"|hasta|prazo|plazo)\s*:?\s*(?:(?:o|a|el|la|dia|on|the)\s+)*$"
)
# These may be a number of something: "until 10-12 people", "before 3.12 ships", "hasta el 3 piso".
_BARE_NUMBER_RE = re.compile(r"(?:el )?\d{1,2}(?:[-.]\d{1,2}|\.?o|°)?")
# What may go with a date in a text that is only about when.
_WHEN_WORDS = set(
    "due deadline expires tonight night evening morning afternoon noon midday midnight day days after week month next this end of "
    "vence vencimiento plazo noche tarde manana mediodia medianoche dia dias semana mes pasado que viene proxima proximo esta este fin "
    "vencimento prazo noite manha meio meia depois vem nesta neste desta deste fim coming".split()
)


class UnreadableDate(ValueError):
    """The text has a date in it, but not one that can be read with certainty."""


@dataclass(frozen=True)
class Moment:
    """A day, with an hour when the text gives one."""

    date: dt.date
    time: dt.time | None = None

    def iso(self) -> str:
        if self.time is None:
            return self.date.isoformat()
        return f"{self.date.isoformat()}T{self.time:%H:%M}"

    @property
    def order(self) -> tuple[dt.date, dt.time]:
        """A day without an hour lasts until its end."""
        return self.date, self.time or dt.time.max

    def agrees(self, other: Moment) -> bool:
        """Whether both can be the same moment; one of them may not give the hour."""
        return self.date == other.date and (None in (self.time, other.time) or self.time == other.time)

    def passed(self, now: dt.datetime) -> bool:
        if self.date != now.date():
            return self.date < now.date()
        return self.time is not None and self.time < now.time()


@dataclass(frozen=True)
class Deadline:
    """What a line says about its date, before it meets the clock of the run."""

    raw: str = ""
    moments: tuple[Moment, ...] = ()
    opens: dt.date | None = None
    approximate: bool = False
    wrong_weekday: bool = False
    unreadable: bool = False
    doubtful_year: bool = False  # without its year, the text fits two of them
    note: str = ""  # what the author added in parentheses, such as "Lisbon time"

    def current(self, now: dt.datetime) -> Moment | None:
        """The first date still ahead, or the last one when all have passed."""
        ahead = [moment for moment in self.moments if not moment.passed(now)]
        return ahead[0] if ahead else self.moments[-1] if self.moments else None


def normalized(text: str) -> str:
    """Lowercase text without accents, for comparing words only."""
    plain = unicodedata.normalize("NFKD", text.replace("\u00a0", " "))
    return "".join(char for char in plain if not unicodedata.combining(char)).lower()


def ages(text: str) -> bool:
    """Whether a text says ``tomorrow`` or the like, so it needs the day it was written."""
    return bool(_AGING_RE.search(normalized(text)))


def in_zone(value: dt.datetime, zone: dt.tzinfo | None) -> dt.datetime:
    """Local time of the owner; an empty zone is the local time of the machine."""
    return value.astimezone(zone)


def read_field(value: object, zone: dt.tzinfo | None) -> Moment | None:
    """Read an ISO frontmatter value: a day, or an instant moved to the owner's zone."""
    if isinstance(value, dt.datetime):
        parsed = value
    elif isinstance(value, dt.date):
        return Moment(value)
    else:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
                return Moment(dt.date.fromisoformat(text))
            parsed = dt.datetime.fromisoformat(re.sub(r"[zZ]$", "+00:00", text))
        except ValueError:
            raise UnreadableDate(text) from None
    if parsed.tzinfo is not None:
        parsed = in_zone(parsed, zone)
    return Moment(parsed.date(), parsed.time().replace(second=0, microsecond=0, tzinfo=None))


def _vocabulary(language: str) -> re.Pattern[str]:
    """One scanner for the words of the page's language, and full names of the others."""
    weekdays: dict[str, int] = {}
    months: dict[str, int] = {}
    for names in WEEKDAYS.values():
        for index, name in enumerate(names):
            weekdays[normalized(name)] = index
            weekdays[normalized(name).replace("-feira", " feira")] = index
            weekdays[normalized(name).removesuffix("-feira")] = index
    for names in MONTHS.values():
        for index, name in enumerate(names, 1):
            months[normalized(name)] = index
    for index, names in enumerate(_SHORT_WEEKDAYS[language]):
        weekdays.update((name, index) for name in names)
    for index, name in enumerate(MONTHS[language], 1):
        months.setdefault(normalized(name)[:3], index)
    months.setdefault("sept", 9)
    months["setiembre"] = 9
    _WEEKDAY_NUMBER[language], _MONTH_NUMBER[language] = weekdays, months

    def any_of(words) -> str:
        return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))

    month = f"(?:{any_of(months)})"
    day = r"\d{1,2}(?:st|nd|rd|th|\.?(?:o|er|ro)|°)?"
    year = r"\d{4}"
    named = (
        rf"(?P<day1>{day})(?:\s+(?:de\s+|of\s+)?|[/-])(?P<month1>{month})\b\.?"
        rf"(?:(?:,?\s+(?:de\s+|del\s+)?|[/-])(?P<year1>{year}))?"
        rf"|(?P<month2>{month})\b\.?\s+(?P<day2>{day})\b(?!/)(?:,?\s+(?P<year2>{year}))?"
    )
    # "a las 9:00" keeps its "a" here, so it is never read as the end of a range.
    hour = (
        r"(?:(?:at|as|das|a\s+las?|las?)\s+)?"
        r"(?:(?P<h1>\d{1,2}):(?P<m1>\d{2})(?:\s?h)?\b|(?P<h2>\d{1,2})\s?h(?:\s?(?P<m2>\d{2})(?:min)?)?\b"
        r"|(?P<h3>\d{1,2})(?=\s?[ap]\.?\s?m\b))"
        r"(?:\s?(?P<half>[ap])\.?\s?m\b\.?)?"
    )
    return re.compile(
        rf"(?P<iso>\d{{4}}-\d{{2}}-\d{{2}}(?:[t ]\d{{2}}:\d{{2}}(?::\d{{2}}(?:\.\d+)?)?(?:z|[+-]\d{{2}}:\d{{2}})?)?)(?!\d)"
        rf"|(?P<slash>\d{{1,2}}(?:\.?o|°)?/\d{{1,2}}(?:/(?:\d{{4}}|\d{{2}}))?)(?![\d/])"
        rf"|(?P<named>{named})"
        rf"|(?P<hour>{hour})"
        rf"|(?P<confirm>\b{_TO_CONFIRM}\b)"
        rf"|(?P<relative>\b(?:{any_of(_RELATIVE)})\b)"
        rf"|(?P<weekday>\b(?:{any_of(weekdays)})\b\.?)"
        rf"|(?P<word>[^\W\d_]+)"
        rf"|(?P<dash>[–—-])"
        rf"|(?P<other>\d+|[^\s,.;:()])",
        re.IGNORECASE,
    )


_WEEKDAY_NUMBER: dict[str, dict[str, int]] = {}
_MONTH_NUMBER: dict[str, dict[str, int]] = {}
_SCANNERS: dict[str, re.Pattern[str]] = {}


def _scanner(language: str) -> re.Pattern[str]:
    if language not in _SCANNERS:
        _SCANNERS[language] = _vocabulary(language)
    return _SCANNERS[language]


@dataclass
class _Written:
    """A date as it was typed. A year that is missing is worked out when the whole text is known."""

    day: int
    month: int
    year: int | None = None
    time: dt.time | None = None
    weekday: int | None = None

    def in_year(self, year: int) -> dt.date | None:
        try:
            return dt.date(year, self.month, self.day)
        except ValueError:
            return None

    def _first(self, years) -> dt.date | None:
        return next((day for year in years if (day := self.in_year(year))), None)

    def since(self, day: dt.date) -> dt.date:
        """Its year, or the first occurrence from that day on."""
        found = self.in_year(self.year) if self.year else self._first(
            year for year in range(day.year, day.year + 9) if (self.in_year(year) or dt.date.min) >= day
        )
        if found is None:
            raise UnreadableDate("impossible day")
        return found

    def until(self, day: dt.date) -> dt.date:
        """Its year, or the last occurrence up to that day."""
        found = self.in_year(self.year) if self.year else self._first(
            year for year in range(day.year, day.year - 9, -1) if (self.in_year(year) or dt.date.max) <= day
        )
        if found is None:
            raise UnreadableDate("impossible day")
        return found


def _deadline_day(
    written: _Written, page_date: dt.date, opened: dt.date | None, start: _Written | None = None
) -> tuple[dt.date, bool]:
    """The day of a deadline, and whether another year fits it as well.

    Near the day of the page there is no doubt. Farther away, the deadline may be
    long overdue or be next year's: the weekday decides, of the end or of the
    ``start`` of the range, and then the day the item was opened, because nothing
    is due before that. February 29 may be years ahead, and who wrote it seldom
    meant that.
    """
    near = page_date - dt.timedelta(days=DEADLINE_NEAR_DAYS)
    ahead = written.since(near)
    if written.year or (ahead - page_date).days <= DEADLINE_NEAR_DAYS:
        return ahead, False
    skipped = (ahead - near).days > 366
    behind = written.until(ahead - dt.timedelta(days=1))
    if opened and opened > behind:
        return ahead, skipped

    def fits(day: dt.date) -> bool:
        said = [(written.weekday, day)] + ([(start.weekday, start.until(day))] if start else [])
        return any(name is not None for name, _day in said) and all(
            name in (None, day.weekday()) for name, day in said
        )

    nearer = page_date - behind < ahead - page_date
    if fits(ahead):
        return ahead, nearer and opened is not None
    if fits(behind):
        return behind, False
    if opened is None:
        return ahead, nearer or skipped
    return (behind, False) if nearer else (ahead, True)


def _kind(match: re.Match[str]) -> str:
    # Named groups inside the alternatives make lastgroup point at them.
    names = ("iso", "slash", "named", "hour", "confirm", "relative", "weekday", "word", "dash", "other")
    return next(name for name in names if match[name] is not None)


def _named(match: re.Match[str], language: str) -> tuple[int, int, int | None]:
    month = _MONTH_NUMBER[language][(match["month1"] or match["month2"]).rstrip(".")]
    year = match["year1"] or match["year2"]
    return int(re.sub(r"\D", "", match["day1"] or match["day2"])), month, int(year) if year else None


def _slashed(text: str) -> list[int]:
    return [int(re.sub(r"\D", "", part)) for part in text.split("/")]  # the first of the month is also "1º/03"


def _hour(match: re.Match[str]) -> dt.time:
    hour = int(match["h1"] or match["h2"] or match["h3"])
    minute = int(match["m1"] or match["m2"] or 0)
    if match["half"]:
        if not 1 <= hour <= 12:
            raise UnreadableDate("impossible hour")
        hour = hour % 12 + (12 if match["half"].lower() == "p" else 0)
    try:
        return dt.time(hour, minute)
    except ValueError:
        raise UnreadableDate("impossible hour") from None


def end_of_week(day: dt.date) -> dt.date:
    """``This week`` means its last working day; written on a weekend, the next one."""
    return day + dt.timedelta(days=(4 - day.weekday()) % 7)


def read_deadline(
    text: str,
    *,
    language: str,
    page_date: dt.date,
    zone: dt.tzinfo | None = None,
    record: bool = False,
    opened: dt.date | None = None,
) -> Deadline | None:
    """Read the words before the title of an item.

    Returns ``None`` when the text is not about a date, so that a title such as
    ``Kitchen · choose the tiles`` stays a title. ``record`` reads a date that
    already happened (since, checked, closed) instead of a deadline. ``opened``
    is the day the item was opened, which helps to find a year that is missing. A
    record with it is of that time on, however old the page is.
    """
    raw = " ".join(text.split())
    notes = [note.strip() for note in re.findall(r"\(([^()]*)\)", raw) if note.strip()]
    guesses = [note for note in notes if _is_guess(note)]
    approximate = bool(guesses)
    note = ", ".join(note for note in notes if note not in guesses)
    plain = normalized(re.sub(r"\([^()]*\)", " ", raw))
    plain = re.sub(r"\b(?:de|por|en|a) la manana\b", " ", plain)  # in the morning, and not tomorrow

    dates: list[_Written] = []
    gaps: list[set[str]] = [set()]  # words before each date, and after the last one
    unknown: list[str] = []
    weekday: int | None = None
    hour: dt.time | None = None
    relative: list[int | None] = []
    to_confirm = weekday_seen = False

    def add(day: int, month: int, year: int | None, time: dt.time | None = None) -> None:
        nonlocal weekday, hour
        dates.append(_Written(day, month, year if year is None or year >= 100 else 2000 + year, time or hour, weekday))
        gaps.append(set())
        weekday = hour = None

    for match in _scanner(language).finditer(plain):
        kind, value = _kind(match), match.group().strip()
        if kind == "iso":
            found = read_field(value.upper().replace(" ", "T"), zone)
            assert found is not None
            add(found.date.day, found.date.month, found.date.year, found.time)
        elif kind == "slash":
            if language == "en":
                # 03/04 is March in one country and April in another.
                raise UnreadableDate(raw)
            parts = _slashed(value)
            add(parts[0], parts[1], parts[2] if len(parts) > 2 else None)
        elif kind == "named":
            add(*_named(match, language))
        elif kind == "hour":
            time = _hour(match)
            if dates and dates[-1].time is None:
                dates[-1].time = time
            elif not dates and hour is None:
                hour = time
        elif kind == "confirm":
            to_confirm = True
        elif kind == "relative":
            relative.append(_RELATIVE[" ".join(value.split())])
        elif kind == "weekday":
            weekday = _WEEKDAY_NUMBER[language][value.rstrip(".")]
            weekday_seen = True
        elif kind == "dash":
            gaps[-1].add("to")
        elif kind == "word" and value in _ALL_JOINERS:
            gaps[-1].add(value)
        else:
            unknown.append(value)

    if to_confirm and not set(unknown) <= _DEADLINE_WORDS:
        to_confirm = False
        unknown.append("?")
    if unknown and not to_confirm:
        if dates:
            raise UnreadableDate(raw)
        return None
    if not dates and relative:
        # An explicit day next to "today" wins; alone, the word counts from the page.
        if len(relative) > 1 and (weekday_seen or hour is not None or gaps[0] & _RANGE_WORDS):
            raise UnreadableDate(raw)  # the hour or the weekday may be of either one, and a range needs its days
        for step in relative:
            day = end_of_week(page_date) if step is None else page_date + dt.timedelta(days=step)
            approximate = approximate or step is None
            add(day.day, day.month, day.year)
    if not dates:
        if to_confirm:
            return Deadline(raw=raw)  # the raw text is its label, with any note in it
        if weekday_seen or hour is not None:
            raise UnreadableDate(raw)
        return None

    approximate = approximate or to_confirm
    ranged = any(gap & _RANGE_WORDS for gap in gaps[1:-1]) or bool(len(dates) > 1 and gaps[0] & _BETWEEN_WORDS)
    if ranged and len(dates) != 2:
        raise UnreadableDate(raw)
    if len(dates) == 1 and gaps[0] & _OPENING_WORDS and not record:
        raise UnreadableDate(raw)  # "from March 18" says when it starts, not when it ends
    first, last = dates[0], dates[-1]
    doubtful = False
    if record:
        slack = dt.timedelta(days=RECORD_SLACK_DAYS)
        days = [date.since(opened - slack) if opened else date.until(page_date + slack) for date in dates]
        if opened:
            # A proof may be from some months before it, which is more likely than more than half a year
            # after it on a day that the page has not reached.
            days = [date.until(opened) if day - opened > dt.timedelta(days=183) and day > page_date + slack else day
                    for date, day in zip(dates, days)]
    elif ranged:
        if first.year:
            end = last.since(first.until(page_date))
        else:
            end, doubtful = _deadline_day(last, page_date, opened, start=first)
        days = [end, end]
    else:
        end, doubtful = _deadline_day(last, page_date, opened)
        days = []
        for date in dates[:-1]:
            day, doubt = _deadline_day(date, page_date, opened)
            before = date.until(end)
            if end < day and end - before < day - end:
                day, doubt = before, False  # "October 1 and December 22", written in December
            days.append(day)
            doubtful = doubtful or doubt
        days.append(end)
    if ranged:
        # The end says the year, and the range began the last time that day came.
        days[0] = first.until(days[1])
        if days[1] < days[0]:
            raise UnreadableDate(raw)
    wrong_weekday = any(date.weekday not in (None, day.weekday()) for date, day in zip(dates, days))
    moments = [Moment(day, date.time) for date, day in zip(dates, days)]
    if ranged:
        return Deadline(raw, (moments[1],), days[0], approximate, wrong_weekday, doubtful_year=doubtful, note=note)
    moments.sort(key=lambda moment: moment.order)
    return Deadline(raw, tuple(moments), None, approximate, wrong_weekday, doubtful_year=doubtful, note=note)


def _day_sign(match: re.Match[str], language: str, page_date: dt.date) -> str:
    """``""`` for what is not a day, ``past`` for one that went by, ``ahead`` for today and later."""
    kind = _kind(match)
    if kind == "iso":
        written = _Written(*(int(part) for part in reversed(match["iso"][:10].split("-"))))
    elif kind == "named":
        written = _Written(*_named(match, language))
    elif kind == "slash" and len(match["slash"].split("/")[1]) == 2:  # "3/4 of a cup" and "24/7" are not days
        first, second, *year = _slashed(match["slash"])
        if language == "en" and first <= 12:
            first, second = second, first
        written = _Written(first, second, *(value if value >= 100 else 2000 + value for value in year))
    else:
        return ""
    try:
        # Without the year, the occurrence nearest to the page.
        day, _doubtful = _deadline_day(written, page_date, page_date - dt.timedelta(days=183))
    except UnreadableDate:
        return "ahead"  # "31/11" was meant to be a day
    return "ahead" if day >= page_date else "past"


def only_when(text: str, *, language: str, page_date: dt.date, title: bool = False) -> bool:
    """Whether a text says nothing but when, in words that are not read as a deadline: ``Due tonight``.

    With ``title``, the text is beside the title of a request, where ``This
    Friday``, ``Friday 20`` or ``18-03`` is a deadline as well.
    """
    rest, signs = normalized(text), 0
    for pattern in (_SOON_RE, _DOTTED_RE, *((_LOOSE_DAY_RE,) if title else ())):
        rest, found = pattern.subn(" ", rest)
        signs += found
    weekday = number = False
    for match in _scanner(language).finditer(rest):
        kind, word = _kind(match), match.group()
        if _day_sign(match, language, page_date):
            signs += 1
        elif title and kind == "weekday":
            signs, weekday = signs + 1, True
        elif title and re.fullmatch(r"[12]?\d|3[01]", word):
            number = True
        elif kind == "other" or (kind == "word" and word not in _WHEN_WORDS | _ALL_JOINERS):
            return False
    return signs > 0 and (weekday or not number)


def opening_day(text: str, *, language: str, page_date: dt.date) -> str:
    """``ahead`` or ``past`` for a text that opens with a day, with or without its weekday; or ``""``."""
    for match in _scanner(language).finditer(normalized(text)):
        if sign := _day_sign(match, language, page_date):
            return sign
        if _kind(match) not in ("weekday", "hour") and match.group() not in _ALL_JOINERS:
            break
    return ""


def sign_of_a_date(text: str, *, language: str, page_date: dt.date) -> str:
    """The words of a title that say when it is due, or ``""``.

    A day to come always counts. One that went by is usually part of the story,
    as in *Pay the bill of March 2*, unless it opens the text or a word such as
    *by* comes before it. A weekday needs such a word too, and a number alone
    must not be followed by what it counts, as in *until 10-12 people*. In *by
    03-18 at noon* the next word is about the day.
    """
    plain = normalized(text)
    if len(plain) != len(text):
        text = plain  # an accent typed apart moved the positions
    found = [match.span() for match in _SOON_RE.finditer(plain)]
    for pattern in (_DOTTED_RE, _LOOSE_DAY_RE):
        for match in pattern.finditer(plain):
            after = _scanner(language).match(plain, match.end() + plain.startswith(" ", match.end()))
            counts = after and ((after["word"] and after["word"] not in _ALL_JOINERS) or after.group() in "%€$£")
            if not (counts and _BARE_NUMBER_RE.fullmatch(match.group())) and _DUE_RE.search(plain[: match.start()]):
                found.append(match.span())
    for match in _scanner(language).finditer(plain):
        sign = _day_sign(match, language, page_date)
        before = plain[max(0, match.start() - 40): match.start()]
        due = _DUE_RE.search(before)
        if sign == "ahead" or (sign == "past" and (due or not before.strip())) or (due and match["weekday"] is not None):
            found.append(match.span())
    start, end = min(found, default=(0, 0))
    return text[start:end].strip()


def _is_guess(note: str) -> bool:
    """``(inference)`` or ``(to be confirmed)`` marks a date; any other note is content."""
    words = normalized(note)
    return bool(_INFERRED & set(re.findall(r"[^\W\d_]+", words)) or re.search(rf"\b{_TO_CONFIRM}\b", words))


# --- writing -----------------------------------------------------------------

_WORDS = {
    "en": {"yesterday": "yesterday", "today": "today", "tomorrow": "tomorrow"},
    "es": {"yesterday": "ayer", "today": "hoy", "tomorrow": "mañana"},
    "pt": {"yesterday": "ontem", "today": "hoje", "tomorrow": "amanhã"},
}


def hour_label(time: dt.time, language: str) -> str:
    if language == "en":
        return f"{time:%H:%M}"
    if language == "es":
        return f"{time.hour}:{time:%M}"
    return f"{time.hour}h{time:%M}" if time.minute else f"{time.hour}h"


def day_label(day: dt.date, today: dt.date, language: str, *, form: str = "plain", relative: bool = True) -> str:
    """``tomorrow`` or ``Thursday, December 24``, in the language of the owner.

    ``form`` is ``plain``, ``on`` (after a verb: *na segunda-feira*, *el lunes*)
    or ``until`` (Spanish alone needs its article there). Without ``relative``
    the day is always written out.
    """
    distance = (day - today).days
    if relative and distance in (-1, 0, 1):
        return _WORDS[language][("yesterday", "today", "tomorrow")[distance + 1]]
    name = WEEKDAYS[language][day.weekday()]
    far = abs(distance) > YEAR_SHOWN_AFTER_DAYS
    if language == "en":
        written = f"{name}, {MONTHS['en'][day.month - 1]} {day.day}" + (f", {day.year}" if far else "")
        return f"on {written}" if form == "on" else written
    written = f"{name}, {day:%d/%m}" + (f"/{day.year}" if far else "")
    if language == "es" and form in ("on", "until"):
        return f"el {written}"
    if language == "pt" and form == "on":
        return f"{'no' if day.weekday() >= 5 else 'na'} {written}"
    return written


def moment_label(moment: Moment, today: dt.date, language: str, *, form: str = "plain") -> str:
    label = day_label(moment.date, today, language, form=form)
    return f"{label}, {hour_label(moment.time, language)}" if moment.time else label


def long_day_label(day: dt.date, language: str) -> str:
    """The heading of the day: ``Wednesday, March 18``."""
    name = WEEKDAYS[language][day.weekday()]
    month = MONTHS[language][day.month - 1]
    if language == "en":
        return f"{name}, {month} {day.day}"
    return f"{name[0].upper()}{name[1:]}, {day.day} de {month}"
