"""Read each page of the wiki once in one run.

Every check of the wiki starts from the same Markdown pages, and each module
used to open them again. In a run inside ``page_reading_cache`` a page is opened
once and every check judges the same content, even if the file changes in the
meantime. Outside that scope, and for every other kind of file, these functions
are the ones of ``pathlib``: nothing is remembered.

The error of a page that is not UTF-8 also says which page it is: with a whole
wiki read by a single command, nobody could tell which file to correct.

This is only about what was read. Whoever asks still checks the boundary of the
path every time.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

class NotUtf8Error(UnicodeDecodeError):
    """The text of ``path`` is not valid UTF-8."""

    def __init__(self, path: Path, error: UnicodeDecodeError) -> None:
        super().__init__(error.encoding, error.object, error.start, error.end, error.reason)
        self.path = path


_pages: ContextVar[dict[str, bytes | str] | None] = ContextVar("wiki_page_reads", default=None)


@contextmanager
def page_reading_cache() -> Iterator[None]:
    """Remember the pages read within this call's execution context."""
    if _pages.get() is not None:
        yield
        return
    token = _pages.set({})
    try:
        yield
    finally:
        _pages.reset(token)


def _content(path: Path) -> bytes | str | None:
    """What this run already knows of a page: its text, or its bytes when it is not UTF-8."""
    pages = _pages.get()
    if pages is None or path.suffix != ".md" or not path.is_absolute():
        return None
    key = os.fspath(path)
    if key not in pages:
        raw = path.read_bytes()
        try:
            pages[key] = raw.decode("utf-8")
        except UnicodeDecodeError:
            pages[key] = raw
    return pages[key]


def read_page_bytes(path: Path) -> bytes:
    """``path.read_bytes()``."""
    content = _content(path)
    if content is None:
        return path.read_bytes()
    return content.encode("utf-8") if isinstance(content, str) else content


def read_exact_page_text(path: Path) -> str:
    """The text of a page as it is in the file, with the line ends of any system."""
    content = _content(path)
    try:
        return content if isinstance(content, str) else (content or path.read_bytes()).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise NotUtf8Error(path, exc) from None


def read_page_text(path: Path, *, errors: str = "strict") -> str:
    """``path.read_text(encoding="utf-8", errors=errors)``."""
    content = _content(path)
    try:
        if content is None:
            return path.read_text(encoding="utf-8", errors=errors)
        if isinstance(content, bytes):
            content = content.decode("utf-8", errors=errors)
    except UnicodeDecodeError as exc:
        raise NotUtf8Error(path, exc) from None
    return with_plain_line_ends(content)


def with_plain_line_ends(text: str) -> str:
    """What the text mode of Python does with the line ends of other systems."""
    return text.replace("\r\n", "\n").replace("\r", "\n") if "\r" in text else text


def pages_read() -> frozenset[str]:
    """The pages that the current run has opened."""
    return frozenset(_pages.get() or ())
