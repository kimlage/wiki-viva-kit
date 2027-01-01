# Wiki Viva v11.3.1

The Desk keeps the last successful conversation reading visible during
normal updates. The status control reports missed or stale readings.
Confirmed replies move out of pending counts and show their delivery
time. If delivery is uncertain, check the conversation before taking
any further action.

Item cards put answer choices first. You can check sources from the
project home or Sources. Work keeps the wiki's actions available when
the agent reader is off. On pages in `today.lists`, the Desk and the
commands `wiki today` and `wiki check` flag unread table rows.

## Upgrading

Existing pages, answers and settings work unchanged. Save drafts before
restarting an open Desk window. See the [11.3 setup notes](wiki-viva-v11.3.0.md#upgrading)
when upgrading from an earlier version.

Earlier reply markers lack a message identifier. Check these deliveries
in the original conversation. The Desk keeps them visible and prevents
duplicate sends.

For [Resolve](https://github.com/kimlage/wiki-viva-kit/blob/v11.3.1/docs/references/guides/desk.md#resolve), use a T3 CLI that supports
`thread start --worktree`. Select a Git project at its repository root.
The base must resolve locally to a commit at `origin/HEAD` or, without
`origin`, at `HEAD`. The review explains whether the agent will use a
separate copy or work on the original files in a folder without Git.
Check the project and the exact message before starting.
