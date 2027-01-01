"""High-confidence secret detectors (API keys, tokens, private keys).

Precision is favoured over recall: each pattern targets a known credential
shape, and the generic assignment rule additionally requires the candidate
value to look random (high Shannon entropy) before reporting.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator

from . import Finding, line_of, redact

_DETECTOR = "secrets"
_CATEGORY = "secret"

# Every rule below runs over each text of the repository, and most of them find
# nothing. A rule therefore states what each of its matches must contain, and its
# pattern runs only where that is present. This saves time and never decides a
# finding: the pattern alone does, over the whole text.
#
# ``re.IGNORECASE`` also takes these four letters for an ASCII one (dotted and
# dotless i, long s, Kelvin sign). A text that has any of them skips the shortcut.
_ASCII_LOOKALIKES = "\u0130\u0131\u017f\u212a"


def _lowered(text: str) -> str | None:
    """The text in lower case, character for character, or ``None`` when it cannot be."""
    if any(letter in text for letter in _ASCII_LOOKALIKES):
        return None
    return text.lower()


def _positions(lowered: str, literals: tuple[str, ...]) -> Iterator[int]:
    for literal in literals:
        found = lowered.find(literal)
        while found >= 0:
            yield found
            found = lowered.find(literal, found + 1)


# (kind, severity, compiled pattern). Order is informative only.
_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "aws_access_key",
        "critico",
        re.compile(r"AKIA[0-9A-Z]{16}"),
    ),
    (
        "google_api_key",
        "critico",
        re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    ),
    (
        "slack_token",
        "critico",
        re.compile(r"xox[baprs]-[0-9A-Za-z-]{10,}"),
    ),
    (
        "jwt",
        "alto",
        re.compile(
            r"eyJ[0-9A-Za-z_\-]{10,}\.[0-9A-Za-z_\-]{10,}\.[0-9A-Za-z_\-]{10,}"
        ),
    ),
    (
        "pem_private_key",
        "critico",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |)PRIVATE KEY-----"),
    ),
    (
        "github_token",
        "critico",
        re.compile(r"(?:gh[opsur]_[0-9A-Za-z]{36}|github_pat_[0-9A-Za-z_]{22,})"),
    ),
    (
        "bearer_token",
        "alto",
        re.compile(r"(?i)bearer\s+[0-9A-Za-z._\-]{20,}"),
    ),
    # Anthropic comes before OpenAI: 'sk-ant-...' would also match the OpenAI pattern.
    (
        "anthropic_api_key",
        "critico",
        re.compile(r"\bsk-ant-[0-9A-Za-z_\-]{20,}"),
    ),
    (
        "openai_api_key",
        "critico",
        # alphanumeric body (no '-') so we do not match hyphenated slugs; excludes ant-.
        # The newer keys say their kind and may have '-' and '_', and a slug has no capitals with digits.
        re.compile(r"\bsk-(?:(?!ant-)(?:proj-)?[0-9A-Za-z]{20,}"
                   r"|(?:proj|svcacct|admin)-(?=[0-9A-Za-z_-]*[0-9])(?=[0-9A-Za-z_-]*[A-Z])[0-9A-Za-z_-]{20,})"),
    ),
    (
        "stripe_secret_key",
        "critico",
        re.compile(r"\bsk_(?:live|test)_[0-9A-Za-z]{16,}"),
    ),
    # Credential embedded in a connection URL: a user and password before the "@" (finding 8).
    (
        "connection_string_credential",
        "critico",
        re.compile(r"\b[a-z][a-z0-9+.\-]{1,}://[^\s:/@]{1,}:[^\s:/@]{3,}@"),
    ),
]

# What each match of these patterns contains, exactly as written in the text. The
# others start with a literal of their own, which ``re`` already looks for first.
_PATTERN_NEEDS: dict[str, re.Pattern[str]] = {
    "anthropic_api_key": re.compile(r"sk-ant-"),
    "openai_api_key": re.compile(r"sk-"),
    "stripe_secret_key": re.compile(r"sk_(?:live|test)_"),
    "connection_string_credential": re.compile(r"://[^\s:/@]+:[^\s:/@]{3,}@"),
}

# Identifier on the left of the assignment + (optional quote) + delimiter +
# value. Accepts the FULL identifier (e.g. MY_PASSWORD, db_password,
# AWS_SECRET_ACCESS_KEY) and the quoted JSON/YAML key ("password": ...).
# The "is it a credential?" decision is made by testing a keyword in the name
# (below): '\b' next to '_' let MY_PASSWORD= escape (finding 5) and the closing
# quote broke the match of "password": ... (finding 6).
_ASSIGNMENT_RE = re.compile(
    r"""(?ix)
    (?P<name>[A-Za-z][A-Za-z0-9_.\-]*)   # left-hand identifier
    ['"]?\s*[:=]\s*                        # optional closing quote + delimiter
    ['"]?(?P<value>[^\s'"]+)               # optional opening quote + value
    """
)
# `Secretaria:` and `Secretary:` name an office or a person.
_CREDENTIAL_KEYWORD_RE = re.compile(
    r"(?i)(?:api[_-]?key|secret(?!ar(?:y|i[aeo]))|token|senha|password|passwd|pwd|"
    r"client[_-]?secret|refresh[_-]?token|access[_-]?key|private[_-]?key)"
)

# `token_env: EXAMPLE_ACCESS_TOKEN` names the variable that has the token. Parts with more digits may be a token.
_VARIABLE_NAME_RE = re.compile(r"[A-Z]+\d{0,2}(?:_(?:[A-Z]+\d{0,2}|\d{1,2}))+")

# Every credential keyword contains one of these, and the rest of the assignment
# follows it: from there the name, the delimiter and the value read the same.
_CREDENTIAL_LITERALS = ("key", "secret", "token", "senha", "passw", "pwd")
_ASSIGNMENT_REST_RE = re.compile(
    r"""(?i)[A-Za-z0-9_.\-]*['"]?\s*[:=]\s*['"]?(?P<value>[^\s'"]+)"""
)

# Entropy thresholds for the generic assignment rule. Tuned so random hex/base64
# blobs trip the rule but ordinary words/sentences do not.
_MIN_VALUE_LEN = 16
_MIN_ENTROPY_BITS_PER_CHAR = 3.0

# The value of a generic credential is a TOKEN: alphanumeric + base64url (no
# '.', '/', parentheses, spaces). This rejects code (e.g. `overlap_tokens =
# int(config.llm.get(`) and paths (`/Users/...`), which have 'token'/'key' in the
# name but a value that is not a secret. Tokens with '.'/'/' (JWT, bearer) have
# their own dedicated pattern.
_TOKEN_LIKE_RE = re.compile(r"[A-Za-z0-9_\-+=]+")


def _shannon_entropy(value: str) -> float:
    """Return the Shannon entropy of ``value`` in bits per character."""
    if not value:
        return 0.0
    length = len(value)
    counts: dict[str, int] = {}
    for char in value:
        counts[char] = counts.get(char, 0) + 1
    entropy = 0.0
    for count in counts.values():
        probability = count / length
        entropy -= probability * math.log2(probability)
    return entropy


def _looks_random(value: str) -> bool:
    """Heuristic: long enough and high enough entropy to be a real secret."""
    if len(value) < _MIN_VALUE_LEN:
        return False
    return _shannon_entropy(value) > _MIN_ENTROPY_BITS_PER_CHAR


# --------------------------------------------------------------------------- #
# Credential-file SHAPE detection.
#
# The content-based rules above match on the *value* (a high-entropy token, a
# PEM header, a provider prefix). They miss a whole class of leak: a Google
# credential FILE committed wholesale. ``credentials.json`` / ``token.json``
# were the real gap in this repo's history. We catch them by their structural
# shape -- the diagnostic SET of keys -- rather than by any single value, so a
# leak is flagged even when the embedded token is short or low-entropy.
#
# Two shapes:
#   * Google service-account key: a JSON object whose ``type`` is
#     ``"service_account"`` together with a ``private_key`` and ``client_email``.
#   * OAuth client/token: a JSON object carrying OAuth credential material --
#     ``refresh_token`` / ``access_token`` / ``client_secret`` (with the
#     companion ``client_id``). ``token.json`` and ``client_secret_*.json``.
# --------------------------------------------------------------------------- #

_SERVICE_ACCOUNT_TYPE = "service_account"
# Service-account shape: the literal type marker plus the two fields that make
# it a usable key. All three required so an unrelated {"type": ...} does not fire.
_SERVICE_ACCOUNT_KEYS = ("private_key", "client_email")

# OAuth credential material. ``client_secret`` alone is enough; the live tokens
# (refresh/access) require the ``client_id`` companion so a bare {"access_token":
# "<short>"} from unrelated APIs is less likely to false-positive. Tuned for the
# google-auth ``token.json`` / ``client_secret_*.json`` shapes.
_OAUTH_STRONG_KEYS = ("client_secret",)
_OAUTH_TOKEN_KEYS = ("refresh_token", "access_token")

# Fallback for malformed / partial JSON (truncated paste, trailing comma): the
# key names still betray the shape. Quote-delimited so we match the JSON key,
# not an English sentence that happens to contain the word.
_SERVICE_ACCOUNT_TYPE_RE = re.compile(
    r'"type"\s*:\s*"service_account"'
)
_KEY_PRESENT_RE = {
    key: re.compile(r'"' + re.escape(key) + r'"\s*:')
    for key in (
        "private_key",
        "client_email",
        "client_secret",
        "client_id",
        "refresh_token",
        "access_token",
    )
}


def _redacted_shape_excerpt(kind: str, keys: tuple[str, ...]) -> str:
    """A safe, value-free description of the credential file shape.

    Never echoes any field value -- only the kind and the diagnostic key names,
    so the finding stays shareable.
    """
    return f"{kind}{{{', '.join(keys)}}}"


def _scan_credential_file_shape(text: str) -> list[Finding]:
    """Detect whole Google credential files by their JSON shape.

    Parses ``text`` as JSON when possible; otherwise falls back to quoted-key
    presence so a truncated paste is still caught. At most one finding per shape
    -- excerpts are value-free.
    """
    findings: list[Finding] = []

    obj: object | None
    try:
        obj = json.loads(text)
    except (ValueError, TypeError):
        obj = None

    present: set[str]
    is_service_account: bool
    if isinstance(obj, dict):
        keys = {k for k in obj if isinstance(k, str)}
        present = keys
        is_service_account = obj.get("type") == _SERVICE_ACCOUNT_TYPE
    else:
        # Fallback: scan the raw text for quoted JSON keys / the type marker.
        present = {
            key for key, pat in _KEY_PRESENT_RE.items() if pat.search(text)
        }
        is_service_account = bool(_SERVICE_ACCOUNT_TYPE_RE.search(text))

    if is_service_account and all(k in present for k in _SERVICE_ACCOUNT_KEYS):
        matched = ("type=service_account", *_SERVICE_ACCOUNT_KEYS)
        findings.append(
            Finding(
                kind="google_service_account_key",
                category=_CATEGORY,
                severity="critico",
                line=1,
                excerpt=_redacted_shape_excerpt(
                    "google_service_account_key", matched
                ),
                detector=_DETECTOR,
            )
        )

    has_strong = any(k in present for k in _OAUTH_STRONG_KEYS)
    has_live_token = any(k in present for k in _OAUTH_TOKEN_KEYS)
    has_client_id = "client_id" in present
    if has_strong or (has_live_token and has_client_id):
        matched = tuple(
            k
            for k in (
                "client_id",
                "client_secret",
                "refresh_token",
                "access_token",
            )
            if k in present
        )
        findings.append(
            Finding(
                kind="google_oauth_credentials",
                category=_CATEGORY,
                severity="critico",
                line=1,
                excerpt=_redacted_shape_excerpt(
                    "google_oauth_credentials", matched
                ),
                detector=_DETECTOR,
            )
        )

    return findings


# --------------------------------------------------------------------------- #
# Short-lived access codes and hash-configuration secrets (issue #524).
#
# Invite codes, verification/one-time codes and pairing codes grant access even
# though they are short and low-entropy, so the generic entropy rule misses
# them. Identity-provider hash configurations (for example an auth project's
# `hashConfig`) carry a signer key and salt separator that let an attacker
# verify exported password hashes. Every excerpt here is fully masked: a short
# code would otherwise survive `redact`'s visible edges.
# --------------------------------------------------------------------------- #

_CODE_VALUE = r"(?P<value>[A-Za-z0-9][A-Za-z0-9_\-]{3,127})"
_ACCESS_CODE_ASSIGNMENT_RE = re.compile(
    r"""(?ix)
    (?<![A-Za-z0-9])
    ['"]?(?P<name>
        (?:invit(?:e|ation)|verif(?:y|ication)|confirm(?:ation)?|pairing|one[_-]?time|otp|mfa|2fa)
        [_-]?(?:code|token|pin|key)
      | otp
    )['"]?
    \s*[:=]\s*['"]?""" + _CODE_VALUE
)
# Prose forms in the languages the kit ships (en/pt/es): an English
# "verification code" phrase, a Portuguese "código de verificação" phrase or a
# Spanish "código de invitación" phrase followed by the code itself.
_ACCESS_CODE_PROSE_RE = re.compile(
    r"""(?ix)
    \b(?:
        (?:invite|invitation|verification|confirmation|pairing|one[- ]time|sign[- ]in|login)\s+code
      | c[oó]digo\s+de\s+(?:verifica[cç][aã]o|verificaci[oó]n|convite|invitaci[oó]n|confirma[cç][aã]o|confirmaci[oó]n|pareamento|acesso|acceso)
    )
    \s*(?:is|é|es|[:=#-])?\s*['"`]?""" + _CODE_VALUE
)
# Individualized invite/verification links: a path segment or query value that
# carries the code itself.
_ACCESS_CODE_URL_RE = re.compile(
    r"""(?ix)
    https?://[^\s<>"')\]]*?
    (?:
        /(?:invite|invites|invitation|invitations|join|verify|verification|confirm)/(?P<path>[A-Za-z0-9_\-]{8,})
      | [?&](?:invite(?:_code)?|invitation|invite_token|verification_code|otp|code)=(?P<query>[A-Za-z0-9_\-]{6,})
    )
    """
)
# Many public pages have a number in `?code=`. It is one of them only when the address says of what, and has no word of access.
_PUBLIC_ADDRESS_RE = re.compile(
    r"(?i)https?://[^\s/?#]+/(?:[^\s?#]*[/_.-])?(?:list|search|busca|consult|lookup|product|produt|item|catalog|artic|artigo|news|notic|law|lei(?=s?[/?_.-])|ley"
    r"|norma|cit(?:y|ies)|cidad|ciudad|countr|pais|region|regia|state|estado|municip|station|estac|airport|aeropor|aeropuer|course|curso|subject"
    r"|disciplin|stock|quote|cotac|cotiz|indicator|indicador|series|table|tabela|tabla|dataset|class|postal|zip|cep)")
_ADDRESS_REST_RE = re.compile(r"[^\s<>\"')\]]*")
_ACCESS_ADDRESS_RE = re.compile(
    r"(?i)invit|convi|verif|confirm|activ|ativa|auth|log-?in|sign|entrar|acces|acess|otp|mfa|2fa|pair|join|reset|passw"
    r"|senha|contrase|token|callback|magic|recover|recuper|regist|cadastr|valid|unlock|desbloq|device|dispositiv|enrol|redeem|resgat|redefin|restablec"
    r"|connect|conect|onboard|guest|member|account|conta(?![a-z])|cuenta")
# Where a match of each rule above can start or must pass.
_ACCESS_CODE_NAME_LITERALS = ("invit", "verif", "confirm", "pairing", "one", "otp", "mfa", "2fa")
_ACCESS_CODE_PHRASE_WORDS = ("invite", "invitation", "verification", "confirmation", "pairing",
                             "one-time", "one time", "sign-in", "sign in", "login")
_CODIGO_DE_RE = re.compile(r"digo\s+de\s")
# Hash-configuration secret fields (JSON, YAML or assignment form).
_HASH_CONFIG_FIELD_RE = re.compile(
    r"""(?ix)
    ['"]?(?P<name>signer[_-]?key|salt[_-]?separator|base64[_-]?signer[_-]?key|base64[_-]?salt[_-]?separator)['"]?
    \s*[:=]\s*['"]?(?P<value>[A-Za-z0-9+/_\-]{2,}={0,2})
    """
)


# Values that name a setting or stand in for a code, never an issued code.
_CODE_PLACEHOLDERS = {
    "none", "null", "nil", "empty", "redacted", "example", "sample", "placeholder", "dummy",
    "changeme", "secret", "tbd", "todo", "pending", "unknown", "required", "optional",
    "enabled", "disabled", "true", "false", "change_me", "replace_me", "totp", "hotp", "yubikey",
}
# Issue #532. Words that only name a setting when a short number follows them: a
# hash, an encoding or a standard (`SHA1`, `Base32`, `RFC6238`), as the placeholders
# above with a number (`changeme123`). They let through a code that is one of these
# words and up to three digits.
_CODE_SETTING_STEMS = _CODE_PLACEHOLDERS | {"sha", "md", "base", "crc", "utf", "string", "email", "sms"}
_CODE_SETTING_RE = re.compile(rf"(?:{'|'.join(sorted(_CODE_SETTING_STEMS))})\d{{0,3}}|rfc[_-]?\d{{1,5}}")
# A description of the code (`6-digit`), not the code. It lets through a code that
# is a number, `-` and one of these words.
_CODE_DESCRIPTION_RE = re.compile(r"\d+-(?:digits?|chars?|characters?|letters?|numbers?)")
# The words of the names of these fields. A value that holds one, and at most two
# digits, is the name of a field or of a variable (`inviteCodeV2`, `invite-code-v2`,
# `YourCodeHere`). It lets through a code with one of these words, as `CODE48`.
_CODE_NAME_WORDS = ("invit", "verif", "confirm", "pairing", "code", "token")
# Words and camelCase: each capital begins a word of three letters or more, or an
# acronym at the end (`String`, `generateOtp`, `userID`).
_CAMEL_RE = re.compile(r"(?=.*[a-z]{3})(?:[a-z]+|[A-Z][a-z]{2,})(?:[A-Z][a-z]{2,})*(?:[A-Z]{2,4})?")


def _code_like(value: str, *, prose: bool = False, link: bool = False) -> bool:
    """Could this be an issued code? Decide "not a code" first, then the shape.

    1. Not a code, whatever digits it holds: placeholder words (`TBD`,
       `change_me`, `totp`, ...), `your_*` values, masks made only of
       `x`/`*`/`-`/`_`, and identifiers: a value that starts with a letter,
       contains `_` and has letters of a single case (`INVITE_CODE_V2`,
       `OTP_CODE_1`, `otp_code_2`), such as an environment-variable name.
    2. Code shape. In prose, ordinary words follow these phrases, so only a
       value with a digit counts. After a strongly identified name (`otp:`,
       `invite_code=`), a value with a digit (including all zeros), an
       uppercase value or a mixed-case value counts; a lowercase-only word
       reads as a setting (`otp: enabled`).
    """
    lowered = value.lower()
    letters = [c for c in value if c.isalpha()]
    if lowered in _CODE_PLACEHOLDERS or lowered.startswith("your_"):
        return False
    if set(value) <= {"x", "X", "*", "-", "_"}:
        return False
    if ("_" in value and value[0].isalpha()
            and (all(c.isupper() for c in letters) or all(c.islower() for c in letters))):
        return False
    digits = sum(c.isdigit() for c in value)
    # Issue #532: the names, settings and words below come after a field or in a
    # sentence. An address has the code itself there, so none of them is left out.
    if not link and (_CODE_SETTING_RE.fullmatch(lowered) or _CODE_DESCRIPTION_RE.fullmatch(lowered)
                     or (digits <= 2 and any(word in lowered for word in _CODE_NAME_WORDS))):
        return False
    if prose or digits:
        return digits > 0
    if not letters or all(c.islower() for c in letters):
        return False
    # A word or camelCase is no code; a random code that reads as one (`Abcdef`) is let through.
    return link or not all(_CAMEL_RE.fullmatch(part) for part in re.split(r"[-_]+", value) if part)


def _code_in_code(text: str, value: str, end: int) -> bool:
    """Issue #532: a value directly followed by `(` or by `.` and a name is a call or an attribute, not a code.

    A value with a digit before `.` may be the first part of a signed token, and counts. It lets
    through a code that is written right before `(`, and one without a digit before `.x`.
    """
    after = text[end:end + 2]
    return after[:1] == "(" or (after[:1] == "." and len(after) == 2 and (after[1].isalpha() or after[1] == "_")
                                and not any(c.isdigit() for c in value))


# Issue #532: a lowercase kebab slug in the path of a link names a page of a guide
# (`/verify/install-v2-guide`). Its parts are words, a word and up to three digits, or
# a number as a year, and the ones with a digit have less than 8 characters in all. So
# `team-k7x9q2m4`, `acme-x7k2-m9p4` and `team-48291735` are codes. It lets through a
# code whose parts all read as these, as `team-abcd-efg2`.
_SLUG_RE = re.compile(r"[a-z]+\d{0,3}(?:-(?:[a-z]+\d{0,3}|\d{1,4}|2fa))+")


def _guide_slug(value: str) -> bool:
    return bool(_SLUG_RE.fullmatch(value)) and sum(
        len(part) for part in value.split("-") if any(c.isdigit() for c in part)) < 8


def _hash_config_value(value: str) -> bool:
    """Base64 material: padded, or long and random; never a bare word."""
    if value.lower() in {"none", "null", "redacted", "example", "placeholder"}:
        return False
    if value.endswith("=") and len(value) >= 4:
        return True
    return len(value) >= 16 and _shannon_entropy(value) > _MIN_ENTROPY_BITS_PER_CHAR


def _masked(kind: str, value: str) -> str:
    return f"{kind}:{'*' * min(len(value), 12)}"


def _may_assign_access_code(text: str, lowered: str | None) -> bool:
    return lowered is None or any(_ACCESS_CODE_ASSIGNMENT_RE.match(text, start)
                                  for start in _positions(lowered, _ACCESS_CODE_NAME_LITERALS))


def _may_tell_access_code(text: str, lowered: str | None) -> bool:
    """Is there an "... code" or "código de ..." phrase that the prose rule could take?"""
    if lowered is None or _CODIGO_DE_RE.search(lowered):
        return True
    for start in _positions(lowered, ("code",)):
        end = start
        while end and lowered[end - 1].isspace():
            end -= 1
        if end < start and lowered.endswith(_ACCESS_CODE_PHRASE_WORDS, 0, end):
            return True
    return False


def _scan_access_codes(text: str, lowered: str | None) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[int] = set()

    def add(kind: str, severity: str, start: int, value: str) -> None:
        if start in seen:
            return
        seen.add(start)
        findings.append(Finding(kind=kind, category=_CATEGORY, severity=severity,
                                line=line_of(text, start), excerpt=_masked(kind, value),
                                detector=_DETECTOR))

    for match in _ACCESS_CODE_ASSIGNMENT_RE.finditer(text) if _may_assign_access_code(text, lowered) else ():
        if _code_like(match.group("value")) and not _code_in_code(text, match.group("value"), match.end("value")):
            add("access_code", "alto", match.start("value"), match.group("value"))
    # Prose is followed by ordinary capitalized words ("access code DocuSign"):
    # only a value with a digit counts there.
    for match in _ACCESS_CODE_PROSE_RE.finditer(text) if _may_tell_access_code(text, lowered) else ():
        value = match.group("value")
        if _code_like(value, prose=True) and not _code_in_code(text, value, match.end("value")):
            add("access_code", "alto", match.start("value"), value)
    for match in _ACCESS_CODE_URL_RE.finditer(text):
        group = "path" if match.group("path") else "query"
        value = match.group(group)
        start, end = match.start(group), _ADDRESS_REST_RE.match(text, match.end()).end()
        if (value.isdigit() and text[start - 6:start].lower() in {"?code=", "&code="}
                and _PUBLIC_ADDRESS_RE.match(text, match.start(), end)
                and not _ACCESS_ADDRESS_RE.search(text, match.start(), end)):
            continue
        if _code_like(value, link=True) and not (group == "path" and _guide_slug(value)):
            add("individualized_access_link", "alto", start, value)
    may_configure_hash = lowered is None or "signer" in lowered or "salt" in lowered
    for match in _HASH_CONFIG_FIELD_RE.finditer(text) if may_configure_hash else ():
        if _hash_config_value(match.group("value")):
            add("hash_config_secret", "critico", match.start("value"), match.group("value"))
    return findings


_TRANSCRIPT_TURN_RE = re.compile(
    r"(?:\[(?:\d{1,2}:)?\d{2}:\d{2}\][ \t]+)?"
    r"(?P<speaker>[^\W\d_][\w .'-]{0,47}):[ \t]+(?P<utterance>.+)"
)
_PASSWORD_QUESTION_RE = re.compile(
    r"(?:what(?:\s+is|['’]s)\s+(?:the|your|my|our|its|their|his|her)\s+"
    r"(?:[\w-]+\s+){0,3}(?:password|passcode)(?:\s+for(?:\s+[\w-]+){1,6})?"
    r"|qual\s+[ée]\s+a\s+senha(?:\s+(?:da|do|de|para)(?:\s+[\w-]+){1,6})?"
    r"|¿?cu[aá]l\s+es\s+(?:la\s+contrase[nñ]a|la\s+clave)(?:\s+(?:del?|para)(?:\s+[\w-]+){1,6})?)\s*\?",
    re.IGNORECASE,
)
_PASSWORD_REPLY_RE = re.compile(
    r"(?:(?:it(?:\s+is|['’]s)|[éÉ]|es)\s+)?"
    r"""(?P<quote>['"]?)(?P<value>[a-z0-9][a-z0-9_!@#$%&*+=-]{5,127})(?P=quote)[.!]?""",
    re.IGNORECASE | re.ASCII,
)


def _scan_transcript_passwords(text: str) -> list[Finding]:
    """Detect a value-shaped answer on the next labelled speaker line.

    Blank separators and bracketed timestamps are allowed. This heuristic
    covers explicit en/pt/es questions and single tokens with letters and
    digits. SRT and WebVTT cue numbers and timing lines interrupt the turn
    sequence. Markdown speaker labels (bold or list items), unbracketed
    timestamps, and questions or answers with a conversational preamble
    are outside this rule, as are unlabelled turns, wrapped replies and
    word-only passphrases.
    """
    if '?' not in text:
        return []
    findings = []
    question_speaker = None
    for line, raw in enumerate(text.split('\n'), 1):
        raw = raw.strip()
        if not raw:
            continue
        turn = _TRANSCRIPT_TURN_RE.fullmatch(raw) if len(raw) <= 512 else None
        if turn is None:
            question_speaker = None
            continue
        speaker = turn['speaker'].strip().casefold()
        utterance = turn['utterance']
        if question_speaker is not None and speaker != question_speaker:
            answer = _PASSWORD_REPLY_RE.fullmatch(utterance)
            if answer is not None:
                value = answer['value']
                if any(c.isdigit() for c in value) and any(c.isalpha() for c in value):
                    findings.append(Finding(kind='transcript_password', category=_CATEGORY,
                                            severity='alto', line=line,
                                            excerpt=_masked('transcript_password', value), detector=_DETECTOR))
        question_speaker = speaker if _PASSWORD_QUESTION_RE.fullmatch(utterance) else None
    return findings


def _credential_value(value: str) -> bool:
    return _TOKEN_LIKE_RE.fullmatch(value) is not None and _looks_random(value)


def _may_assign_credential(text: str, lowered: str | None) -> bool:
    if lowered is None:
        return True
    for start in _positions(lowered, _CREDENTIAL_LITERALS):
        rest = _ASSIGNMENT_REST_RE.match(text, start)
        if rest is not None and _credential_value(rest.group("value")):
            return True
    return False


def scan_secrets(text: str) -> list[Finding]:
    """Detect credential-shaped secrets in ``text``."""
    findings: list[Finding] = []
    lowered = _lowered(text)

    for kind, severity, pattern in _PATTERNS:
        needed = _PATTERN_NEEDS.get(kind)
        if needed is not None and needed.search(text) is None:
            continue
        if kind == "bearer_token" and lowered is not None and "bearer" not in lowered:
            continue
        for match in pattern.finditer(text):
            findings.append(
                Finding(
                    kind=kind,
                    category=_CATEGORY,
                    severity=severity,
                    line=line_of(text, match.start()),
                    excerpt=redact(match.group(0)),
                    detector=_DETECTOR,
                )
            )

    for match in _ASSIGNMENT_RE.finditer(text) if _may_assign_credential(text, lowered) else ():
        name = match.group("name")
        if not _CREDENTIAL_KEYWORD_RE.search(name):
            continue
        value = match.group("value")
        if not _credential_value(value):
            continue
        if name.lower().endswith("_env") and _VARIABLE_NAME_RE.fullmatch(value):
            continue
        findings.append(
            Finding(
                kind="generic_secret_assignment",
                category=_CATEGORY,
                severity="alto",
                line=line_of(text, match.start("value")),
                excerpt=redact(value),
                detector=_DETECTOR,
            )
        )

    findings.extend(_scan_credential_file_shape(text))
    findings.extend(_scan_access_codes(text, lowered))
    findings.extend(_scan_transcript_passwords(text))

    return findings


__all__ = ["scan_secrets"]
