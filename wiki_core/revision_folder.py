"""The pages of one Git revision in a private folder, for readers that need a folder.

Somebody else may be working in the repository, on another branch and many
commits behind. This reads the revision from the stored objects and leaves the
branch, the index and the files of the repository as they are: no checkout, no
fetch and no lock. Asked for by the list of the day and by the desk, with
``--ref``.
"""

from __future__ import annotations

import io
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

from wiki_core.git_env import PartialCloneError, local_git_command, local_git_environment
from wiki_core.git_safety import GitSafetyError

# Pages and configuration. Attachments, code and links to other files stay out.
PAGE_SUFFIXES = (".md", ".yaml", ".yml")


class RevisionError(ValueError):
    """The revision cannot be read."""


class RevisionFolder:
    """Follow a branch, tag or commit; each ``refresh`` writes only what changed.

    ``commit`` is the revision in the folder. The folder is only for this user
    and goes away with ``close``, or at the end of the program. The system may
    empty it before that, page by page: ``refresh`` then begins another one.
    """

    def __init__(self, root: Path | str, ref: str) -> None:
        if not ref or ref.startswith("-") or re.search(r"[\s:\x00-\x1f\x7f]", ref):
            raise RevisionError(f"not a branch, tag or commit: {ref!r}")
        self.root, self.ref = Path(root).resolve(), ref
        self._begin()

    def _begin(self) -> None:
        self.commit = ""
        self._blobs: dict[str, str] = {}
        self._folder = tempfile.TemporaryDirectory(prefix="wiki-revision-", ignore_cleanup_errors=True)
        self.path = Path(self._folder.name).resolve()

    def __enter__(self) -> RevisionFolder:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._folder.cleanup()

    def refresh(self) -> Path:
        """Bring the folder to the commit that the revision names now, and return it."""
        try:
            commit = self._git("rev-parse", "--verify", "--quiet", f"{self.ref}^{{commit}}").decode().strip()
        except RevisionError:
            raise RevisionError(f"{self.ref} is not a revision of the repository in {self.root}") from None
        if not all((self.path / path).is_file() for path in self._blobs):
            # Temporary folders lose what nobody changed for a few days, and a missing page looks like a shorter list.
            self.close()
            self._begin()
        if commit != self.commit:
            pages = self._pages(commit)
            for path in self._blobs.keys() - pages.keys():
                self._remove(path)
            self._write({path: blob for path, blob in pages.items() if self._blobs.get(path) != blob})
            self.commit = commit
        return self.path

    def short_commit(self) -> tuple[str, str]:
        """The short name and the date of the commit in the folder."""
        name, _, date = self._git("log", "--no-walk", "--format=%h %cI", self.commit).decode().strip().partition(" ")
        return name, date

    def has(self, path: str) -> bool:
        """Whether the commit in the folder has this file, also one that does not come to the folder, such as code."""
        return bool(self._git("ls-tree", "--full-tree", "--name-only", self.commit, "--", path))

    def comes_after(self, commit: str) -> bool:
        """Whether the commit in the folder has this one in its history."""
        try:
            self._git("merge-base", "--is-ancestor", commit, self.commit)
        except RevisionError:  # also when nobody brought it to this repository
            return False
        return True

    def common(self, commit: str) -> str:
        """The last commit that this one and the one in the folder have in common."""
        try:
            return self._git("merge-base", self.commit, commit).decode().strip()
        except RevisionError:
            raise RevisionError(f"{commit[:12]} and {self.ref} have no commit in common in this repository") from None

    def _pages(self, commit: str) -> dict[str, str]:
        pages: dict[str, str] = {}
        for entry in filter(None, self._git("ls-tree", "-r", "-z", commit).split(b"\0")):
            facts, _, name = entry.partition(b"\t")
            mode, _kind, blob = facts.decode("ascii").split()
            path = PurePosixPath(name.decode("utf-8", "surrogateescape"))
            regular = mode in ("100644", "100755") and not path.is_absolute()
            if regular and path.suffix.lower() in PAGE_SUFFIXES and not {"..", ".git"} & set(path.parts):
                pages[str(path)] = blob
        return pages

    def _remove(self, path: str) -> None:
        target = self.path / path
        target.unlink(missing_ok=True)
        del self._blobs[path]
        # Git keeps no empty folder, and a page may take the name of an old one.
        for parent in target.parents:
            if parent == self.path or any(parent.iterdir()):
                break
            parent.rmdir()

    def _write(self, pages: dict[str, str]) -> None:
        if not pages:
            return
        found = io.BytesIO(self._git("cat-file", "--batch", data="".join(f"{blob}\n" for blob in pages.values())))
        contents: list[tuple[str, bytes]] = []
        for path, blob in pages.items():
            header = found.readline().split()
            if len(header) != 3 or header[0].decode("ascii") != blob:
                raise RevisionError(f"{self.ref} is not complete in this copy of the repository")
            contents.append((path, found.read(int(header[2]))))
            found.read(1)
        for folder in {(self.path / path).parent for path in pages}:
            folder.mkdir(parents=True, exist_ok=True)

        def write(page: tuple[str, bytes]) -> None:
            (self.path / page[0]).write_bytes(page[1])
            self._blobs[page[0]] = pages[page[0]]

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(write, contents))

    def _git(self, *args: str, data: str | None = None) -> bytes:
        try:
            done = subprocess.run(
                [*local_git_command(self.root), *args],
                input=None if data is None else data.encode("ascii"), capture_output=True,
                env=local_git_environment(), timeout=60, check=False,
            )
        except PartialCloneError:
            raise  # It says what is missing, and that is not the name of the revision.
        except (OSError, subprocess.TimeoutExpired, GitSafetyError) as error:
            raise RevisionError("Git did not answer") from error
        if done.returncode:
            raise RevisionError(f"Git could not read {self.ref}")
        return done.stdout
