"""What the desk keeps on this computer, for this user only, and who may answer on it.

``~/.local/state/wiki-desk/<repo_id>`` has the answers that wait, the copy of the
approved branch that puts them in the wiki, and the sessions. A session starts
with a code that `wiki desk --open` hands to the browser. The code works once,
for a minute, and becomes the key of a session. The disk has only their digests,
so nobody can enter with what is written here. See docs/references/guides/desk.md.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import shutil
import tempfile
import time
from pathlib import Path

CODE_SECONDS = 60
SESSION_SECONDS = 90 * 24 * 60 * 60


def write_private(path: Path, text: str) -> None:
    """Replace the file in one step, readable by this user only: it holds pages or words of the owner."""
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with open(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def private_folder(path: Path) -> Path:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def state_folder(repo_id: str) -> Path:
    if not re.fullmatch(r"\w[\w.-]*", repo_id):
        raise ValueError(f"repo_id cannot be the name of a folder: {repo_id!r}")
    return Path.home() / ".local" / "state" / "wiki-desk" / repo_id


class Sessions:
    """Codes and sessions, one small file for each: its name is the digest and its text is when it ends.

    The command and the service share them. To take a code is to remove its file,
    which only one request can do.
    """

    def __init__(self, folder: Path) -> None:
        self._codes, self._sessions = folder / "codes", folder / "sessions"

    def new_code(self) -> str:
        """A code for the address that the browser opens."""
        for old in (*self._codes.glob("*"), *self._sessions.glob("*")):
            if not _lasts(old):
                old.unlink(missing_ok=True)
        return _new(self._codes, CODE_SECONDS)

    def waits(self, code: str) -> bool:
        """Whether nobody used this code, also when it is already old."""
        return _file(self._codes, code).exists()

    def enter(self, code: str) -> str | None:
        """The key of a new session, or ``None`` when the code is wrong, old or used."""
        found = _file(self._codes, code)
        lasts = _lasts(found)
        try:
            found.unlink()
        except FileNotFoundError:
            return None
        return _new(self._sessions, SESSION_SECONDS) if lasts else None

    def valid(self, key: str) -> bool:
        return _lasts(_file(self._sessions, key))

    def forget(self) -> None:
        """End every session. Whoever answers next has to open the desk again."""
        for folder in (self._codes, self._sessions):
            shutil.rmtree(folder, ignore_errors=True)


def _file(folder: Path, secret: str) -> Path:
    return folder / hashlib.sha256(secret.encode("utf-8", "replace")).hexdigest()


def _new(folder: Path, seconds: int) -> str:
    secret = secrets.token_urlsafe(32)
    write_private(_file(private_folder(folder), secret), str(int(time.time()) + seconds))
    return secret


def _lasts(file: Path) -> bool:
    try:
        return time.time() < int(file.read_text(encoding="ascii"))
    except (OSError, ValueError):
        return False
