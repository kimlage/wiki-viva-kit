"""Closed local Git process environment for revision-bound authority checks.

Callers start every command with ``local_git_command``, so that no read can
download an object. Git 2.45 and later receive the global ``--no-lazy-fetch``
option. An older Git stops at an option it does not know: it is used without it
on a complete clone, where nothing is missing, and refused on a partial one.
Tested with Git 2.50.1 and 2.54.0, and with a wrapper that refuses the option as
an older Git does; this is not a cross-version compatibility claim. This
boundary is not a filesystem sandbox.
"""
from __future__ import annotations

import ntpath
import os
import re
import sys
import subprocess
from collections.abc import Callable, Iterator, Sequence
from functools import lru_cache
from pathlib import Path

from wiki_core.git_safety import GitSafetyError, resolved_git_executable, sanitized_git_environment
from wiki_core.process_safety import ProcessSafetyError, run_bounded_process


_WINDOWS_GIT_PATHS = (
    r'C:\Program Files\Git\cmd\git.exe',
    r'C:\Program Files (x86)\Git\cmd\git.exe',
)
GIT_TREE_OUTPUT_LIMIT = 16_000_000
GIT_TREE_TIMEOUT_SECONDS = 30
_GIT_USAGE_ERROR = 129
# Any of these makes Git download the objects that a clone does not have.
_PARTIAL_CLONE_KEYS = r'^(extensions\.partialclone|remote\..*\.(promisor|partialclonefilter))$'


class PartialCloneError(GitSafetyError):
    """This Git could download objects that the partial clone does not have."""


def _existing_windows_git(candidate: str) -> str | None:
    try:
        resolved = Path(candidate).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    # A junction or symlink to an unrelated user-controlled path is not a
    # trusted installation even if its advertised path is under Program Files.
    if str(resolved).casefold() != candidate.casefold() or not resolved.is_file():
        return None
    return str(resolved)


def local_git_executable() -> str:
    if sys.platform == 'win32':
        for candidate in _WINDOWS_GIT_PATHS:
            if found := _existing_windows_git(candidate):
                return found
        raise GitSafetyError('a trusted Git for Windows installation is unavailable')
    return resolved_git_executable()


def local_git_environment() -> dict[str, str]:
    executable = local_git_executable()
    env = sanitized_git_environment(executable=executable)
    if sys.platform == 'win32':
        # Do not inherit user-controlled executable or configuration paths.
        env['SystemRoot'] = r'C:\Windows'
        env['PATH'] = ';'.join((ntpath.dirname(executable), r'C:\Windows\System32', r'C:\Windows'))
    # Prevent a partial clone from spawning a promisor fetch on object access.
    env['GIT_NO_LAZY_FETCH'] = '1'
    env['GIT_ALLOW_PROTOCOL'] = ''
    return env


@lru_cache(maxsize=None)
def _accepts_no_lazy_fetch(executable: str, _identity: tuple[int, ...]) -> bool:
    """Ask one Git executable, once per process, whether it knows the option."""
    try:
        probe = subprocess.run([executable, '--no-lazy-fetch', 'version'], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               env=local_git_environment(), timeout=GIT_TREE_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as exc:
        raise GitSafetyError('local Git did not answer') from exc
    if probe.returncode not in (0, _GIT_USAGE_ERROR):
        raise GitSafetyError('local Git is unavailable')
    return probe.returncode == 0


def _is_partial_clone(command: Sequence[str]) -> bool:
    """Read the settings that make Git fetch a missing object on demand."""
    try:
        settings = subprocess.run([*command, 'config', '-z', '--get-regexp', _PARTIAL_CLONE_KEYS],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  env=local_git_environment(), timeout=GIT_TREE_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as exc:
        raise GitSafetyError('local Git configuration did not answer') from exc
    if settings.returncode not in (0, 1):
        raise GitSafetyError('local Git configuration is unavailable')
    for entry in settings.stdout.split(b'\0')[:-1]:
        key, has_value, value = entry.partition(b'\n')
        disabled = has_value and value.lower() in (b'', b'0', b'false', b'no', b'off')
        if not (key.endswith(b'.promisor') and disabled):
            return True
    return False


def is_partial_clone(root: Path | str) -> bool:
    """Whether an ordinary Git command could download an object of this repository."""
    return _is_partial_clone([local_git_executable(), '-C', str(root)])


def local_git_command(root: Path | str) -> list[str]:
    """Start a Git command on a local repository without letting it download.

    In a partial clone, Git fetches each missing object when it is read. Only Git
    2.45 and later can be told not to. An older one is used as it is when the
    clone is complete, and refused with a clear reason when it is partial.
    """
    executable = local_git_executable()
    state = os.stat(executable)
    if _accepts_no_lazy_fetch(executable, (state.st_dev, state.st_ino, state.st_size, state.st_mtime_ns)):
        return [executable, '--no-lazy-fetch', '-C', str(root)]
    command = [executable, '-C', str(root)]
    if _is_partial_clone(command):
        raise PartialCloneError('this Git is older than 2.45 and could download objects missing from '
                                'this partial clone; use a complete clone or a newer Git')
    return command


def local_git_tree(root: Path, *args: str, input_bytes: bytes | None = None) -> bytes:
    """Read a complete recursive tree or fail; never return truncated bytes.

    POSIX limits output before allocation. Windows retains the previous
    subprocess behavior with a timeout and a post-read limit until a bounded
    native Windows process implementation is available.
    """
    argv = [*local_git_command(root), *args]
    env = local_git_environment()
    if sys.platform == 'win32':
        try:
            result = subprocess.run(argv, capture_output=True, env=env, input=input_bytes,
                                    timeout=GIT_TREE_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired as exc:
            raise GitSafetyError('git tree enumeration timed out') from exc
        if result.returncode or len(result.stdout) > GIT_TREE_OUTPUT_LIMIT:
            raise GitSafetyError('git tree enumeration unavailable or exceeded limit')
        return result.stdout
    try:
        result = run_bounded_process(argv, cwd=root, env=env, timeout=GIT_TREE_TIMEOUT_SECONDS,
                                     output_limit=GIT_TREE_OUTPUT_LIMIT, input_bytes=input_bytes,
                                     stderr=subprocess.DEVNULL)
    except ProcessSafetyError as exc:
        raise GitSafetyError('git tree enumeration unavailable or exceeded limit') from exc
    if result.returncode:
        raise GitSafetyError(f'git tree enumeration unavailable (Git ended with status {result.returncode})')
    return result.output


# Arguments and standard input in, complete standard output back. The caller
# keeps its own executable, environment, time limit and error type.
GitRead = Callable[[Sequence[str], 'bytes | None'], bytes]

_TREE_ENTRY = re.compile(rb'[0-7]{6} (blob|commit|tree) ([0-9a-f]{40}|[0-9a-f]{64})\t(.+)', re.DOTALL)


def git_tree_blobs(listing: bytes) -> dict[str, str]:
    """Map every file of a complete ``ls-tree -r -z`` listing to its object name.

    A submodule is not a file of this repository and is left out. The whole
    listing is refused when any part of it is not recognized.
    """
    if listing and not listing.endswith(b'\0'):
        raise GitSafetyError('git tree listing is incomplete')
    blobs: dict[str, str] = {}
    seen: set[str] = set()
    for raw in listing.split(b'\0')[:-1]:
        match = _TREE_ENTRY.fullmatch(raw)
        if match is None:
            raise GitSafetyError('git tree listing is not recognized')
        kind, oid, name = match.groups()
        path = name.decode('utf-8', errors='surrogateescape')
        if path in seen:
            raise GitSafetyError('git tree listing repeats a path')
        seen.add(path)
        if kind == b'blob':
            blobs[path] = oid.decode('ascii')
    return blobs


def read_git_blobs(read: GitRead, oids: Sequence[str]) -> Iterator[bytes]:
    """Yield the content of each file object, in order, with few Git processes.

    Objects are requested by the names one tree listing supplied, so no path is
    interpreted again, and the content equals ``git show <commit>:<path>``: a
    symlink yields its target text and is never followed. Sizes are asked first,
    for these objects only, and no batch expects more than
    ``GIT_TREE_OUTPUT_LIMIT`` bytes. A file that cannot share a batch is read by
    itself, under whatever limit ``read`` applies to a single file.
    """
    batch: list[tuple[str, int]] = []
    expected = 0
    for oid, size in _git_blob_sizes(read, oids):
        cost = len(_blob_header(oid, size)) + size + 1
        if batch and expected + cost > GIT_TREE_OUTPUT_LIMIT:
            yield from _read_git_batch(read, batch)
            batch, expected = [], 0
        if cost > GIT_TREE_OUTPUT_LIMIT:
            content = read(['cat-file', 'blob', oid], None)
            if len(content) != size:
                raise GitSafetyError('git object differs from its announced size')
            yield content
            continue
        batch.append((oid, size))
        expected += cost
    if batch:
        yield from _read_git_batch(read, batch)


def _blob_header(oid: str, size: int) -> bytes:
    return f'{oid} blob {size}\n'.encode('ascii')


def _git_blob_sizes(read: GitRead, oids: Sequence[str]) -> list[tuple[str, int]]:
    """Ask for every size, refusing a missing object or one that is not a file."""
    if not oids:
        return []
    answers = read(['cat-file', '--batch-check'], _object_names(oids)).split(b'\n')
    sizes = []
    for oid, answer in zip(oids, answers):
        name, _separator, size = answer.partition(b' blob ')
        if name != oid.encode('ascii') or not size.isdigit():
            raise GitSafetyError('selected git object is not an available file')
        sizes.append((oid, int(size)))
    if len(answers) != len(oids) + 1 or answers[-1]:
        raise GitSafetyError('git object sizes differ from the selection')
    return sizes


def _read_git_batch(read: GitRead, batch: Sequence[tuple[str, int]]) -> list[bytes]:
    """Accept a batch only when it is exactly the selected objects, in order."""
    output = read(['cat-file', '--batch'], _object_names([oid for oid, _size in batch]))
    contents = []
    offset = 0
    for oid, size in batch:
        header = _blob_header(oid, size)
        start = offset + len(header)
        end = start + size
        if output[offset:start] != header or output[end:end + 1] != b'\n':
            raise GitSafetyError('git object batch differs from the selection')
        contents.append(output[start:end])
        offset = end + 1
    if offset != len(output):
        raise GitSafetyError('git object batch differs from the selection')
    return contents


def _object_names(oids: Sequence[str]) -> bytes:
    return ''.join(oid + '\n' for oid in oids).encode('ascii')
