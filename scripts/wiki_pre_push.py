#!/usr/bin/env python3
"""Optional fast pre-push checks; opt in with ``--install`` per repository."""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

from _common import COMMAND, CONFIG_FILE, ROOT
from wiki_session_hook import _run_group, _terminate
from wiki_core.detectors.secrets import scan_secrets

# The hook of a repository. `wiki` finds the kit of the worktree that pushes, so one hook serves the worktrees with a copy
# of the kit and the ones without it.
HOOK = r'''#!/bin/sh
# Written by `wiki pre-push --install`, which writes it again when it is there.
wiki=%s
stop() { echo "pre-push blocked: $1" >&2; exit 1; }
# Git says the name and the address of the remote, and a remote called --help would only show the help.
for word; do case $word in -*) stop 'the name or the address of the remote starts with -';; esac; done
[ -x "$wiki" ] || stop "$wiki is not there. Install it again, and run \`wiki pre-push --install\`: https://github.com/kimlage/wiki-viva-kit#install"
# This variable tries another kit, and a push is checked by the one of its worktree.
unset WIKI_KIT
root=$(git rev-parse --show-toplevel) || exit 1
exec "$wiki" --root "$root" pre-push "$@"
'''
# What this command wrote before, for a worktree with a copy of the kit.
FORMER_HOOK = '''#!/bin/sh
root=$(git rev-parse --show-toplevel) || exit 1
if [ -x "$root/.venv/bin/python3" ]; then py="$root/.venv/bin/python3"
elif [ -x "$root/.venv/Scripts/python.exe" ]; then py="$root/.venv/Scripts/python.exe"
else py=$(command -v python3) || { echo "pre-push blocked: Python unavailable" >&2; exit 1; }; fi
"$py" -c "import yaml" >/dev/null 2>&1 || { echo "pre-push blocked: Python dependencies unavailable" >&2; exit 1; }
exec "$py" "$root/scripts/wiki_pre_push.py" --root "$root" "$@"
'''
# What may be in one of these two hooks besides its own lines: the place of the command as `shlex.quote` writes it, a comment,
# or a PATH that a person wrote for the former one to find its Python. Any other line is work of that person.
MAY_CHANGE = re.compile(r'''wiki=(?:'[^']*'|"'"|[A-Za-z0-9_@%+=:,./-])+|(export )?PATH=("[^"]*"|'[^']*'|[^\s;&|]*)|export PATH|\s*(#.*)?''')
BY_HAND = 'Put the lines of the guide in it by hand: docs/references/guides/pre-push.md, in the folder that `wiki path` shows'


class Blocked(Exception):
    pass


def run(root: Path, args: list[str], deadline: float, *, data: bytes | None = None) -> bytes:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise Blocked('time budget exceeded')
    try:
        # Git object contents may contain credentials: retain them in memory
        # only. The outer supervisor bounds and terminates the process group.
        p = subprocess.run(args, cwd=root, input=data, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=remaining)
    except (OSError, subprocess.TimeoutExpired):
        raise Blocked('command unavailable or timed out') from None
    if p.returncode:
        raise Blocked('check failed')
    return p.stdout


def git(root: Path, deadline: float, *args: str, data: bytes | None = None) -> bytes:
    return run(root, ['git', '--no-replace-objects', '--no-optional-locks', *args], deadline, data=data)


def oid(root: Path, deadline: float, value: str) -> str:
    if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', value):
        raise Blocked('invalid push object')
    return git(root, deadline, 'rev-parse', '--verify', value + '^{commit}').decode('ascii').strip()


def _lines(text: str) -> list[str]:
    return text.split('\n')


def _findings(text: str) -> list[tuple[str, int, str | None]]:
    """Each finding by its kind, its line and the text of that line, which stays in memory and is never shown.

    There is no text when the credential goes on in other lines, such as a private key or a file of Google: its first
    line is the same in every one of them, and tells nothing about the value.
    """
    lines, found = _lines(text), [(found.kind, found.line) for found in scan_secrets(text)]
    alone = {number: [other.kind for other in scan_secrets(lines[number - 1])] for _, number in found if 0 < number <= len(lines)}

    def whole(kind: str, number: int) -> bool:
        if kind == 'pem_private_key' and '-----END ' not in lines[number - 1].rpartition('-----BEGIN ')[2]:
            return False
        return alone[number].count(kind) == found.count((kind, number))

    return [(kind, number, lines[number - 1] if number in alone and whole(kind, number) else None) for kind, number in found]


def _known(root: Path, deadline: float, bases: tuple[str, ...], path: str) -> set[tuple[str, str | None]]:
    """What the server already has in this file: the kind and the line of each finding of it in a base."""
    known: set[tuple[str, str]] = set()
    for base in bases:
        try:
            content = git(root, deadline, 'cat-file', 'blob', f'{base}:{path}')
        except Blocked:
            continue  # The file is not in that base: nothing of it is known there.
        known |= {(kind, line) for kind, _, line in _findings(content.decode('utf-8', errors='replace')) if line is not None}
    return known


def _where(path: str | None, findings: list[tuple[str, int, str | None]]) -> str:
    """The file, the lines and the kinds, and never the value."""
    shown = ', '.join(f'line {number} ({kind})' for kind, number, _ in findings[:3])
    more = f' and {len(findings) - 3} more' if len(findings) > 3 else ''
    place = path if path and not scan_secrets(path) else 'a file of the push'
    return f'secret detected in pushed history: {place}, {shown}{more}'


def scan_objects(root: Path, deadline: float, new: str, old: str | None,
                 bases: tuple[str, ...] = ()) -> None:
    """Block what the push adds that looks like a credential.

    A finding that a base already has, in the same file and with the same line, is
    on the server already and does not block: this is an old value of a test, as in
    twenty files of the kit (kit issue #565). A credential of many lines always
    blocks. A base is a commit that the server has
    now, as Git or the live server said, never a remote-tracking ref, which may be
    stale.
    """
    args = ['rev-list', '--objects', new]
    if old:
        args.append('^' + old)
    objects = git(root, deadline, *args).splitlines()
    names = sorted({line.split(b' ', 1)[0] for line in objects})
    paths = {}
    for line in objects:
        name, space, path = line.partition(b' ')
        if space and path:
            paths.setdefault(name, os.fsdecode(path))
    if not names:
        return
    records = git(root, deadline, 'cat-file', '--batch-check=%(objectname) %(objecttype) %(objectsize)',
                  data=b'\n'.join(names) + b'\n').splitlines()
    objects_to_scan = []
    size = 0
    for record in records:
        fields = record.split()
        if len(fields) != 3:
            raise Blocked('object inventory incomplete')
        if fields[1] in {b'blob', b'commit', b'tag', b'tree'}:
            size += int(fields[2])
            objects_to_scan.append((fields[0], fields[1]))
    if size > 50_000_000:
        raise Blocked('secret scan exceeds local limit')
    names = [name for name, _ in objects_to_scan]
    payload = git(root, deadline, 'cat-file', '--batch', data=b'\n'.join(names) + b'\n') if names else b''
    for expected, kind in objects_to_scan:
        header, separator, payload = payload.partition(b'\n')
        parts = header.split()
        if not separator or len(parts) != 3 or parts[0] != expected or parts[1] != kind:
            raise Blocked('object read incomplete')
        length = int(parts[2])
        content, payload = payload[:length], payload[length:]
        if len(content) != length or not payload.startswith(b'\n'):
            raise Blocked('object read incomplete')
        payload = payload[1:]
        if kind == b'tree':
            # Git tree records contain raw object IDs after each NUL-terminated
            # mode/name. Scan names separately without displaying them.
            object_bytes = len(expected) // 2
            while content:
                entry, separator, remaining = content.partition(b'\0')
                mode, space, name = entry.partition(b' ')
                if not separator or not mode or not space or not name or len(remaining) < object_bytes:
                    raise Blocked('object read incomplete')
                if scan_secrets(name.decode('utf-8', errors='replace')):
                    raise Blocked('secret detected in pushed history: the name of a file or folder')
                content = remaining[object_bytes:]
        elif kind == b'blob':
            findings = _findings(content.decode('utf-8', errors='replace'))
            path = paths.get(expected)
            if findings and path and bases:
                known = _known(root, deadline, bases, path)
                findings = [found for found in findings if (found[0], found[2]) not in known]
            if findings:
                raise Blocked(_where(path, findings))
        elif scan_secrets(content.decode('utf-8', errors='replace')):
            raise Blocked(f'secret detected in pushed history: the message of {kind.decode()} {expected.decode()[:12]}')
        if time.monotonic() >= deadline:
            raise Blocked('time budget exceeded')


def quick_commands(root: Path, commit: str, deadline: float) -> list[list[str]]:
    # Read policy from the pushed commit, never from a possibly modified file.
    if not git(root, deadline, 'ls-tree', '--name-only', commit, '--', 'wiki.config.yaml').strip():
        return []
    import yaml
    try:
        config = yaml.safe_load(git(root, deadline, 'show', commit + ':wiki.config.yaml'))
        section = (config or {}).get('pre_push', {})
        commands = section.get('quick_commands', [])
        if not isinstance(commands, list) or any(not isinstance(c, list) or not c or
                any(not isinstance(x, str) or not x or '\x00' in x for x in c) for c in commands):
            raise ValueError
        return commands
    except (OSError, ValueError, AttributeError, yaml.YAMLError):
        raise Blocked('invalid pre_push.quick_commands configuration') from None


def bind_python_command(command: list[str], *, executable: str, windows: bool) -> list[str]:
    """Use the hook's selected interpreter for conventional Python aliases."""
    alias = command[0].lower() if windows else command[0]
    aliases = {'python', 'python3'} | ({'python.exe', 'python3.exe'} if windows else set())
    if alias not in aliases:
        return command
    if not executable:
        raise Blocked('selected Python interpreter unavailable')
    return [executable, *command[1:]]


def selected_python(root: Path) -> str:
    """The Python of this worktree, which may have libraries that the checks of the wiki use, or the one that runs this."""
    own = (root / '.venv/bin/python3', root / '.venv/Scripts/python.exe')
    return next((str(python) for python in own if os.access(python, os.X_OK)), sys.executable)


def bind_wiki_command(command: list[str], *, installed: str) -> list[str]:
    """Use the `wiki` that started this. The PATH of a service may not have it, or have another program with this name."""
    return [installed, *command[1:]] if installed and command[0] in {'wiki', 'wiki-viva'} else command


def verify_worktree(root: Path, expected: str, deadline: float) -> None:
    """Compare raw worktree bytes, including submodules, with the pushed tree."""
    head = git(root, deadline, 'rev-parse', '--verify', 'HEAD^{commit}').decode().strip()
    if head != expected:
        raise Blocked('consumer checks require the pushed HEAD to be checked out')
    entries = git(root, deadline, 'ls-files', '-v', '-z').split(b'\x00')
    if any(entry and (entry[:1].islower() or entry[:1] == b'S') for entry in entries):
        raise Blocked('index flags can hide changes from consumer checks')
    git(root, deadline, 'diff', '--cached', '--quiet', '--no-ext-diff', '--no-textconv',
        '--ignore-submodules=none', 'HEAD', '--')
    object_format = git(root, deadline, 'rev-parse', '--show-object-format').decode().strip()
    if object_format not in {'sha1', 'sha256'}:
        raise Blocked('unsupported object format')
    checked_dirs: set[Path] = set()
    for entry in git(root, deadline, 'ls-files', '--stage', '-z').split(b'\x00'):
        if not entry:
            continue
        metadata, separator, relative = entry.partition(b'\t')
        fields = metadata.split()
        if not separator or len(fields) != 3 or fields[2] != b'0':
            raise Blocked('index unavailable or unmerged')
        mode, expected_oid, _ = fields
        relpath = Path(os.fsdecode(relative))
        if relpath.is_absolute() or '..' in relpath.parts:
            raise Blocked('tracked path outside repository')
        path = root / relpath
        parent = root
        for part in relpath.parts[:-1]:
            parent = parent / part
            if parent not in checked_dirs:
                if parent.is_symlink():
                    raise Blocked('tracked path crosses a symlink')
                checked_dirs.add(parent)
        if mode == b'160000':
            if path.is_symlink():
                raise Blocked('submodule path is a symlink')
            top = os.fsdecode(git(path, deadline, 'rev-parse', '--show-toplevel').strip())
            if Path(top).resolve() != path.resolve():
                raise Blocked('submodule state unavailable or differs from HEAD')
            verify_worktree(path, expected_oid.decode('ascii'), deadline)
            continue
        info = path.lstat()
        if mode == b'120000' and stat.S_ISLNK(info.st_mode):
            data = os.fsencode(os.readlink(path))
            digest = hashlib.new(object_format, b'blob ' + str(len(data)).encode() + b'\0' + data)
        elif mode in {b'100644', b'100755'} and stat.S_ISREG(info.st_mode):
            if os.name != 'nt' and bool(info.st_mode & 0o111) != (mode == b'100755'):
                raise Blocked('tracked file mode differs from commit')
            digest = hashlib.new(object_format, b'blob ' + str(info.st_size).encode() + b'\0')
            with path.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1_048_576), b''):
                    digest.update(chunk)
                    if time.monotonic() >= deadline:
                        raise Blocked('time budget exceeded')
        else:
            raise Blocked('tracked file type differs from commit')
        if digest.hexdigest().encode() != expected_oid:
            raise Blocked('tracked file content differs from commit')


def remote_url_may_be_rewritten(root: Path, url: str, deadline: float) -> bool:
    """A second insteadOf rewrite could direct ls-remote to another server."""
    try:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return True
        result = subprocess.run(['git', 'config', '--null', '--get-regexp', r'^url\..*\.insteadof$'],
                                cwd=root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=remaining)
        if result.returncode == 1 and not result.stdout:
            return False
        if result.returncode:
            return True
        for record in result.stdout.split(b'\0'):
            if not record:
                continue
            _key, separator, prefix = record.partition(b'\n')
            if not separator or os.fsencode(url).startswith(prefix):
                return True
        return False
    except (OSError, subprocess.TimeoutExpired):
        return True


def check(root: Path, updates: str, deadline: float, push_url: str | None, installed: str) -> None:
    changes: list[tuple[str, str, str | None]] = []
    # Git writes a space between the fields and a line feed after each line. The name of a branch may have other characters
    # that Python takes for a space or for the end of a line.
    for line in filter(None, updates.split('\n')):
        fields = line.split(' ')
        if len(fields) != 4:
            raise Blocked('invalid Git pre-push input')
        _, local, _, remote = fields
        if set(local) == {'0'}:
            continue
        new = oid(root, deadline, local)
        try:
            old = None if set(remote) == {'0'} else oid(root, deadline, remote)
        except Blocked:
            try:
                git(root, deadline, 'cat-file', '-e', remote)
            except Blocked as error:
                if str(error) == 'check failed':
                    # Git would say this, and it stops here before it does.
                    raise Blocked('the server has commits that this clone does not have: run `git fetch` or `git pull` '
                                  'first, and push again') from None
            raise
        changes.append((local, new, old))
    # A remote-tracking ref may be stale. For a newly created ref, only an
    # observed live server main can bound the historical inventory.
    remote_main = None
    if (push_url and any(old is None for _, _, old in changes)
            and not remote_url_may_be_rewritten(root, push_url, deadline)):
        try:
            lines = git(root, deadline, 'ls-remote', '--heads', '--', push_url, 'refs/heads/main').splitlines()
            if len(lines) == 1:
                candidate, ref = lines[0].decode('ascii').split('\t', 1)
                if ref == 'refs/heads/main':
                    remote_main = oid(root, deadline, candidate)
        except (Blocked, ValueError, UnicodeError):
            remote_main = None
    for raw_new, new, old in changes:
        if old is None and remote_main:
            try:
                git(root, deadline, 'merge-base', '--is-ancestor', remote_main, new)
                old = remote_main
            except Blocked:
                # A branch from an older main: what the live main already has up to the point where the branch left it
                # is on the server, so only what came after is new. Without that point, the whole tree is checked.
                try:
                    old = oid(root, deadline, git(root, deadline, 'merge-base', remote_main, new).decode().strip())
                except (Blocked, UnicodeError):
                    pass
        # Empty tree versus tip checks the entire initial tree.
        since = old or git(root, deadline, 'hash-object', '-t', 'tree', '--stdin', data=b'').decode().strip()
        try:
            git(root, deadline, 'diff', '--check', '--no-ext-diff', since, new, '--')
        except Blocked as error:
            if str(error) != 'check failed':
                raise
            shown = old[:12] if old else since  # Git knows the empty tree only by its whole name.
            raise Blocked(f'`git diff --check {shown} {new[:12]}` found a line with a space or a tab at its end, '
                          'an empty line at the end of a file, or a conflict mark: run it to see where') from None
        scan_objects(root, deadline, raw_new, old, tuple(dict.fromkeys(b for b in (old, remote_main) if b)))
    if changes:
        commands = [command for _, new, _ in changes for command in quick_commands(root, new, deadline)]
        if commands:
            if len({new for _, new, _ in changes}) != 1:
                raise Blocked('consumer checks require the pushed HEAD to be checked out')
            verify_worktree(root, changes[0][1], deadline)
        for command in commands:
            bound = bind_python_command(command, executable=selected_python(root), windows=os.name == 'nt')
            try:
                run(root, bind_wiki_command(bound, installed=installed), deadline)
            except Blocked as error:
                shown = ''.join(char if char.isprintable() else ' ' for char in shlex.join(command))
                raise Blocked(f'{error}: `{shown}`, of pre_push.quick_commands. Run it to see why') from None


def is_ours(hook: Path) -> bool:
    """Whether this command wrote it, now or before, and nothing of anybody else goes away with it."""
    if hook.is_symlink() or not hook.is_file():
        return False
    *lines, last = hook.read_text(encoding='utf-8', errors='replace').splitlines() or ['']
    for text in (HOOK, FORMER_HOOK):
        *own, call = text.splitlines()
        if last == call and all(line in own or MAY_CHANGE.fullmatch(line) for line in lines):
            return True
    return False


def install(root: Path) -> str:
    """Write the hook that Git runs before a push of any worktree of this repository, and say what was done."""
    command = shutil.which(COMMAND) if COMMAND else None
    if not command:
        raise Blocked('the hook calls the installed command, and this was started by its file. Install `wiki`, and run '
                      '`wiki pre-push --install`: https://github.com/kimlage/wiki-viva-kit#install')
    deadline = time.monotonic() + 10

    def folder(*asked: str) -> Path:
        return Path(os.fsdecode(git(root, deadline, 'rev-parse', '--path-format=absolute', *asked).strip()))

    if not folder('--show-toplevel').samefile(root) or not (root / CONFIG_FILE).is_file():
        raise Blocked(f'the hook works on the top folder of the repository, and {CONFIG_FILE} has to be there')
    common = folder('--git-common-dir')
    hookdir = common / 'wiki-viva-hooks'
    if folder('--git-path', 'hooks').resolve() != hookdir.resolve():
        configured = subprocess.run(['git', 'config', '--get', 'core.hooksPath'], cwd=root, capture_output=True)
        hooks = common / 'hooks'
        existing = hooks.is_dir() and any(not path.name.endswith('.sample') for path in hooks.iterdir())
        if configured.returncode == 0 or existing:
            raise Blocked(f'this repository already has hooks of its own, and they were not changed. {BY_HAND}')
    hook = hookdir / 'pre-push'
    replaced = os.path.lexists(hook)
    if replaced and not is_ours(hook):
        raise Blocked(f'{hook} has lines that this command did not write, and it was not changed. {BY_HAND}')
    hookdir.mkdir(exist_ok=True)
    new = hookdir / 'pre-push.new'
    new.unlink(missing_ok=True)  # What a stopped installation left, or a link, which would be written in its place.
    new.write_text(HOOK % shlex.quote(Path(command).as_posix()), encoding='utf-8', newline='\n')
    new.chmod(0o755)
    os.replace(new, hook)  # In one step, because another worktree may be pushing.
    run(root, ['git', 'config', '--local', 'core.hooksPath', str(hookdir)], deadline)
    return 'pre-push installed for this repository' + (', in the place of the one that was there' if replaced else '')


def main() -> int:
    # Replacement refs and grafts can hide history while Git pushes originals.
    os.environ['GIT_NO_REPLACE_OBJECTS'] = '1'
    os.environ['GIT_GRAFT_FILE'] = os.devnull
    for key in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_COMMON_DIR',
                'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES', 'GIT_PREFIX'):
        os.environ.pop(key, None)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--install', action='store_true')
    parser.add_argument('--timeout', type=float, default=30)
    parser.add_argument('--_worker', metavar='COMMAND', help=argparse.SUPPRESS)
    parser.add_argument('remote', nargs='?')
    parser.add_argument('url', nargs='?')
    args = parser.parse_args()
    if not 0 < args.timeout <= 60:
        parser.error('--timeout must be greater than zero and at most 60')
    worker = args._worker is not None
    if not args.install and not worker:
        try:
            raw = sys.stdin.buffer.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ValueError
            payload = raw.decode('utf-8')
        except (OSError, UnicodeError, ValueError):
            print('pre-push blocked: invalid Git pre-push input', file=sys.stderr)
            return 1
        # The worker is another process, so it is told again the folder and the command that started this one. A `--root`
        # that was written comes after it.
        result = _run_group([sys.executable, str(Path(__file__).resolve()), '--root', str(args.root), *sys.argv[1:],
                             '--_worker', COMMAND or ''], payload, args.timeout)
        if result is None:
            print('pre-push blocked: time budget exceeded or worker unavailable', file=sys.stderr)
            return 1
        if result.startswith('FAIL:'):
            print('pre-push blocked: ' + result.removeprefix('FAIL:').strip(), file=sys.stderr)
            return 1
        if result.strip() != 'OK':
            print('pre-push blocked: invalid worker result', file=sys.stderr)
            return 1
        return 0
    try:
        if args.install:
            print(install(args.root.resolve()))
        else:
            check(args.root.resolve(), sys.stdin.read(), time.monotonic() + args.timeout, args.url, args._worker)
    except Blocked as error:
        print(f'FAIL:{error}' if worker else f'pre-push blocked: {error}',
              file=sys.stdout if worker else sys.stderr)
        return 0 if worker else 1
    except (OSError, ValueError):
        message = 'a quick check failed or could not complete'
        print(f'FAIL:{message}' if worker else f'pre-push blocked: {message}',
              file=sys.stdout if worker else sys.stderr)
        return 0 if worker else 1
    if worker:
        print('OK')
    return 0


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, _terminate)
    signal.signal(signal.SIGINT, _terminate)
    raise SystemExit(main())
