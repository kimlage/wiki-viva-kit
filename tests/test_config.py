"""Tests for the hardened config parser (findings 0,1,2 of the critical review).

The config drives the honesty gates; common YAML shapes must not silently disable
verification. No network, no writes outside tmp_path.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from wiki_core.config import (
    DEFAULT_CONTEXT_DEEP_READ_PROMPT_VERSION,
    WikiConfig,
    _as_bool,
    _parse_contexts,
    load_config,
)


def _write(tmp_path: Path, body: str) -> Path:
    (tmp_path / "wiki.config.yaml").write_text(body, encoding="utf-8")
    return tmp_path


# ---------------------------------------------------------------------------
# Finding 2 — inline comment corrupted the value (language became 'pt  # ...')
# ---------------------------------------------------------------------------


def test_inline_comment_is_stripped(tmp_path):
    cfg = load_config(_write(tmp_path, "repo_id: r\nlanguage: pt  # idioma do projeto\n"))
    assert cfg.language == "pt"


def test_spanish_is_a_supported_project_language(tmp_path):
    cfg = load_config(_write(tmp_path, "repo_id: r\nlanguage: es\n"))
    assert cfg.language == "es"


def test_hash_inside_quotes_is_preserved(tmp_path):
    cfg = load_config(_write(tmp_path, 'repo_id: r\nlanguage: en\nowner_label: "a # b"\n'))
    assert cfg.owner_label == "a # b"


# ---------------------------------------------------------------------------
# Finding 1 — non-lowercase/quoted boolean silently became True
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["false", "False", "FALSE", "no", "off", '"false"'])
def test_bool_false_forms(tmp_path, value):
    cfg = load_config(
        _write(tmp_path, f"repo_id: r\nlanguage: en\nprivate_sensitive_allowed: {value}\n")
    )
    assert cfg.private_sensitive_allowed is False


@pytest.mark.parametrize("value", ["true", "True", "yes", "on"])
def test_bool_true_forms(tmp_path, value):
    cfg = load_config(
        _write(tmp_path, f"repo_id: r\nlanguage: en\nprivate_sensitive_allowed: {value}\n")
    )
    assert cfg.private_sensitive_allowed is True


def test_as_bool_raises_on_garbage():
    with pytest.raises(ValueError):
        _as_bool("maybe", field_name="x")


# ---------------------------------------------------------------------------
# Finding 0 — YAML list for contexts became ('{}',)
# ---------------------------------------------------------------------------


def test_contexts_yaml_list_indented(tmp_path):
    cfg = load_config(
        _write(tmp_path, "repo_id: r\nlanguage: en\ncontexts:\n  - financeiro\n  - documentos\n")
    )
    assert cfg.contexts == ("financeiro", "documentos")


def test_contexts_yaml_list_same_level(tmp_path):
    cfg = load_config(
        _write(tmp_path, "repo_id: r\nlanguage: en\ncontexts:\n- financeiro\n- documentos\n")
    )
    assert cfg.contexts == ("financeiro", "documentos")


def test_contexts_comma_separated_still_works(tmp_path):
    cfg = load_config(
        _write(tmp_path, "repo_id: r\nlanguage: en\ncontexts: financeiro, documentos\n")
    )
    assert cfg.contexts == ("financeiro", "documentos")


def test_contexts_rejects_invalid_slug(tmp_path):
    with pytest.raises(ValueError):
        load_config(_write(tmp_path, "repo_id: r\nlanguage: en\ncontexts: ok, BAD_SLUG\n"))


def test_parse_contexts_rejects_empty_dict_artifact():
    # '{}' was the symptom of the old discarded-list bug.
    with pytest.raises(ValueError):
        _parse_contexts("{}")


# ---------------------------------------------------------------------------
# Language validation fails loud
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["PT", "fr", "portugues!", "e", "x" * 9])
def test_language_invalid_raises(tmp_path, bad):
    with pytest.raises(ValueError):
        load_config(_write(tmp_path, f"repo_id: r\nlanguage: {bad}\n"))


# ---------------------------------------------------------------------------
# Nested maps remain intact
# ---------------------------------------------------------------------------


def test_default_context_deep_read_prompt_is_current_aqal_contract(tmp_path):
    cfg = load_config(_write(tmp_path, "repo_id: r\nlanguage: en\ncontexts: example\n"))
    assert (
        cfg.llm["prompt_versions"]["context_deep_read"]
        == DEFAULT_CONTEXT_DEEP_READ_PROMPT_VERSION
    )
    assert DEFAULT_CONTEXT_DEEP_READ_PROMPT_VERSION == "v4"


def test_nested_maps_intact(tmp_path):
    body = (
        "repo_id: r\nlanguage: en\n"
        "paths:\n  memory_root: mem\n  raw_root: raw\n"
        "llm:\n  chunk_target_tokens: 1200\n  prompt_versions:\n    context_deep_read: v1\n"
        "root_entity:\n"
        "  page: memories/root/example.md\n"
        "  entity_type: team\n"
        "  perspective_bundle:\n"
        "    required:\n"
        "      - perspective-identity-intent\n"
    )
    cfg = load_config(_write(tmp_path, body))
    assert cfg.paths["memory_root"] == "mem"
    assert cfg.paths["raw_root"] == "raw"
    assert cfg.llm["chunk_target_tokens"] == 1200
    assert cfg.llm["prompt_versions"]["context_deep_read"] == "v1"
    assert cfg.root_entity["page"] == "memories/root/example.md"
    assert cfg.root_entity["entity_type"] == "team"
    assert cfg.root_entity["perspective_bundle"]["required"] == ["perspective-identity-intent"]


_OPTIONAL_SECTIONS = ("paths", "approval", "llm", "coverage", "freshness", "templates",
                      "root_entity", "audit", "karma", "codex", "claude")


@pytest.mark.parametrize("name", _OPTIONAL_SECTIONS)
def test_an_optional_section_left_without_keys_keeps_its_defaults(tmp_path, name):
    cfg = load_config(_write(tmp_path, f"repo_id: r\n{name}:\n  # every key is commented out\n"))
    assert getattr(cfg, name) == getattr(WikiConfig(), name)


@pytest.mark.parametrize("name", _OPTIONAL_SECTIONS)
@pytest.mark.parametrize("value", ["false", "0", "text", "[1]"])
def test_an_optional_section_that_is_not_a_mapping_is_named(tmp_path, name, value):
    with pytest.raises(ValueError, match=f"invalid '{name}' section: .*expected a mapping"):
        load_config(_write(tmp_path, f"repo_id: r\n{name}: {value}\n"))


# ---------------------------------------------------------------------------
# today: strict, because a typo there would hide a request (wiki_today.py)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("body", ["", "today:\n", "today: {}\n"])
def test_today_defaults(tmp_path, body):
    cfg = load_config(_write(tmp_path, f"repo_id: r\nlanguage: en\n{body}"))
    assert cfg.today == {"max_items": 7, "timezone": "", "lists": (), "owner_refs": (), "link_base": "", "answers": False}


def test_today_reads_every_key(tmp_path):
    body = (
        "today:\n  max_items: 5\n  timezone: Europe/Madrid  # inline comment\n"
        "  lists:\n    - memories/home/requests.md\n    - memories/studio/requests.md\n"
        "  owner_refs: [person-dana]\n  link_base: https://wiki.example.org/pages/\n  answers: true\n"
    )
    assert load_config(_write(tmp_path, f"repo_id: r\nlanguage: en\n{body}")).today == {
        "max_items": 5,
        "timezone": "Europe/Madrid",
        "lists": ("memories/home/requests.md", "memories/studio/requests.md"),
        "owner_refs": ("person-dana",),
        "link_base": "https://wiki.example.org/pages",
        "answers": True,
    }


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("[memories/home/requests.md]", "expected a mapping"),
        ("{list: [memories/home/requests.md]}", "unknown today key"),
        ("{max_items: 0}", "today.max_items"),
        ("{max_items: many}", "today.max_items"),
        ("{timezone: Madrid time}", "today.timezone"),
        ("{lists: memories/home/requests.md}", "today.lists"),
        ("{lists: [../requests.md]}", "today.lists"),
        ("{lists: [/tmp/requests.md]}", "today.lists"),
        ("{lists: [memories/home]}", "today.lists"),
        ("{lists: [memories/a.md, memories/a.md]}", "today.lists"),
        ("{owner_refs: person-dana}", "today.owner_refs"),
        ("{owner_refs: ['']}", "today.owner_refs"),
        ("{link_base: wiki.example.org}", "today.link_base"),
        ("{link_base: 'https://name:" + "word@wiki.example.org'}", "today.link_base"),
        ("{answers: maybe}", "today.answers"),
    ],
)
def test_today_refuses_what_would_hide_a_request(tmp_path, value, message):
    with pytest.raises(ValueError, match=message):
        load_config(_write(tmp_path, f"repo_id: r\nlanguage: en\ntoday: {value}\n"))
