"""The copy of the approved branch that only the desk uses, and the way answers get into it.

It is a whole, bare clone in the state folder of the desk. The folder, the branch
and the index of whoever works in the wiki are only asked for their remote and for
the name of the person. A commit is made on top of the branch as it was last
downloaded, and it goes with a plain push: never with force, and never by moving
the commits of anyone.
"""

from __future__ import annotations

import contextlib
import copy
import os
import re
import shutil
import signal
import subprocess
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path

from wiki_core.git_env import local_git_environment, local_git_executable
from wiki_core.git_safety import GitSafetyError

KEY_TRAILER, UNDONE_TRAILER = "Answer-Key", "Answer-Undone"
SECONDS = 120
FIRST_SECONDS = 1800  # the first time it downloads the whole history
BRING_SECONDS = 60  # the repository of the person already has almost everything, and somebody waits for the answer
NEW_COPY, OLD_COPY = "wiki-new.git", "wiki-old.git"  # one that is being made again, and the one that it takes the place of
_MOVED_RE = re.compile(r"\[rejected\]|cannot lock ref|failed to update ref|incorrect old value")
_BROKEN_RE = re.compile(r"internal|unpack|timed out", re.IGNORECASE)
# An old object that came whole, in a form that Git no longer writes, such as a commit with a strange date.
_FORM_RE = re.compile(r"error in \w+ [0-9a-f]+: |warning|notice")
_CREDENTIAL_RE = re.compile(
    r"authentication failed|could not read (?:username|password)|permission .*denied|permission denied|access denied"
    r"|host key verification failed|returned error: 40[13]|repository .*not found|invalid credentials", re.IGNORECASE,
)

# The system says so of a file, such as "unable to open loose object 1a2b…: Permission denied", and not of who enters.
_FILE_RE = re.compile(r"^.* .*: Permission denied$", re.MULTILINE)


class GitProblem(ValueError):
    """Why answers cannot be recorded, or not now. The page has words for each ``code``."""

    def __init__(self, code: str, message: str) -> None:
        # An address may carry a password, and this is shown on the page.
        super().__init__(re.sub(r"(?<=://)[^/@\s]*@", "", message))
        self.code = code


def _environment() -> dict[str, str]:
    """The settings of the person, which know how to reach the remote, without anything that opens a question."""
    kept = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    return {**kept, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "", "GCM_INTERACTIVE": "never",
            "SSH_ASKPASS_REQUIRE": "never", "LC_ALL": "C"}


def _run(args: Iterable[str], environment: Mapping[str, str], data: bytes = b"", seconds: float = SECONDS) -> tuple[int, bytes, str]:
    try:
        process = subprocess.Popen(
            [local_git_executable(), "-c", f"core.hooksPath={os.devnull}", *args], env=environment,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
        )
    except (OSError, GitSafetyError) as error:
        raise GitProblem("no_git", "Git is not available") from error
    try:
        out, err = process.communicate(data, timeout=seconds)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)  # also whatever Git started to use the network
        process.communicate()
        raise GitProblem("offline", "the remote took too long to answer") from None
    return process.returncode, out, err.decode("utf-8", "replace").strip()


def _ask(root: Path, *args: str) -> str:
    code, out, _err = _run(("-C", str(root), *args), _environment(), seconds=20)
    return out.decode("utf-8", "replace").strip() if code == 0 else ""


def remote_of(root: Path) -> tuple[str, str]:
    """The address of ``origin`` in the repository of the person, and the name of its approved branch."""
    if not _ask(root, "rev-parse", "--git-dir"):
        raise GitProblem("no_git", "this folder is not a Git repository")
    if not (url := _ask(root, "remote", "get-url", "origin")):
        raise GitProblem("no_remote", "the repository has no remote called origin")
    return url, (_ask(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "origin/main").partition("/")[2]


def approved_ref(root: Path) -> str | None:
    """Use the same branch as answers when available locally, otherwise read the folder."""
    if not (root / ".git").exists():
        return None
    try:
        _, branch = remote_of(root)
    except GitProblem:
        return None
    ref = f"refs/remotes/origin/{branch}"
    return ref if _ask(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}") else None


def bring(root: Path, *branches: str) -> dict[str, str]:
    """Bring these branches of ``origin`` to the repository in ``root``, as `git fetch` does, and return their commits.

    A branch that the remote does not have is left out. The files, the index and the branches of the person stay as they are.
    """
    slow = ("-C", str(root), "-c", "http.lowSpeedLimit=1", "-c", "http.lowSpeedTime=20", "-c", "gc.auto=0", "-c", "maintenance.auto=false")
    ssh = os.environ.get("GIT_SSH_COMMAND") or _ask(root, "config", "core.sshCommand") or "ssh"
    environment = {**_environment(), "GIT_SSH_COMMAND": f"{ssh} -o BatchMode=yes -o ConnectTimeout=20"}

    def ask(*args: str) -> str:
        for last in (False, True):  # another conversation may be bringing the same branch at this moment
            code, out, err = _run((*slow, *args), environment, seconds=BRING_SECONDS)
            if code == 0:
                return out.decode("utf-8", "replace")
            if last or not _MOVED_RE.search(err):
                raise _reason(err)
        return ""

    found = ask("ls-remote", "--heads", "origin", *(f"refs/heads/{name}" for name in branches))
    there = [line.partition("\trefs/heads/")[2] for line in found.splitlines()]
    if there:
        ask("fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "origin",
            *(f"+refs/heads/{name}:refs/remotes/origin/{name}" for name in there))
    return {name: _ask(root, "rev-parse", f"refs/remotes/origin/{name}") for name in there}


class Clone:
    """The approved branch of the wiki in ``root``, kept in ``path``."""

    def __init__(self, root: Path, path: Path, shown: str | None) -> None:
        """``shown`` is the revision on the page. Only the approved branch takes answers."""
        self.path = path

        def ask(*args: str) -> str:
            return _ask(root, *args)

        self.url, self.branch = remote_of(root)
        self.push_url = ask("remote", "get-url", "--push", "origin") or self.url
        # A path is about the folder of the wiki
        self.url, self.push_url = (str((root / url).resolve()) if (root / url).exists() else url for url in (self.url, self.push_url))
        if shown is None and not ask("rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{self.branch}^{{commit}}"):
            raise GitProblem("not_fetched", "fetch the default branch from origin and reopen the desk")
        if shown is None or shown.removeprefix("refs/remotes/") != f"origin/{self.branch}":
            raise GitProblem("not_approved", f"the page does not show the approved branch: use --ref origin/{self.branch}")
        self.person = ask("config", "user.name"), ask("config", "user.email")
        if not all(self.person):
            raise GitProblem("no_identity", "Git does not know your name and email: set user.name and user.email")
        self.ref = f"refs/remotes/origin/{self.branch}"
        self._ssh = os.environ.get("GIT_SSH_COMMAND") or ask("config", "core.sshCommand") or "ssh"
        self._as_it_comes: frozenset[str] = frozenset()  # what Git finds wrong in a copy that was just made

    def tidy(self) -> None:
        """Take away what a desk that was stopped left behind. Only one desk at a time writes here."""
        if not self.path.is_symlink():
            for left in (f"{self.ref}.lock", "packed-refs.lock"):
                with contextlib.suppress(OSError):  # it is not there, or cannot be opened, and then the copy is made again
                    (self.path / left).unlink()
        for folder in (*self.path.parent.glob("index-*"), self.path.with_name(NEW_COPY), self.path.with_name(OLD_COPY)):
            with contextlib.suppress(GitProblem):
                _discard(folder)

    # -- the remote ------------------------------------------------------------

    def _remote(self, *args: str, seconds: float = SECONDS) -> tuple[int, str, str]:
        # An address may have a password, so it is neither written on the disk nor in the list of processes.
        environment = {
            **_environment(), "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "remote.origin.url", "GIT_CONFIG_VALUE_0": self.url,
            "GIT_CONFIG_KEY_1": "remote.origin.pushurl", "GIT_CONFIG_VALUE_1": self.push_url,
            "GIT_SSH_COMMAND": f"{self._ssh} -o BatchMode=yes -o ConnectTimeout=20",
        }
        slow = ("-c", "http.lowSpeedLimit=1", "-c", "http.lowSpeedTime=30")
        code, out, err = _run((*slow, f"--git-dir={self.path}", *args), environment, seconds=seconds)
        return code, out.decode("utf-8", "replace"), err

    def download(self) -> str:
        """Bring the approved branch, and return its commit."""
        _check(self.path)
        first = not self.ready
        if first:
            _discard(self.path)  # it has nothing that is not in the remote, and it may be broken
            self._git("init", "--quiet", "--bare", "--template=")
        code, _out, err = self._remote(
            "fetch", "--quiet", "--no-tags", "--no-write-fetch-head", "origin", f"+refs/heads/{self.branch}:{self.ref}",
            seconds=FIRST_SECONDS if first else SECONDS,
        )
        if code:
            raise _reason(err)
        return self._git("rev-parse", "--verify", self.ref)

    def mend(self) -> bool:
        """Download everything again when something in the copy cannot be read, and say whether it was done.

        Git looks at the whole copy, and so this is asked only after a problem. The
        copy has nothing that is not in the remote, and it stays until the new one is here.
        What is wrong also in a new copy comes from the remote, and another copy would not solve it.
        When the new one could not take its place, the problem says why.
        """
        fresh = copy.copy(self)
        fresh.path, old = self.path.with_name(NEW_COPY), self.path.with_name(OLD_COPY)
        try:
            if self._wrong() in (frozenset(), self._as_it_comes):
                return False
        except GitProblem:  # to look at a large one may take too long
            return False
        # What does not let the new one take its place is told before it is downloaded, because that would be at every try.
        _check(self.path)
        for left in (fresh.path, old):
            _discard(left)
        _move(self.path, old)
        _move(old, self.path)
        try:
            fresh.download()
        except GitProblem:
            _discard(fresh.path)
            return False
        _move(self.path, old)
        _move(fresh.path, self.path)
        with contextlib.suppress(GitProblem):
            _discard(old)
        with contextlib.suppress(GitProblem):
            self._as_it_comes = self._wrong()
        return True

    def _wrong(self) -> frozenset[str]:
        """What Git finds in the copy that cannot be read, or is not here."""
        code, out, err = _run((f"--git-dir={self.path}", "fsck", "--no-dangling", "--no-progress"), local_git_environment())
        said = (out.decode("utf-8", "replace") + err).splitlines()
        whole = code == 0 or code == 1 and said and all(map(_FORM_RE.match, said))
        return frozenset() if whole else frozenset((str(code), *said))

    def push(self, commit: str) -> bool:
        """Offer the commit to the approved branch. ``False`` means that the branch moved meanwhile.

        Only a refusal of the remote is ``protected``. When it did not say what it
        did, or was not heard, the commit may be there.
        """
        code, out, err = self._remote("push", "--porcelain", "--no-verify", "origin", f"{commit}:refs/heads/{self.branch}")
        if code == 0:
            return True
        refused = next((line.split("\t")[-1] for line in out.splitlines() if line.startswith("!")), "")
        if _MOVED_RE.search(refused):
            return False
        if refused.startswith("[remote rejected]") and not _BROKEN_RE.search(refused):
            raise GitProblem("protected", f"the remote does not take commits in {self.branch}: {refused}")
        raise _reason(refused or err)

    # -- the copy --------------------------------------------------------------

    @property
    def ready(self) -> bool:
        """Whether the approved branch was already downloaded, and can be read."""
        asked = (f"--git-dir={self.path}", "rev-parse", "--verify", "--quiet", f"{self.ref}^{{commit}}")
        return self.path.is_dir() and _run(asked, local_git_environment())[0] == 0

    def _git(self, *args: str, data: bytes = b"", **environment: str) -> str:
        code, out, err = _run((f"--git-dir={self.path}", *args), {**local_git_environment(), **environment}, data)
        if code:
            raise GitProblem("failed", f"git {args[0]}: {err}")
        return out.decode("utf-8", "surrogateescape").strip()

    def commit(self, parent: str, pages: Mapping[str, bytes], message: str) -> str:
        """A commit on top of ``parent`` with these pages, or ``parent`` when they are the ones it has."""
        name, email = self.person
        who = {f"GIT_{role}_{field}": value for role in ("AUTHOR", "COMMITTER") for field, value in (("NAME", name), ("EMAIL", email))}
        with tempfile.TemporaryDirectory(prefix="index-", dir=self.path.parent) as folder:
            index = {"GIT_INDEX_FILE": str(Path(folder) / "index")}
            self._git("read-tree", parent, **index)
            for path, text in pages.items():
                mode = self._git("ls-tree", parent, "--", path).split()[0]
                blob = self._git("hash-object", "-w", "--stdin", data=text)
                self._git("update-index", "--cacheinfo", f"{mode},{blob},{path}", **index)
            tree = self._git("write-tree", **index)
        if tree == self._git("rev-parse", f"{parent}^{{tree}}"):
            return parent
        return self._git("commit-tree", tree, "-p", parent, "-F", "-", data=message.encode(), **who)

    def has(self, commit: str) -> bool:
        """Whether the approved branch, as it was last downloaded, has the commit."""
        try:
            self._git("merge-base", "--is-ancestor", commit, self.ref)
        except GitProblem:
            return False
        return True

    def went_on(self, commit: str) -> bool:
        """Whether the approved branch, as it was last downloaded, has more commits after this one."""
        return self.has(commit) and self._git("rev-parse", self.ref) != commit

    def recorded(self, keys: Iterable[str]) -> dict[str, bool]:
        """What the commits of the approved branch did with these answers: ``True`` put it there, ``False`` took it out."""
        wanted = set(keys)
        found = self._git(
            "log", "--topo-order", "--fixed-strings", *(f"--grep={key}" for key in wanted),
            f"--format=%(trailers:key={KEY_TRAILER},key={UNDONE_TRAILER})", self.ref,
        ) if wanted else ""
        did = [line.split(": ") for line in reversed(found.splitlines()) if line]  # the last commit counts
        return {key: trailer == KEY_TRAILER for trailer, key in did if key in wanted}


def _check(path: Path) -> None:
    """Only a folder of the desk is written or removed, and never what a link points to."""
    if path.is_symlink() or path.exists() and not path.is_dir():
        raise GitProblem("failed", f"{path} is {'a link' if path.is_symlink() else 'not a folder'}: take it away, and the desk makes its copy there")


def _discard(path: Path) -> None:
    """Remove a folder of the desk, also when somebody took its permissions away."""
    _check(path)
    try:
        if path.exists():
            path.chmod(0o700)
            for folder, names, _files in os.walk(path):
                for inside in (Path(folder, name) for name in names):
                    if not inside.is_symlink():
                        inside.chmod(0o700)
            shutil.rmtree(path)
    except OSError as error:
        raise GitProblem("failed", f"{path} cannot be removed: {error.strerror}") from error


def _move(path: Path, to: Path) -> None:
    try:
        if path.exists():
            path.rename(to)
    except OSError as error:
        raise GitProblem("failed", f"{path} cannot be replaced: {error.strerror}") from error


def _reason(error: str) -> GitProblem:
    """Why the remote was not reached. What needs the person is told apart from what is solved by waiting or by a new copy."""
    lines = [line.strip() for line in error.splitlines() if line.strip()]
    told = next((line for line in lines if line.startswith(("fatal:", "error:", "ERROR:"))), lines[0] if lines else "")
    if _CREDENTIAL_RE.search(_FILE_RE.sub("", error)):
        return GitProblem("credential", f"Git could not enter the remote: {told}")
    if _FILE_RE.search(error):
        return GitProblem("failed", told)
    return GitProblem("offline", f"the remote did not answer: {told}")
