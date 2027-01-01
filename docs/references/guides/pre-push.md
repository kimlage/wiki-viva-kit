# Optional pre-push checks

Opt in per repository, in the top folder of the wiki, after reviewing this command and
the existing hook setup. It needs the
[installed command](../../../scripts/README.md#the-installed-command):

```sh
wiki pre-push --install
```

It writes the hook in a folder of its own inside `.git`, and configures
`core.hooksPath` locally. One hook serves all the worktrees of the repository. In each
push it runs the kit of the worktree that pushes: its copy of the kit or, without one,
the version in its `wiki.lock`. A worktree whose kit does not have this command, or
cannot start, cannot push until it is updated. The hook has the full path of `wiki`, so
it also works for a service whose `PATH` does not have it, and it does not follow
`WIKI_KIT`, which is for trying another kit.

Run it again when `wiki` goes to another folder. It takes the place of the hook that it
wrote before. **A hook from before v9.4.0 runs only in a worktree with a copy of the kit**,
and this also replaces it, even if somebody added lines with a `PATH` or comments, which go
away. When the kit that runs in the wiki is a copy from before v9.4.0, a clone of the kit
writes the new hook, once for the repository:

```sh
WIKI_KIT=~/wiki-viva-kit wiki pre-push --install
```

It refuses any other hook, a hook with other lines, and another `core.hooksPath`, and
changes nothing there. Do not discard what they do: put these lines in that `pre-push`,
with the path that `command -v wiki` shows. The command reads what Git writes in the
standard input, so a hook that reads it before has to give it the same text:

```sh
for word; do case $word in -*) echo "pre-push blocked: a remote starts with -" >&2; exit 1;; esac; done
unset WIKI_KIT
root=$(git rev-parse --show-toplevel) || exit 1
"$HOME/.local/bin/wiki" --root "$root" pre-push "$@" || exit 1
```

Git keeps the full path of the hook. **A clone that goes to another folder pushes without
the hook and without a warning**: run `git config --unset core.hooksPath` there, and install
it again.

The default budget is
30 seconds; timeout, failed checks, and incomplete object reads block the push.
Timeout and catchable interruption terminate the worker group. A descendant that
deliberately leaves that group, or a forced termination of the supervisor,
requires containment by the host.

For each non-deleted ref, the hook checks whitespace in the pushed tree range
and runs the kit's secret detector on introduced blobs, path names, commit
messages and tag objects, including blobs later removed before the tip. For a
new ref the hook performs one bounded `git ls-remote` query against the actual
push URL and uses its current `main` as a baseline only if present locally. A
branch that left an older `main` is checked from the commit where it left it,
which that `main` already has. When an `insteadOf` rule could rewrite the supplied URL again, or
the baseline is unavailable, the hook scans the full reachable history. A line that
`git diff --check` refuses blocks the push with the command that shows where it is. Local
remote-tracking refs are never proof of the
server's state. The server can change after the observation, so this is not a
substitute for server-side secret protection. A missing object or
more than 50 MB of candidate objects blocks instead of silently skipping the
scan. Results do not replace CI, review, server-side protection, or the full
privacy audit. It does not print matching content.

When the server has commits that the clone does not have, the block says to run `git fetch`
or `git pull` first, because Git does not reach its own explanation. A quick command that
fails is named, without what it printed.

A block names the file, the line and the kind of each finding, and never the value. A
finding that the server already has, in the same file and on the same line, does not
block: the server's tip of the pushed ref, as Git gives it, and the live `main` above
are the bases. A new finding, also the same value in a file with other contents, still blocks.
A credential of many lines, such as a private key, always blocks.

An optional consumer-owned `wiki.config.yaml` may declare additional quick
checks as argument arrays, without a shell:

```yaml
pre_push:
  quick_commands:
    - [wiki, quality-report, --check]
    - [python3, scripts/check_my_queue.py, --check]
```

Only configure commands that are safe to run automatically and finish within
the shared budget. Configuration comes from each pushed commit, not from an
uncommitted or untracked file. A command that starts with `wiki` or `wiki-viva` calls
the one that the hook runs, wherever it is installed. One that starts with `python` or
`python3` uses the `.venv` of the worktree when it is there, so nobody has to activate it,
and otherwise the Python that runs `wiki`, which has the libraries of the kit and not the
others that a script of the wiki may need. On Windows this also applies to `python.exe` and
`python3.exe`, with case-insensitive names. Explicit paths, version-specific names and
other commands are run as declared, and are looked for in the `PATH` of whoever pushes.

In a worktree with a copy of the kit from before v9.4.0, `wiki` is also looked for in the
`PATH`, and `python3` is always the Python that runs `wiki`, even when there is a `.venv`. If
a script of the wiki needs a library that only the `.venv` has, update the copy first, or
write `.venv/bin/python3` in its command.

Commands run from the working tree, so every pushed tip must be the checked-out
HEAD and tracked files must match
HEAD. The hook blocks if index flags such as `assume-unchanged` or
`skip-worktree` could hide changes, or if submodules are uninitialized or
different from the committed state. It compares raw tracked bytes to Git blobs,
so Git filters or line-ending conversions that change bytes cause a block. These checks do not establish the state of
untracked files. A repo without this
configuration runs the generic checks alone. Deleting a ref has no content to
check. The consumer is responsible for declaring any queue freshness gate.

Only on the owner's explicit emergency instruction, bypass this hook for one
push with `git -c core.hooksPath=/dev/null push ...` (use a suitable empty hook
directory instead of `/dev/null` on Windows). Record the reason and perform the
omitted validation afterwards. This does not bypass server-side policy.

## Kit main protection

The kit's `main` protection requires a PR and current base (`strict`), applies
to administrators, and does not require a GitHub approval. The required status names date from the city frontend. The Desk now runs in
Chromium at three widths, and WebKit and Firefox check direct links. The
`cockpit-v8` job checks Desk scripts, test collection and the local operator.
The required contexts are `audit-and-test`, `cockpit-v8`, `browser-journeys (desktop-1)`,
`browser-journeys (desktop-2)`, `browser-journeys (visual-mobile)`,
`browser-journeys (cross-browser)`, `snapshot-flat-windows`, and
`cockpit-browser`. Independently reviewed exact-head evidence remains required
by the kit's policy. Verify live configuration with
`gh api repos/kimlage/wiki-viva-kit/branches/main/protection`; this document is
not proof that server settings are currently applied.
