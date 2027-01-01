"""The answers given on the desk: kept on this computer, and put in the approved branch.

An answer is on the disk before the page says so. One thread takes what waits,
writes it as lines of the request lists on top of the approved branch, and calls
it recorded only after it downloads the branch and finds the commit there. The
owner can take an answer back until an agent handles it. Nothing else is ever
written, and an answer authorizes nothing by itself. See docs/references/guides/desk.md.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import re
import sys
import threading
import time
import traceback
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from itertools import accumulate
from pathlib import Path
from typing import Any

from wiki_core.config import WikiConfig, load_config
from wiki_core.detectors.secrets import scan_secrets
from wiki_core.revision_folder import RevisionError, RevisionFolder
from wiki_core.today import RepositoryFacts, build_today, owner_zone, repository_facts
from wiki_core.today_answers import LEAVE_UNTIL, Answered, clean_text, is_answer_line, write_answer
from wiki_core.today_dates import MONTHS, in_zone
from wiki_core.today_history import ANSWER_TRAILER, only_answers
from wiki_core.today_items import ListItem, read_request_list, without_answers
from wiki_core.web.desk_clone import KEY_TRAILER, UNDONE_TRAILER, Clone, GitProblem
from wiki_core.web.desk_state import Sessions, private_folder, state_folder, write_private

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]

SCHEMA = "wiki_desk_answers.v1"
SUBJECT = "Update the answers given on the desk"
QUIET_SECONDS, LONGEST_SECONDS = 20, 60  # after the last answer, and after the first one
DOWNLOAD_SECONDS = 25  # with the visible page checking every 30 s, leave headroom for the download
READ_WAIT_SECONDS = 2  # and waits this long for it
LONGEST_PAUSE_SECONDS = 900
AWAKE_SECONDS = 5  # a computer that slept does not count the time, so the clock is looked at again
MOVED_TRIES = 5
LATE_SECONDS = 600  # a push may still arrive after its answer was lost, or after the desk that began it ended, but not so late
KEPT_DAYS = 90
TEXT_LIMIT, LABEL_LIMIT = 2000, 300
STOPS = {"credential", "protected", "off"}  # to wait solves none of these
TO_SEND = ("saved", "undoing", "replaced")
KEY_RE = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")

# --- what looks like a password or a code -------------------------------------

# A word also counts inside a name such as db_password.
_STRONG = (
    r"(?<![^\W_])(?:senhas?|palavra-passe|passwords?|passwd|passcode|pwd|contrase[ñn]as?|pin|otp|tokens?"
    r"|client[_-]?secrets?|api[_-]?keys?)(?![^\W_])"
)
_WEAK = r"(?<![^\W_])(?:c[óo]d(?:igos?|\.)?|codes?|chaves?|claves?|llaves?|keys?|secrets?|segredos?)(?![^\W_])"
_ANY = rf"(?:{_STRONG}|{_WEAK})"
_NUMBER = r"(?<!\w)(?<![$€£]\s)(?:\d{3}[ -]\d{3}|(?=\S*\d)\S{4,})"  # such as 482 913 or abc123, and not R$ 1200
_IS = r"(?:é|eh|es|is)"
_OF = r"(?:d[aeo]s?|del|of)"
# The code of a card is a short number, so it counts only beside its own name, and not when it is the number of a place,
# such as in "the security code of the building 101".
_PLACE = r"(?:pr[ée]dio|edif[íi]cio|building|blo(?:co|que)|torre|tower|casa|house|sala|room|ap(?:artamento|to)|apartment|andar|piso|floor)"
_CARD_WORD = r"(?<!\w)(?:cart(?:[ãa]o|[õo]es)|cards?|tarjetas?|visa|mastercard|amex)(?!\w)"
_CARD = (
    r"(?<![^\W_])(?:cvv2?|cvc2|c[óo]d(?:igo|\.)?\s+(?:de\s+)?(?:seguran[çc]a|seguridad)|security\s+code)(?![^\W_])"
    rf"(?!\s+{_OF}\s+(?:(?:the|la|el)\s+)?{_PLACE}\s+\d)"
)
_CARD_NUMBER = r"(?<!\w)(?<![$€£]\s)\d{3,4}(?![/:.,-]?\d)(?!\s+(?:reais|euros?|d[óo]lares|dollars|pesos)\b)"
# CVC is also a travel agency, which in Portuguese and Spanish is "a CVC", and never "o CVC".
_CVC = r"(?<![^\W_])cvc(?:\s+(?:code|number|c[óo]digo|n[úu]mero|n[ºo°]\.?))?(?![^\W_])"
_THE_CVC = rf"(?<!\b[aà]\s)(?<!\b[dnl]a\s)(?<!\bpela\s){_CVC}"
_WAS = rf"(?:{_IS}|e|era|foi|ficou|fica|fue|was)"
_WHOSE = r"(?:\.(?=\w)|:(?=//)|[^\n.;:=]){0,40}"  # what it opens, such as an address, in the same sentence
# Up to three words, such as "nova do wifi". A word of place or time says that the number is about something else.
_WHICH = (
    r"(?:\s+(?:(?:d[aeo]s?|del|para|pra|of|for|to|the|n[ao]|en|el|la|[ao])\s+)?"
    r"(?!(?:em|n[ao]s?|at[ée]|[àa]s?|com|con|e|y|ou|que|dia|item|at|in|on|until|by|with|and|or|that)\s)[^\s\d]+){0,3}"
)
# "I do not know", and nothing after it, which could be the value
_UNKNOWN = (
    r"(?:(?:ainda\s+)?n[ãa]o\s+(?:sei|lembro)|(?:todav[íi]a\s+)?no\s+(?:lo\s+)?(?:s[ée]|recuerdo)"
    r"|(?:I\s+)?(?:don['’]?t|do\s+not)\s+(?:know|remember))\s*[.!]?\s*(?:$|\n)"
)


def _near(word: str, number: str) -> tuple[str, ...]:
    """The ways to write a number by the word that says what it opens."""
    return (
        rf"{word}{_WHOSE}[:=]\s*(?!//)(?P<value>{number})",
        rf"{word}{_WHOSE}(?:\s-|->|→|–|—)\s*(?P<value>{number})",
        rf"{word}(?:\s+\S+){{0,5}}?\s+{_WAS}\s+(?P<value>{number})",
        rf"{word}{_WHICH}(?:\s+(?:para|pra|to|como|as))?\s+(?P<value>{number})",
        rf"(?P<value>{number})\s+(?:{_WAS}\s+(?:[oa]|el|la|the|my|your|minha|mi)|como|as)\s+(?:\S+\s+)?{word}",
        rf"(?P<value>{number})\s*\((?:\S+\s+){{0,2}}{word}",
    )


_SECRET_RES = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    *_near(_ANY, _NUMBER), *_near(_CARD, _CARD_NUMBER),
    # Without a word for the card, a CVC counts only right beside its number.
    rf"{_CVC}\s*[:=]\s*(?P<value>{_CARD_NUMBER})",
    rf"{_THE_CVC}\s*(?:-+>?|→|–|—|\((?=\d{{3}}\)))\s*(?P<value>{_CARD_NUMBER})",
    rf"{_CVC}_+(?P<value>\d{{3}})(?!\w)",
    rf"{_THE_CVC}\s+{_IS}\s+(?P<value>{_CARD_NUMBER})",
    rf"(?<!\w)(?:o|meu|seu|el|mi|su|tu|my|your)\s+{_CVC}\s+(?P<value>{_CARD_NUMBER})",
    rf"{_CVC}(?:\s+{_IS})?\s+(?P<value>{_CARD_NUMBER})[.!]?\s*(?:$|\n)",
    rf"(?P<value>{_CARD_NUMBER})(?:\s+{_IS}\s+(?:o|el|the|my|meu|mi)\s+|\s*\((?:o\s+)?){_CVC}",
    rf"(?<![^\n])[^\S\n]*(?P<value>\d{{3}})\s+{_CVC}[.!]?\s*(?:$|\n)",
    rf"{_STRONG}{_WHOSE}[:=]\s*(?!//)(?!{_UNKNOWN})(?P<value>\S{{3,}})",
    rf"{_STRONG}(?:\s+\S+){{0,4}}?\s+{_IS}\s+(?P<value>\S{{3,}}?)(?:[.,;!]?\s*(?:$|\n)|[.,;!]\s|\s+(?:e|y|and)\s)",
    r"[?&#;](?:[\w-]*[_-])?(?:token|code|key|apikey|otp|pin|password|passwd|senha|secret|auth|signature)=(?P<value>[^&\s#]+)",
    r"\bsk-(?P<value>(?=\S*\d)[\w-]{16,})",
))
_DATE_OR_PRICE_RE = re.compile(
    r"[(\"'«]?(?:\d{1,2}/\d{1,2}(?:/\d{2,4})?|\d{4}-\d{2}-\d{2}|\d{1,2}h(?:\d{2})?|\d{1,2}:\d{2}|(?:R\$|US\$|[$€£])\d.*"
    r"|\d{1,3}(?:[.,]\d{3})*[.,]\d\d)[)\"'».,;!?]*",
    re.IGNORECASE,
)

# The code of an order, of a product, of a client or of a flight opens nothing.
_PUBLIC = (
    r"(?:pedidos?|barras|produtos?|productos?|ite(?:m|ns)|rastre(?:io|o|amento)|seguimiento|posta(?:l|is)|cep|clientes?|voos?|vuelos?"
    r"|orders?|products?|tracking|zip|bar|customers?|clients?|flights?)"
)
_OF_PUBLIC = (
    rf"(?:(?:{_OF}\s+)?(?:(?:the|la|el|my|mi|meu)\s+)?{_PUBLIC}|{_OF}\s+(?:(?:the|la|my|mi|minha)\s+)?(?:reserva|reservation|booking))(?!\w)"
)
_PUBLIC_RE = re.compile(
    rf"(?<!\w)(?:(?:c[óo]d(?:igos?|\.)?|codes?)(?=\s+{_OF_PUBLIC})|(?:{_PUBLIC}|reservation|booking)\s+codes?(?!\w))", re.IGNORECASE,
)
# With any of these words in the line, no code is one that everybody may know: the one of a booking is often the one of its door.
_DOOR = (
    r"(?:portas?|puertas?|doors?|port[ãa]o|port[õo]es|port[óo]n(?:es)?|gates?|portarias?|garage[mn]?s?|garajes?|fechaduras?"
    r"|cerraduras?|trancas?|cadeados?|candados?|locks?|keypads?|wi-?fi)"
)
# What says that it does open something, or that the line has another code, as in "and the one of the door"
_OPENS_RE = re.compile(
    r"(?<!\w)(?:abre[mn]?|opens|unlocks?|destrava\w*|desbloque\w*|entrar?(?!\s+em\s+contato)|get\s+in|log\s?in|sign\s+in|acesso|acceso|access"
    r"|cofre|caja\s+fuerte|the\s+safe|alarm\w*|sms|verifica(?:[çc][ãa]o|ci[óo]n|tion)|(?:e|y)\s+(?:o|el)\s+d(?:[ao]s?|e|el)"
    rf"|(?:abrir|open)\s+(?:\w+\s+)?(?:casa|house)|{_DOOR})(?!\w)", re.IGNORECASE,
)
# A short number after "cód." may open a door too, so the line has to say whose it is, or that it was settled
_SETTLED = (
    r"(?:(?:(?:j[áa]|ya)\s+)?(?:(?:foi|foram|fue|fueron|est[áa]n?|est[ãa]o)\s+)?"
    r"(?:pag(?:ad)?|quitad|resolvid|resuelt|cancelad|conclu[íi]d|encerrad|finalizad|devolvid|devuelt)[oa]s?"
    r"|(?:j[áa]|ya)\s+(?:lo\s+|os?\s+)?(?:paguei|quitei|cancelei|resolvi|pagamos|pagu[ée]|cancel[ée]|resolv[íi]))(?!\w)"
)
_WHICH_ONE_RE = re.compile(
    rf"(?<!\w)c[óo]d\.?(?=\s+\d{{4,5}}(?:\s+{_OF_PUBLIC}|(?:(?:\s*,|\s+[ey])\s+(?:c[óo]d\.?\s+)?\d{{4,5}})*\s+{_SETTLED}))", re.IGNORECASE,
)
_CAME_RE = re.compile(
    r"sms|whats|verific|autentic|confirm|acc?es|login|senha|cheg|receb|recib|lleg|mand|envi|came|got|arriv|receiv|sent", re.IGNORECASE,
)

_CARD_CVC_RE = re.compile(rf"{_THE_CVC}|{_CVC}(?=\s+{_OF}\s+(?:\S+\s+){{0,2}}{_CARD_WORD})", re.IGNORECASE)
_CARD_WORD_RE = re.compile(_CARD_WORD, re.IGNORECASE)
_BESIDE = rf"(?:[:\s]\s*{_IS})?[^\w\n$€£]{{0,4}}"
_THE_CVC_IS_RE = re.compile(rf"{_THE_CVC}{_BESIDE}{_CARD_NUMBER}", re.IGNORECASE)
_A_CVC_IS_RE = re.compile(rf"{_CVC}{_BESIDE}(?!\d{{4}}){_CARD_NUMBER}", re.IGNORECASE)  # a trip costs more than that
_SHORT_CVC_RE = re.compile(rf"{_THE_CVC}{_BESIDE}(?!\d{{4}}){_CARD_NUMBER}(?!\s+(?:por|per)\s)", re.IGNORECASE)  # nor 450 per day
# A month and a year, as 12/28, 12-28, 12.28, 12 28 or 1228. The last one is a price after a word, as in "the other 1228".
_MONTH_YEAR = (
    r"(?:(?<![\d/])(?:0?[1-9]|1[0-2])\s*(?:/\s*(?:20)?(?:1[3-9]|[2-9]\d)|-\s*(?:20)?(?:2[4-9]|3\d))(?![\d/])"
    r"|(?<![\w/.,:$€£-])(?<![$€£]\s)(?:(?:0?[1-9]|1[0-2])(?:\.|[^\S\n]{1,2})|(?<![^\W\d][^\S\n])(?:0[1-9]|1[0-2]))"
    r"(?:20)?(?:2[4-9]|3\d)(?![\w/]|[.,:-]\d))"
)
_EXPIRES_RE = re.compile(
    r"(?<!\w)(?:validade|v[áa]lid[oa]s?|valid|val|venc\w*|expir\w*|exp|caduc\w*|vto|good\s+(?:until|thru|through))(?!\w)"
    rf"|{_MONTH_YEAR}", re.IGNORECASE,
)
_MONTHS = {part for names in MONTHS.values() for name in names for part in (name, name.replace("ç", "c"), name[:3])} | {"setiembre", "sept"}
# The name of a month comes after "in", after "for" or after a day when it is the one of a trip
_MONTH_AND_YEAR_RE = re.compile(
    rf"{_MONTH_YEAR}"
    rf"|(?<!\w)(?<!\b(?:em|en|in|de)\s)(?<!\b(?:for|pra)\s)(?<!\bpara\s)(?<!\b\d[\s/-])(?<!\b\d\d[\s/-])(?:{'|'.join(sorted(_MONTHS))})"
    r"(?:\.?,?\s+(?:(?:de|del|of)\s+)?20\d\d|\s?/\s?(?:20)?(?:2[4-9]|3\d)|\s+del?\s+(?:2[4-9]|3\d))(?!\w)", re.IGNORECASE,
)
# A question may name a code or a password as the work to do, such as "renew the token" or "review the code of the app", and
# then a number in the answer is about the work. It is not so when the question also asks for the value.
_WORK_WITH_RE = re.compile(
    r"(?<!\w)(?:revis|limp|troc|troqu|mud|alter|renov|renew|compr|pag|pay|refat|refact|test|public|publish|apag|apagu|remov|delet|elimin"
    r"|borr|mov|organi[sz]|document|clean|review|chang|cambi|reset|redefin|rotat|replac|buy|updat|atuali[sz]|actuali[sz]|cancel|fix|corr[ie]"
    r"|arrum|consert|arregl|repar|merg|deploy|implant|migr|compar)\w*(?:\s+\S+){0,3}?\s+"
    rf"{_ANY}"
    r"|(?<!\w)(?:c[óo]digo[\s-]fonte|source\s+code|code\s+(?:review|base)|tokens(?!\s+d[ae]\s+acc?es))(?!\w)"
    rf"|(?<!\w)(?:c[óo]digos?|codes?)\s+(?:{_OF}\s+(?:(?:the|la|el|my|mi|meu)\s+)?)(?:jogos?|juegos?|games?|apps?|aplicativos?|sites?|sitios?"
    r"|sistemas?|systems?|programas?|programs?|projetos?|proyectos?|projects?|reposit\w+|m[óo]dulos?|modules?)(?!\w)", re.IGNORECASE,
)
_ASKS_VALUE_RE = re.compile(
    r"(?<!\w)(?:qual\s+(?:é|eh|era|foi)|quais\s+(?:s[ãa]o|eram|foram)|cu[áa]l(?:es)?\s+(?:es|son|era|fue)|what(?:['’]s|\s+(?:is|are|was|were))"
    r"|(?:pass|mand|envi)[ea]|diga|dime|dame|env[íi][ae]|informe|digite|compartilhe|comparte|share|send|tell|give|enter|type|receb\w+|recib\w+"
    r"|cheg(?:ou|aram)|llegó|apareceu|apareció|arrived|received|got)(?!\w)", re.IGNORECASE,
)
# What says what it is: an address, a day, an hour, a sum of money, and the number of a request in a repository
_SAYS_WHAT_IT_IS_RE = re.compile(
    r"https?://[^\s<>]+"
    r"|(?<![\w/.,-])(?:\d{1,2}(?:\.?[ºo°])?/\d{1,2}(?:/\d{2,4})?|\d{4}-\d{2}-\d{2}|(?:0?[1-9]|[12]\d|3[01])([.-])(?:0?[1-9]|1[0-2])\1(?:20)?\d\d"
    r"|(?:0?[1-9]|1[0-2])/20\d\d|(?:\d{1,2}\s?h(?:\d{2})?-|\d{1,2}:\d{2}-)?(?:\d{1,2}:\d{2}(?::\d{2})?\s?(?:hs?|[ap]\.?m\.?)?|\d{1,2}\s?h(?:\d{2})?(?:min)?)|\d{1,2}(?:st|nd|rd|th)"
    r"|\d+\.\d+\.\d+|\(?\d\d\)?\s?9?\d{4}-\d{4}|1Password"
    r"|\d{1,3}(?:[.,]\d{3})*[.,]\d\d|\d[\d.,]*\s+(?:mil\s+)?(?:reais|euros?|d[óo]lares|dollars|pesos|tokens))(?!\w|[/-]\d)"
    r"|(?<![\w.,])\d[\d.,]*\s?[€£$](?!\w)"
    rf"|(?<!\w)(?:{'|'.join(sorted(_MONTHS, key=len, reverse=True))})\.?,?\s+(?:\d{{1,2}},?\s+)?(?:(?:de|del|of)\s+)?20\d\d(?!\w)"
    r"|(?<!\w)(?:em|en|in|at[ée]|hasta|until|by|since|desde)\s+20[0-4]\d(?!\w|[/-]\d)"
    r"|(?<!\w)(?:PRs?|pull\s+requests?|issues?)\s+(?:n[º°]\s*)?#?\d+(?!\w)", re.IGNORECASE,
)
# The new password, in the answer to a request to change it
_NOW_IS_RE = re.compile(
    r"(?<!\w)(?:ficou|fica|agora\s+é|nova\s+é|(?:mudei|troquei)\s+(?:para|pra|por)|qued[óo]|ahora\s+es|cambi[ée]\s+(?:a|por)|now(?:\s+it)?\s+is"
    r"|now\s+it['’]s|(?:it\s+)?is\s+now|(?:changed|set)\s+(?:it\s+)?to)\s*:?\s+(?=\S*\d)(?=\S*[^\W\d_])\S{4,}", re.IGNORECASE,
)
# These may also be the code of a door
_YEAR_OR_REQUEST_RE = re.compile(r"(?<![\w-])(?:#\d+|20[0-4]\d)(?![\w-])")
# A question about the code itself, and not about what the agency took
_ASKS_CVC_RE = re.compile(
    rf"(?<!\w)(?:[on]o?|do|ao|el|del|al|meu|seu|teu|mi|su|tu|my|your)\s+{_CVC}"
    rf"|\A(?!.*(?<!\w)(?:quant[oa]s?|cu[áa]nt[oa]s?|how\s+(?:much|many)|pre[çc]o|precio|price|valor|cust\w+|cost\w*)(?!\w)).*{_THE_CVC}",
    re.IGNORECASE | re.DOTALL,
)

# The number of a card has from 13 to 19 digits, and how it begins goes with how long it is
_CARD_DIGITS_RE = re.compile(
    r"(?:2[2-7]|[3-6]\d)\d{14}|4\d{12}|4\d{18}|3[0689]\d{12}|3[47]\d{13}|(?:3[05689]|5[06-9]|6\d)\d{15,17}"
    r"|(?:50(?:18|20|38)|5893|6304|6759|676[1-3])\d{9,11}"
)
_CARD_SPACES = ({4, 8, 12, 16}, {4, 10}, {4, 7, 10})  # after how many digits it may have a sign
_DIGITS_RE = re.compile(r"\d+(?:(?:[^\w$€£]|_){1,4}\d+)*")
# A number that says what it is may be as long as a card
_OTHER_NUMBER_RE = re.compile(
    r"(?:(?<!\w)(?:barras|bar\s?code|ean|gtin|isbn|upc|cnpj|rastre(?:io|o|amento)|seguimiento|tracking|processo|proceso|protocolo"
    rf"|tel(?:efone|[ée]fono)?|phone|celular|whatsapp)(?:\s+(?:{_IS}|n[ºo°]?|n[úu]mero|number))*[\s:.#º°-]*|wa\.me/|\+)\Z", re.IGNORECASE,
)


def _meant(text: str) -> str:
    """The same text, where a code that everybody may know is an item, and the CVC of a card has its other name."""
    lines = text.split("\n")
    for place, line in enumerate(lines):
        if not _OPENS_RE.search(line):
            line = _PUBLIC_RE.sub("item", line)
            line = line if _CAME_RE.search(line) else _WHICH_ONE_RE.sub("item", line)
        lines[place] = re.sub(r"[^.;!?]+", lambda part: _CARD_CVC_RE.sub("cvv", part[0]) if _CARD_WORD_RE.search(part[0]) else part[0], line)
    return "\n".join(lines)


def _has_card_code(text: str) -> bool:
    """Whether a CVC has its number beside it, and its line is about a card or says when it expires.

    With three digits, which is less than a trip costs, any other line may have the card, or a month and a year.
    """
    if _SHORT_CVC_RE.search(text) and (_CARD_WORD_RE.search(text) or _MONTH_AND_YEAR_RE.search(text)):
        return True
    for line in text.split("\n"):
        the_cvc = _THE_CVC_IS_RE.search(line)
        if the_cvc and _CARD_WORD_RE.search(line) or (the_cvc or _A_CVC_IS_RE.search(line)) and _EXPIRES_RE.search(line):
            return True
    return False


def _has_card(text: str) -> bool:
    """Whether there is the number of a card, with any sign between its groups."""
    for run in _DIGITS_RE.finditer(text):
        parts = re.split(r"(\D+)", run[0])
        groups, signs = parts[::2], parts[1::2]
        for first in range(len(groups)):
            for end in range(first + 1, min(first + 5, len(groups)) + 1):
                number, inside = "".join(groups[first:end]), signs[first:end - 1]
                places = set(accumulate(map(len, groups[first:end - 1])))
                if not (_CARD_DIGITS_RE.fullmatch(number) and _is_card(number) and any(places <= each for each in _CARD_SPACES)):
                    continue
                # Not a part of a longer number, such as the one of an invoice, nor two telephones
                sides = (groups[max(first - 2, 0):first], signs[max(first - 2, 0):first]), (groups[end:end + 2], signs[end - 1:end + 1])
                longer = any([len(group) for group in near] == [4, 4] and set(between) <= set(inside) for near, between in sides)
                pair = len(inside) == 3 and inside[0] == inside[2] != inside[1] and "-" in inside[0] and re.search(r"[,/;]", inside[1])
                before = text[:run.start() + len("".join(parts[:2 * first]))][-40:]
                named = len(number) not in (15, 16) and _OTHER_NUMBER_RE.search(before) and not _CARD_WORD_RE.search(text)
                if not (longer or pair or named):
                    return True
    return False


def _is_card(number: str) -> bool:
    """Whether the last digit is the one that the others ask for, as in the number of every card."""
    digits = [int(digit) for digit in reversed(number)]
    return sum(digits[::2] + [sum(divmod(2 * digit, 10)) for digit in digits[1::2]]) % 10 == 0


def asks_for_secret(question: str) -> bool:
    """Even an ordinary word can be a password when an agent asks for one."""
    question = unicodedata.normalize("NFKC", question)
    text = _meant("".join(c for c in question if unicodedata.category(c) != "Cf"))
    return bool(re.search(rf"{_ANY}|{_CARD}|{_CVC}|{_CARD_WORD}|"
                          r"\b(?:credenciais|credencial(?:es)?|credentials?|passphrases?|2fa|mfa|secreto[s]?|"
                          r"[th]?otp|sms|authenticator|autenticador(?:es)?|one[ -]?time|two[ -]?factor|"
                          r"(?:double|duplo|doble|segundo) (?:factor|fator)|d[íi]gitos?|digits?|"
                          r"frase de recupera(?:ção|ción)|recovery phrase|access pass|api[ -]?keys?)\b", text, re.IGNORECASE))


def looks_like_access_code(text: str) -> bool:
    """A short numeric reply on its own may be a one-time code, even without a cue in the question."""
    compact = "".join(c for c in unicodedata.normalize("NFKC", text)
                      if unicodedata.category(c) != "Cf" and not c.isspace() and c not in "-.‐‑–—")
    return len(compact) >= 3 and compact.isdecimal()


def looks_secret(text: str, asked: str = "", *, kept: bool = True) -> bool:
    """Whether the words of the owner seem to have a password, a code, a key or the number of a card.

    What is ``kept`` goes to a repository, so this is stricter than the audit, and only here:
    a sentence that is refused can be written in another way. A number without a
    word for it says nothing, unless it answers a question about a code.
    """
    text = "".join(char for char in text if unicodedata.category(char) != "Cf")  # signs that nobody sees
    if scan_secrets(text) or _has_card(text) or _has_card_code(text):
        return True
    text, asked = _meant(text), _meant(asked)
    # What was asked says what a number is. A date or a price opens nothing.
    alone = re.sub(r"\A(?:(?:it\s+)?is|it['’]s|[ée]|es)\s+|[\s.!]+\Z", "", text, flags=re.IGNORECASE)
    asks_card = re.search(_CARD, asked, re.IGNORECASE) or _ASKS_CVC_RE.search(asked)
    for asks, number in ((re.search(_ANY, asked, re.IGNORECASE), _NUMBER), (asks_card, _CARD_NUMBER)):
        if asks and re.fullmatch(number, alone) and not _DATE_OR_PRICE_RE.fullmatch(alone):
            return True
    if kept:  # Also among other words, which may say that a number is something else
        others = re.sub(r"\S+", lambda part: "·" if _DATE_OR_PRICE_RE.fullmatch(part[0]) else part[0], _SAYS_WHAT_IT_IS_RE.sub("·", text))
        if asks_card and re.search(_CARD_NUMBER, others, re.IGNORECASE):
            return True
        if re.search(_STRONG, asked, re.IGNORECASE) and _NOW_IS_RE.search(others):
            return True
        value = asked if _ASKS_VALUE_RE.search(asked) else _WORK_WITH_RE.sub("·", asked)
        if not (re.search(_STRONG, value, re.IGNORECASE) or _OPENS_RE.search(value)):
            others = _YEAR_OR_REQUEST_RE.sub("·", others)
        if re.search(_ANY, value, re.IGNORECASE) and re.search(_NUMBER, others):
            return True
    return any(not _DATE_OR_PRICE_RE.fullmatch(found["value"]) for pattern in _SECRET_RES for found in pattern.finditer(text))


# --- one answer ---------------------------------------------------------------


class Refused(ValueError):
    """An answer that is not taken. The page has words for each ``code``."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code = status, code


@dataclass
class Entry:
    """One answer, as it is kept on the disk.

    ``state`` is ``saved`` while it waits, ``in_wiki`` once the approved branch
    has it, ``undoing`` while its line has to go out, and ``refused`` when it did
    not go in, with the ``problem``. One that could not be undone is ``in_wiki``
    with the ``problem``, until the owner puts it away. One that was answered again
    while it was being sent is ``replaced``. ``sent`` is when the remote was last
    offered the line, and it is 0 when the approved branch surely does not have it.
    ``base`` is the commit under it then.
    """

    key: str
    code: str
    title: str
    mark: str
    line: str
    label: str
    day: str | None
    time: str | None
    text: str
    at: str
    queued: float
    state: str = "saved"
    sent: float = 0.0
    base: str = ""
    problem: str | None = None
    in_wiki_at: str | None = None


def _read_request(request: dict[str, Any]) -> tuple[str, str, str, Answered]:
    """The key, the code, the mark and the answer in what the page sent. No other field is taken."""
    fields = {name: request.get(name) or "" for name in ("key", "code", "mark", "label", "day", "time", "text")}
    if set(request) - set(fields) or not all(isinstance(value, str) for value in fields.values()):
        raise Refused(400, "bad_request", "an answer has key, code, mark, label, day, time and text, and all of them are text")
    label, text = clean_text(fields["label"]), clean_text(fields["text"])
    if not KEY_RE.fullmatch(fields["key"]) or not fields["code"] or not (label or text):
        raise Refused(400, "bad_request", "an answer needs a UUID as its key, the code of an item, and a label or a text")
    if len(text) > TEXT_LIMIT or len(label) > LABEL_LIMIT:
        raise Refused(422, "too_long", f"a text has up to {TEXT_LIMIT} characters, and a label up to {LABEL_LIMIT}")
    try:
        day = dt.date.fromisoformat(fields["day"]) if fields["day"] else None
        hour = dt.time.fromisoformat(fields["time"]).replace(second=0, microsecond=0, tzinfo=None) if fields["time"] else None
    except ValueError:
        raise Refused(400, "bad_request", "use a day such as 2026-03-18 and an hour such as 17:40") from None
    return fields["key"], fields["code"], fields["mark"], Answered(at=dt.datetime.min, label=label, day=day, time=hour, text=text)


# --- the lines of a page ------------------------------------------------------


def change_page(page: str, changes: list[tuple[int, Entry]], language: str) -> tuple[str, dict[str, str]]:
    """The page with each answer put in, or taken out, of the item in that line, and why some were not.

    After each change the page is read again. All the items have to be the same,
    but for the history of that one.
    """
    today = dt.date.today()

    def read(text: str) -> list[ListItem]:
        return read_request_list(text, language=language, page_date=today).items

    items, refused = read(page), {}
    places = {item.line: index for index, item in enumerate(items)}
    for number, entry in changes:
        if number not in places:
            refused[entry.key] = "gone"
            continue
        index = places[number]
        lines, history = page.split("\n"), [[record.raw for record in item.history] for item in items]
        if entry.state == "saved":
            at, indent = items[index].next_answer
            end = "\r" if lines[at - 2].endswith("\r") else ""
            lines.insert(at - 1, f"{' ' * indent}- {entry.line}{end}")
            history[index].append(entry.line)
        else:
            found = [place for place, raw in enumerate(history[index]) if raw == entry.line]
            if not found:
                refused[entry.key] = "absent"
                continue
            if any(record.handled for record in items[index].history[found[-1]:]):
                refused[entry.key] = "handled"
                continue
            if is_answer_line(lines.pop(items[index].history[found[-1]].line - 1)):
                del history[index][found[-1]]
        changed = "\n".join(lines)
        after = read(changed)
        if without_answers(after) == without_answers(items) and [[record.raw for record in item.history] for item in after] == history:
            page, items = changed, after
        else:
            refused[entry.key] = "unplaced"
    return page, refused


# --- the service --------------------------------------------------------------


class Answers:
    """What waits, the thread that sends it, and the list of the day with it.

    ``pages`` is the revision that the page shows. It is read while the desk has no
    copy of the approved branch of its own, or has one that cannot be read, and then
    the list may be an old one.
    """

    def __init__(self, root: Path, pages: RevisionFolder | None, folder: Path | None = None) -> None:
        if fcntl is None:
            raise GitProblem("system", "answers need macOS or Linux")
        folder = folder or state_folder(load_config(root).repo_id)
        self.clone = Clone(root, folder / "wiki.git", pages.ref if pages else None)
        private_folder(folder)
        self.sessions = Sessions(folder)
        self._file = folder / "answers.json"
        self._lock = open(folder / "lock", "a", encoding="ascii")
        try:
            fcntl.flock(self._lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._lock.close()
            raise GitProblem("other_desk", "another desk of this computer already records the answers of this wiki") from None
        self.clone.tidy()
        self._facts = repository_facts(root)
        self._entries = self._load()
        # The first lock is of the pages and the second of the entries. Whoever needs both takes them in this order.
        self._reading, self._bell = threading.RLock(), threading.Condition()
        self._known: tuple[Any, dict[str, dict[str, Any]]] = (None, {})
        self._config = WikiConfig()
        self.problem: GitProblem | None = None
        self._failures, self._not_before = 0, 0.0
        self._download_success: str | None = None
        self._downloading = False
        self._asked, self._again, self._downloaded, self._looks = True, False, 0.0, 0
        self._closing, self._thread = False, threading.Thread(target=self._work, name="desk-answers", daemon=True)
        self._person: Any = pages
        self._pages, self._own = self._person, RevisionFolder(self.clone.path, self.clone.ref)
        self._own.root = self.clone.path  # also when it is a link now, because the person will take it away
        with contextlib.suppress(GitProblem):
            self._own_pages()

    def start(self) -> None:
        self._thread.start()

    def close(self) -> None:
        with self._bell:
            self._closing = True
            self._bell.notify_all()
        if self._thread.is_alive():
            self._thread.join(timeout=2)
        self._person.close()
        self._own.close()
        self._lock.close()

    # -- the disk --------------------------------------------------------------

    def _load(self) -> dict[str, Entry]:
        if not self._file.exists():
            return {}
        try:
            entries = [Entry(**row) for row in json.loads(self._file.read_text(encoding="utf-8"))["answers"]]
        except (OSError, ValueError, TypeError, KeyError) as error:
            raise GitProblem("state", f"{self._file} cannot be read, and it may have answers: move it to begin again") from error
        for entry in entries:
            if entry.state != "in_wiki":
                entry.queued = 0.0  # what waited while the desk was closed has waited enough
        old = time.time() - KEPT_DAYS * 86400
        return {entry.key: entry for entry in entries if entry.state != "in_wiki" or entry.queued > old}

    def _save(self, entries: dict[str, Entry] | None = None) -> None:
        """Write the entries. New ones count only after the disk has them."""
        entries = self._entries if entries is None else entries
        rows = [asdict(entry) for entry in entries.values()]
        write_private(self._file, json.dumps({"answers": rows}, ensure_ascii=False, indent=1))
        self._entries = entries

    # -- the pages -------------------------------------------------------------

    def _own_pages(self) -> None:
        """Read the copy of the desk from now on, as it was last downloaded."""
        with self._reading:
            try:
                self._own.refresh()
            except RevisionError as error:
                raise GitProblem("failed", str(error)) from error
            self._pages = self._own

    def _refresh(self) -> None:
        """Bring the pages to the last download. When they cannot be read, the page has the ones of the person.

        The thread is told once, and makes the copy again. Without the network it cannot, and so the copy is tried
        again at every reading. Only the page is read in this way: what is sent never is.
        """
        try:
            self._own_pages()
        except GitProblem:
            if self._pages is self._own:
                self._pages = self._person
                with self._bell:
                    self._asked = True
                    self._bell.notify_all()
            self._pages.refresh()

    def _own_lines(self) -> frozenset[str]:
        with self._bell:
            return frozenset(entry.line for entry in self._entries.values() if entry.sent)

    def _build(self, own: frozenset[str], texts: dict[str, str] | None = None, **options: Any) -> dict[str, Any]:
        commit, commit_at = self._pages.short_commit()
        facts: RepositoryFacts = replace(self._facts, commit=commit, commit_at=commit_at, behind=0)
        return build_today(self._pages.path, repository=facts, own_answers=own, texts=texts, **options)

    def _index(self) -> dict[str, dict[str, Any]]:
        """The items of the pages, by code. Our own lines do not change their marks."""
        with self._reading:
            own = self._own_lines()
            if self._known[0] is None or self._known[0][0] != self._pages.commit:
                self._config = load_config(self._pages.path)
            # The day where the owner is, as the list counts it, and not the one of this machine (kit issue #563).
            version = self._pages.commit, own, self._now().date()
            if self._known[0] != version:
                items = self._build(own, with_sources=False)["items"]
                self._known = version, {item["code"]: item for item in items}
            return self._known[1]

    def _compose(self, entries: list[Entry]) -> tuple[dict[str, str], dict[str, str]]:
        """The pages with these answers put in or taken out, and why an answer could not be."""
        with self._reading:
            index, refused = self._index(), {}
            changes: dict[str, list[tuple[int, Entry]]] = {}
            for entry in entries:
                item = self._find(entry, index) if entry.state == "undoing" else index.get(entry.code)
                if item is None and entry.code in index and not any(_since(entry, other) for other in index.values()):
                    refused[entry.key] = "absent"  # its item is there, and nobody has the line
                elif item is None or item["kind"] == "action":
                    refused[entry.key] = "gone"
                elif entry.state == "saved" and item["mark"] != entry.mark:
                    refused[entry.key] = "changed"
                else:
                    changes.setdefault(item["page"]["path"], []).append((item["page"]["line"], entry))
            pages = {}
            for path, places in changes.items():
                before = (self._pages.path / path).read_bytes().decode("utf-8", "surrogateescape")
                pages[path], why = change_page(before, places, self._config.language)
                refused.update(why)
            return pages, refused

    def read(self) -> dict[str, Any]:
        """The list of the day from the approved branch, with what is still on its way there."""
        with self._bell:
            if time.time() - self._downloaded >= DOWNLOAD_SECONDS and self._thread.is_alive():
                looks, self._asked = self._looks, True
                self._bell.notify_all()
                self._bell.wait_for(lambda: self._looks > looks, timeout=READ_WAIT_SECONDS)
        with self._reading:
            self._refresh()
            waiting = self._waiting("saved", "undoing")
            pages, _refused = self._compose(waiting)
            texts = {
                path: text.encode("utf-8", "surrogateescape").decode("utf-8", "replace").replace("\r\n", "\n")
                for path, text in pages.items()
            }
            day = self._build(self._own_lines() | {entry.line for entry in waiting}, texts)
            day["content"]["downloaded_at"] = self._download_success
            for item in day["items"]:
                if asks_for_secret(f"{item['title']} {item['question']}"):
                    item["private"] = True  # what is typed there is never kept on the disk of the browser
            return day

    def look(self, read: Callable[[RevisionFolder, RepositoryFacts], dict[str, Any]]) -> dict[str, Any]:
        """Read something else from the same pages as the list, without asking for another download."""
        with self._reading:
            self._refresh()
            commit, commit_at = self._pages.short_commit()
            return read(self._pages, replace(self._facts, commit=commit, commit_at=commit_at, behind=0))

    # -- what the page asks for ------------------------------------------------

    def _waiting(self, *states: str) -> list[Entry]:
        with self._bell:
            return [replace(entry) for entry in self._entries.values() if entry.state in states]

    def _find(self, entry: Entry, index: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
        """The item with this answer: the one that was answered, also when an agent gave it another code.

        Then only its title says so. When two items have the title, or the one that has it
        got the same answer on its own, there is no telling and none is chosen.
        """
        item = index.get(entry.code)
        if item is None or not _since(entry, item):
            named = [other for other in index.values() if other["title"] == entry.title]
            with self._bell:
                own = {other.code for other in self._entries.values() if other.line == entry.line and other.key != entry.key}
            item = named[0] if len(named) == 1 and named[0]["code"] not in own else None
        return item if item and _since(entry, item) else None

    def _open_to_undo(self, entry: Entry, index: dict[str, dict[str, Any]]) -> bool:
        """Whether the item still has this answer, and no agent handled it."""
        item = self._find(entry, index)
        return item is not None and all(row["kind"] == "answered" for row in _since(entry, item))

    def _now(self) -> dt.datetime:
        """The minute, where the owner is."""
        now = in_zone(dt.datetime.now(dt.timezone.utc), owner_zone(self._config.today["timezone"]))
        return now.replace(second=0, microsecond=0, tzinfo=None)

    def add(self, request: dict[str, Any]) -> None:
        """Keep an answer on the disk. It takes the place of another one to the same item that was not sent."""
        key, code, mark, answered = _read_request(request)
        with self._reading:
            self._refresh()
            item = self._index().get(code)
            answered = replace(answered, at=self._now())
            line = write_answer(answered, self._config.language)
            asked = f"{item['title']} {item['question']} {answered.label}" if item else answered.label
            if looks_secret(answered.text, asked) or looks_secret(f"{answered.label} {answered.text}") or scan_secrets(line):
                raise Refused(422, "secret", "this looks like a password or a code, and it was not kept")
            day, hour = answered.day and answered.day.isoformat(), answered.time and f"{answered.time:%H:%M}"
            with self._bell:
                if (known := self._entries.get(key)) and known.state != "refused":
                    same = (code, answered.label, day, hour, answered.text) == (known.code, known.label, known.day, known.time, known.text)
                    if same and known.state in ("saved", "in_wiki"):
                        return
                    raise Refused(409, "repeated_key", "another answer, or one that was taken back, already has this key")
            if not self._config.today["answers"]:
                raise Refused(409, "read_only", "answers are off in the approved branch")
            if item is None:
                raise Refused(409, "gone", "this item is no longer on the list")
            if item["kind"] == "action":
                raise Refused(409, "action_only", "this item is only the page of an action: answer in the conversation")
            if item["mark"] != mark:
                raise Refused(409, "changed", "the item changed, and the answer was not kept")
            if answered.label in LEAVE_UNTIL.values() and (answered.day is None or answered.day < answered.at.date()):
                raise Refused(422, "past_day", "an item is left until today or a day to come")
            entry = Entry(
                key=key, code=code, title=item["title"], mark=mark, line=line, label=answered.label, day=day, time=hour,
                text=answered.text, at=answered.at.isoformat(timespec="minutes"), queued=time.time(),
            )
            with self._bell:
                entries = dict(self._entries)
                for old in self._entries.values():
                    if old.code == code and (old.state == "saved" or old.problem):
                        _drop(entries, old, "replaced")
                self._go_on({**entries, key: entry})

    def undo(self, request: dict[str, Any]) -> None:
        """Take an answer back: from the disk, or from the approved branch with one more commit.

        One with a problem was already told, and to undo it is to put the problem away.
        """
        key = request.get("key")
        with self._reading:
            self._refresh()
            index = self._index()
            with self._bell:
                entry = self._entries.get(key) if set(request) == {"key"} and isinstance(key, str) else None
                if entry is None:
                    raise Refused(404, "unknown", "no answer of this desk has this key")
                if entry.state == "in_wiki" and not entry.problem and not self._open_to_undo(entry, index):
                    if self._find(entry, index) is None:
                        raise Refused(409, "gone", "the item with this answer is no longer on the list")
                    raise Refused(409, "handled", "an agent already handled it: answer it again")
                if entry.state != "undoing":
                    entries = dict(self._entries)
                    _drop(entries, entry, "undoing")
                    self._go_on(entries)

    def retry(self) -> None:
        """Send now what waits, also after a try that is failing now."""
        with self._bell:
            self._again = True
            self._go_on({key: replace(entry, queued=0.0) if entry.state in TO_SEND else entry for key, entry in self._entries.items()})

    def _go_on(self, entries: dict[str, Entry]) -> None:
        """Whatever the person does is a reason to try again, even after a problem that stopped it."""
        self._save(entries)
        self.problem, self._not_before = None, 0.0
        self._bell.notify_all()

    def status(self) -> dict[str, Any]:
        """Each answer that is not in the wiki yet, and each one there that can still be taken back, or could not be."""
        with self._reading:
            # Sample before reading the revision. A download ending during
            # this call can cause one extra poll, never a missed completion.
            with self._bell:
                checking = self._downloading or self._asked and self._thread.is_alive()
            self._refresh()
            index = self._index()
            commit, state = self._pages.short_commit()[0], None
            if self._pages is self._person:
                state = "old" if self._looks or self.problem or self.clone.ready else "downloading"
        with self._bell:
            rows = [
                {name: getattr(entry, name) for name in (
                    "key", "title", "label", "day", "time", "text", "at", "state", "problem", "in_wiki_at",
                )} | {
                    "code": item["code"] if (item := self._find(entry, index)) else entry.code,  # an agent may have changed it
                    "undo": entry.state in ("saved", "refused") or entry.state == "in_wiki" and not entry.problem,
                }
                for entry in self._entries.values()
                if entry.state in ("saved", "refused", "undoing")
                or entry.state == "in_wiki" and (entry.problem or self._open_to_undo(entry, index))
            ]
            problem = self.problem and {
                "code": self.problem.code, "message": str(self.problem), "stopped": self.problem.code in STOPS,
            }
        waiting = sum(row["state"] in ("saved", "undoing") for row in rows)
        status = {"commit": commit, "list": state, "waiting": waiting, "problem": problem, "answers": rows}
        if checking:
            status["checking"] = True
        return status

    # -- the way to the approved branch ----------------------------------------

    def _download(self) -> str:
        with self._bell:
            self._downloading = True
            self._downloaded = time.time()
        try:
            commit = self.clone.download()
            self._own_pages()
            self._download_success = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
            return commit
        finally:
            with self._bell:
                self._downloading = False
                self._looks += 1
                self._bell.notify_all()

    def send(self) -> None:
        """Put in the approved branch what waits. It may move meanwhile, and then this begins again on top of it."""
        for _try in range(MOVED_TRIES):
            parent = self._download()
            batch, pages = self._prepare()
            if not batch:
                return
            commit = self.clone.commit(parent, pages, _message(batch))
            if commit != parent:
                others = only_answers(self.clone.path, f"{parent}..{commit}")[2]
                if others:
                    raise GitProblem("failed", f"the commit would change more than answers: {', '.join(others)}")
                if not self._offered(batch, parent):
                    continue  # one of them was taken back meanwhile
                try:
                    taken = self.clone.push(commit)
                except GitProblem as problem:
                    if problem.code in STOPS:  # any other may have left the commit there
                        self._offered(batch)
                    raise
                if not taken:
                    self._offered(batch)
                    continue
                self._download()
            if not self.clone.has(commit):
                raise GitProblem("offline", "the approved branch does not have the answers yet")
            return self._confirm(batch)
        raise GitProblem("busy", f"the approved branch moved {MOVED_TRIES} times while the answers were being sent")

    def _prepare(self) -> tuple[list[Entry], dict[str, bytes]]:
        """What goes now, and the pages with it. What cannot go says why, and does not hold the others."""
        if not self._waiting(*TO_SEND):
            return [], {}
        held = False
        with self._reading:
            self._own_pages()
            self._index()
            if not self._config.today["answers"]:
                raise GitProblem("off", "answers are off in the approved branch")
            waiting = self._waiting(*TO_SEND)
            there = self.clone.recorded(entry.key for entry in waiting)
            late = {entry.key for entry in waiting if self._may_arrive(entry)}
            with self._bell:
                for entry in [self._entries[found.key] for found in waiting if found.key in self._entries]:
                    if there.get(entry.key) and entry.state in ("saved", "replaced"):
                        self._in_wiki(entry)
                    elif entry.key in late:
                        held = held or entry.state == "replaced"
                    elif entry.state == "replaced":
                        del self._entries[entry.key]
                    elif entry.state == "saved":
                        entry.sent = 0.0
                self._save()
            waiting = self._waiting("saved", "undoing")
            pages, refused = self._compose(waiting)
            with self._bell:
                for old in waiting:
                    entry, why = self._entries.get(old.key), refused.get(old.key)
                    if entry is None or why is None or entry.state != old.state:
                        continue
                    nowhere = why in ("absent", "gone")
                    if entry.state == "saved":
                        entry.state, entry.problem, entry.sent = "refused", why, 0.0  # the branch moved, so no push can bring it
                    elif nowhere and entry.key not in there and entry.key in late:
                        held = True
                    elif why == "absent" or nowhere and not there.get(entry.key):
                        del self._entries[entry.key]
                    else:
                        entry.state, entry.problem = "in_wiki", why
                self._save()
        going = [entry for entry in waiting if entry.key not in refused]
        if held and not going:
            raise GitProblem("late", "an answer that was taken back may still arrive in the approved branch")
        return going, {path: text.encode("utf-8", "surrogateescape") for path, text in pages.items()}

    def _may_arrive(self, entry: Entry) -> bool:
        """Whether a push that did not say how it ended can still put this answer in the approved branch.

        The remote takes a commit only while the branch is at the one under it. After the
        branch went on from there, that push can do nothing.
        """
        return entry.sent >= time.time() - LATE_SECONDS and not (entry.base and self.clone.went_on(entry.base))

    def _offered(self, batch: list[Entry], base: str = "") -> bool:
        """Note on the disk that the remote may have these answers on top of ``base``, or that it surely did not take them.

        ``False``: they are others now.
        """
        with self._bell:
            now = [self._entries.get(entry.key) for entry in batch]
            if base and any(entry is None or entry.state != old.state for entry, old in zip(now, batch)):
                return False
            for entry, old in zip(now, batch):
                if entry and old.state == "saved":
                    entry.sent, entry.base = (time.time(), base) if base else (old.sent, old.base)
            self._save()
            return True

    def _confirm(self, batch: list[Entry]) -> None:
        with self._bell:
            for old in batch:
                entry = self._entries.get(old.key)
                if entry and old.state == "undoing":
                    del self._entries[old.key]
                elif entry and entry.state in ("saved", "replaced"):
                    self._in_wiki(entry)
            self._save()

    def _in_wiki(self, entry: Entry) -> None:
        entry.state, entry.sent, entry.problem = "in_wiki", time.time(), None
        entry.in_wiki_at, entry.queued = self._now().isoformat(timespec="minutes"), time.time()

    # -- the thread ------------------------------------------------------------

    def _due(self) -> float:
        """When to send: soon after the last answer, and not long after the first."""
        queued = [entry.queued for entry in self._entries.values() if entry.state in TO_SEND]
        if not queued:
            return float("inf")
        return max(self._not_before, min(max(queued) + QUIET_SECONDS, min(queued) + LONGEST_SECONDS))

    def _work(self) -> None:
        while True:
            with self._bell:
                while not (self._closing or self._asked or self._due() <= time.time()):
                    now = time.time()
                    self._bell.wait(None if self._due() == float("inf") else min(self._due() - now, AWAKE_SECONDS))
                    if time.time() - now > 60:
                        self._failures = 0  # the computer slept: the network may come back soon
                if self._closing:
                    return
                sending = self._due() <= time.time()
            self.attempt(self.send if sending else self._download, sending)

    def attempt(self, step: Callable[[], Any], sending: bool = True) -> None:
        """Send or download, and note what went wrong and when to try again."""
        self._asked = self._again = False  # whoever asks from here on is about the next try, because this one may have failed already
        problem, mended = _try(step), []
        if problem and problem.code in ("failed", "offline"):
            problem = _try(lambda: mended.append(self.clone.mend())) or (_try(step) if mended[0] else problem)
        with self._bell:
            if problem and self._again:
                self._asked = True  # the next try begins now, and only that one says what is wrong
            elif problem:
                self._failures = 1 if problem.code == "late" else self._failures + 1  # the remote answers, so it is asked soon
                pause = min(LONGEST_PAUSE_SECONDS, 15 * 2 ** self._failures)
                self._not_before = float("inf") if problem.code in STOPS else time.time() + pause
                self.problem = problem
            elif sending or not self._waiting(*TO_SEND) or not self.problem or self.problem.code not in STOPS:
                self._failures, self._not_before, self.problem = 0, 0.0, None
            self._bell.notify_all()


def _try(step: Callable[[], Any]) -> GitProblem | None:
    """Do it, and return what went wrong."""
    try:
        step()
    except GitProblem as problem:
        return problem
    except Exception as error:  # an answer waits on the disk, and whoever started the desk sees the defect
        traceback.print_exc(file=sys.stderr)
        return GitProblem("failed", str(error) or type(error).__name__)
    return None


def _drop(entries: dict[str, Entry], entry: Entry, state: str) -> None:
    """Forget an answer that no commit had. Any other waits, because its line may be in the approved branch.

    One that could not be undone stays there, and only its problem goes away.
    """
    if entry.state == "in_wiki" and entry.problem:
        entries[entry.key] = replace(entry, problem=None)
    elif entry.sent:
        entries[entry.key] = replace(entry, state=state, queued=time.time(), problem=None)
    else:
        del entries[entry.key]


def _message(batch: list[Entry]) -> str:
    trailers = [f"{KEY_TRAILER if entry.state == 'saved' else UNDONE_TRAILER}: {entry.key}" for entry in batch]
    return "\n".join([SUBJECT, "", *trailers, f"{ANSWER_TRAILER}: desk", ""])


def _since(entry: Entry, item: dict[str, Any]) -> list[dict[str, Any]]:
    """The history of the item from this answer on, or nothing when the answer is not there."""
    rows = item["history"]
    same = [place for place, row in enumerate(rows) if row["kind"] == "answered"
            and all(row[name] == getattr(entry, name) for name in ("label", "day", "time", "text", "at"))]
    return rows[same[-1]:] if same else []
