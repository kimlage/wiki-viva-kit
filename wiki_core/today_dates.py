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
from dataclasses import dataclass, replace

# A deadline without a year may be this far in the past and still be this year's.
DEADLINE_LOOKBACK_DAYS = 60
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
    _WEEKDAY_NUMBER[language], _MONTH_NUMBER[language] = weekdays, months

    def any_of(words) -> str:
        return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))

    month = f"(?:{any_of(months)})"
    day = r"\d{1,2}(?:st|nd|rd|th|o)?"
    year = r"\d{4}"
    named = (
        rf"(?P<day1>{day})\s+(?:de\s+|of\s+)?(?P<month1>{month})\b\.?(?:,?\s+(?:de\s+|del\s+)?(?P<year1>{year}))?"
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
        rf"|(?P<slash>\d{{1,2}}/\d{{1,2}}(?:/(?:\d{{4}}|\d{{2}}))?)(?![\d/])"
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


def _with_year(day: int, month: int, year: int | None, page_date: dt.date, *, record: bool) -> dt.date:
    """Give a day its year: next occurrence for a deadline, last one for a record."""

    def build(candidate: int) -> dt.date | None:
        try:
            return dt.date(candidate, month, day)
        except ValueError:
            return None

    if year is not None:
        found = build(year if year >= 100 else 2000 + year)
        if found is None:
            raise UnreadableDate("impossible day")
        return found
    if record:
        limit = page_date + dt.timedelta(days=RECORD_SLACK_DAYS)
        candidates = (build(limit.year - step) for step in range(9))
        found = next((item for item in candidates if item and item <= limit), None)
    else:
        limit = page_date - dt.timedelta(days=DEADLINE_LOOKBACK_DAYS)
        candidates = (build(limit.year + step) for step in range(9))
        found = next((item for item in candidates if item and item >= limit), None)
    if found is None:
        raise UnreadableDate("impossible day")
    return found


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
) -> Deadline | None:
    """Read the words before the title of an item.

    Returns ``None`` when the text is not about a date, so that a title such as
    ``Kitchen · choose the tiles`` stays a title. ``record`` reads a date that
    already happened (since, checked, closed) instead of a deadline.
    """
    raw = " ".join(text.split())
    notes = [note.strip() for note in re.findall(r"\(([^()]*)\)", raw) if note.strip()]
    guesses = [note for note in notes if _is_guess(note)]
    approximate = bool(guesses)
    note = ", ".join(note for note in notes if note not in guesses)
    plain = normalized(re.sub(r"\([^()]*\)", " ", raw))

    joiners = {word for words in _JOINERS.values() for word in words.split()}
    moments: list[Moment] = []
    dated: list[bool] = []  # whether each date carries its own year
    gaps: list[set[str]] = [set()]  # words before each date, and after the last one
    unknown: list[str] = []
    weekday: int | None = None
    hour: dt.time | None = None
    relative: list[int | None] = []
    wrong_weekday = to_confirm = weekday_seen = False

    def add(day: dt.date, time: dt.time | None = None, *, year: bool = True) -> None:
        nonlocal weekday, hour, wrong_weekday
        if weekday is not None and weekday != day.weekday():
            wrong_weekday = True
        moments.append(Moment(day, time or hour))
        dated.append(year)
        gaps.append(set())
        weekday = hour = None

    for match in _scanner(language).finditer(plain):
        kind = match.lastgroup
        # Named groups inside the alternatives make lastgroup point at them.
        for name in ("iso", "slash", "named", "hour", "confirm", "relative", "weekday", "word", "dash", "other"):
            if match[name] is not None:
                kind = name
                break
        value = match.group().strip()
        if kind == "iso":
            found = read_field(value.upper().replace(" ", "T"), zone)
            assert found is not None
            add(found.date, found.time)
        elif kind == "slash":
            if language == "en":
                # 03/04 is March in one country and April in another.
                raise UnreadableDate(raw)
            parts = [int(part) for part in value.split("/")]
            year = parts[2] if len(parts) > 2 else None
            add(_with_year(parts[0], parts[1], year, page_date, record=record), year=year is not None)
        elif kind == "named":
            number = _MONTH_NUMBER[language][(match["month1"] or match["month2"]).rstrip(".")]
            day = int(re.sub(r"\D", "", match["day1"] or match["day2"]))
            written = match["year1"] or match["year2"]
            year = int(written) if written else None
            add(_with_year(day, number, year, page_date, record=record), year=year is not None)
        elif kind == "hour":
            time = _hour(match)
            if moments and moments[-1].time is None:
                moments[-1] = replace(moments[-1], time=time)
            elif not moments and hour is None:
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
        elif kind == "word" and value in joiners:
            gaps[-1].add(value)
        else:
            unknown.append(value)

    if to_confirm and not set(unknown) <= _DEADLINE_WORDS:
        to_confirm = False
        unknown.append("?")
    if unknown and not to_confirm:
        if moments:
            raise UnreadableDate(raw)
        return None
    if not moments and relative:
        # An explicit day next to "today" wins; alone, the word counts from the page.
        step = relative[0]
        day = end_of_week(page_date) if step is None else page_date + dt.timedelta(days=step)
        approximate = approximate or step is None
        add(day)
    if not moments:
        if to_confirm:
            return Deadline(raw=raw)  # the raw text is its label, with any note in it
        if weekday_seen or hour is not None:
            raise UnreadableDate(raw)
        return None

    approximate = approximate or to_confirm
    ranged = any(gap & _RANGE_WORDS for gap in gaps[1:-1]) or bool(len(moments) > 1 and gaps[0] & _BETWEEN_WORDS)
    if not ranged:
        if len(moments) == 1 and gaps[0] & _OPENING_WORDS and not record:
            raise UnreadableDate(raw)  # "from March 18" says when it starts, not when it ends
        moments.sort(key=lambda moment: moment.order)
        return Deadline(raw, tuple(moments), None, approximate, wrong_weekday, note=note)
    if len(moments) != 2:
        raise UnreadableDate(raw)
    first, last = moments
    if last.date < first.date and not dated[1] and not record:
        last = replace(last, date=_with_year(last.date.day, last.date.month, None, first.date, record=False))
    if last.date < first.date:
        raise UnreadableDate(raw)
    return Deadline(raw, (last,), first.date, approximate, wrong_weekday, note=note)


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
