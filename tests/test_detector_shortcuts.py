"""The shortcuts that keep a scan fast never change what a detector finds."""

from __future__ import annotations

import random
import re

import pytest

from wiki_core.detectors import scan_text, secrets, sensitive_terms

# Assembled in the test: no line of this file has the shape of a credential.
RANDOM_VALUE = "9f8Z7y6X" + "5w4V3u2T1s"
PIECES = (
    "invite", "invitation_code", "code", "verification", "código", "CODIGO", "de", "verificação", "convite",
    "one time", "one-time", "sign in", "login", "is", "é", "es", "otp", "2fa", "A1B2C3", "abcdef",
    "key", "api_key", "token", "SECRET", "senha", "password", "pwd", "signer_key", "salt_separator", "Bw==",
    "sk-", "sk-ant-", "sk_live_", "bearer", "Bearer ", "https", "://", "user", "a@b.co", "/invite/", "?code=",
    "12", "3", "4", "5", "529.982.247-25", "11222333000181", "4111 1111 1111 1111", "GB82WEST12345698765432",
    '"client_' + 'secret":', "what is the password?", "Ana: ", "Bia: ", RANDOM_VALUE,
    "db://ana" + ":pw48" + "@host",
    "=", ":", "@", "/", ".", "-", "_", "#", "'", '"', "`", " ", "   ", "\n", "\t", "\u00a0",
    "\u0130", "\u0131", "\u017f", "\u212a",
)


def scan_without_shortcuts(monkeypatch, text: str):
    with monkeypatch.context() as patch:
        patch.setattr(secrets, "_lowered", lambda _text: None)
        patch.setattr(secrets, "_PATTERN_NEEDS", {})
        patch.setattr(sensitive_terms, "_in_stretches", lambda pattern, text, _stretches: pattern.finditer(text))
        return scan_text(text)


def test_shortcuts_find_the_same_as_the_patterns_alone(monkeypatch) -> None:
    rng = random.Random(20)
    texts = ["".join(rng.choices(PIECES, k=rng.randint(2, 12))) for _ in range(6000)]
    found = [scan_text(text) for text in texts]
    assert found == [scan_without_shortcuts(monkeypatch, text) for text in texts]
    kinds = {finding.kind for findings in found for finding in findings}
    assert {"access_code", "generic_secret_assignment", "hash_config_secret", "bearer_token", "cpf",
            "connection_string_credential", "credit_card", "iban", "google_oauth_credentials"} <= kinds


@pytest.mark.parametrize("text", [
    "verification" + " " * 400 + "code: 4821",
    "api_\u212aey=" + RANDOM_VALUE,
    "pa\u017f\u017fword: " + RANDOM_VALUE,
    "s\u0131gner_key: " + RANDOM_VALUE,
    "s\u0130gn in code 4821",
])
def test_spaced_and_lookalike_letters_are_still_found(monkeypatch, text) -> None:
    assert scan_text(text) == scan_without_shortcuts(monkeypatch, text) != []


def test_a_text_is_lowered_only_when_every_position_stays_the_same() -> None:
    accepted = re.compile("(?i)[a-z0-9]")
    lookalikes = {chr(code) for code in range(128, 0x110000) if accepted.fullmatch(chr(code))}
    assert lookalikes == set(secrets._ASCII_LOOKALIKES)
    assert all(len(chr(code).lower()) == 1 for code in range(0x110000) if chr(code) not in lookalikes)
