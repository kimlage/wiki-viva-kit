"""In one run a page is opened once, and its text is the one of ``pathlib``."""

from __future__ import annotations

from pathlib import Path

import pytest

from wiki_core import page_reads
from wiki_core.detectors import scan_file
from wiki_core.frontmatter import parse_frontmatter, parse_frontmatter_flat
from wiki_core.page_reads import (
    page_reading_cache, pages_read, read_exact_page_text, read_page_bytes, read_page_text,
)


def opened(monkeypatch) -> list[str]:
    names: list[str] = []
    for method in ("read_bytes", "read_text"):
        original = getattr(Path, method)
        monkeypatch.setattr(Path, method, lambda path, *args, _read=original, **kw: (
            names.append(path.name) or _read(path, *args, **kw)))
    return names


@pytest.mark.parametrize("raw", [b"", b"a\r\nb\rc\nd", "ação\u2028b\ufeff".encode(), b"caf\xe9\r\n", b"a\0b"])
def test_a_remembered_page_reads_as_the_file_does(tmp_path: Path, raw: bytes) -> None:
    page = tmp_path / "page.md"
    page.write_bytes(raw)
    with page_reading_cache():
        for _ in range(2):
            assert read_page_bytes(page) == raw
            assert read_page_text(page, errors="replace") == page.read_text(encoding="utf-8", errors="replace")
            try:
                expected = page.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                for read in (read_page_text, read_exact_page_text):
                    with pytest.raises(UnicodeDecodeError) as error:
                        read(page)
                    assert error.value.path == page
            else:
                assert (read_page_text(page), read_exact_page_text(page)) == (expected, raw.decode("utf-8"))


def test_a_file_that_is_not_utf8_is_named_outside_a_run_too(tmp_path: Path) -> None:
    data = tmp_path / "data.json"
    data.write_bytes(b"caf\xe9")
    with pytest.raises(UnicodeDecodeError) as error:
        read_page_text(data)
    assert error.value.path == data


def test_a_page_is_opened_once_in_a_run_and_every_time_outside(tmp_path: Path, monkeypatch) -> None:
    page, data = tmp_path / "page.md", tmp_path / "data.json"
    page.write_text("---\ntitle: First\n---\nCPF 529.982.247-25\n", encoding="utf-8")
    data.write_text("{}", encoding="utf-8")
    names = opened(monkeypatch)
    with page_reading_cache():
        assert parse_frontmatter(page)[0] == {"title": "First"}
        with page_reading_cache():
            assert parse_frontmatter_flat(page) == {"title": "First"}
        page.write_text("changed during the run", encoding="utf-8")
        assert [finding.kind for finding in scan_file(page)] == ["cpf"]
        assert (names.count("page.md"), pages_read()) == (1, {str(page)})
        read_page_text(data)
        read_page_text(data)
        assert names.count("data.json") == 2  # only pages are remembered
    assert read_page_text(page) == "changed during the run"
    assert pages_read() == set()


def test_a_missing_page_is_looked_for_again(tmp_path: Path) -> None:
    page = tmp_path / "page.md"
    with page_reading_cache():
        with pytest.raises(FileNotFoundError):
            read_page_text(page)
        page.write_text("now", encoding="utf-8")
        assert read_page_text(page) == "now"
    assert page_reads._pages.get() is None
