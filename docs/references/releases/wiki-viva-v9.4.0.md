# Wiki Viva v9.4.0

v9.3.0 let a wiki run the installed kit, without a copy of it. This version brings what still
needed the copy: the contributions, the hook before a push, the role of a coordinator and the
scripts of the wiki. It also has a command to list and change the actions. The
[changelog](../../../CHANGELOG.md#940) has every change.

## In a wiki without a copy

- `wiki contribution` works. It refused every proposal, because it looked for its checks in
  the wiki. See [Contributions](../guides/agent-contributions.md).
- `wiki pre-push --install` writes a hook that runs there, one for all the worktrees. See
  [Pre-push checks](../guides/pre-push.md).
- `wiki coordination` gives a coordinator the role of the kit in use, when the wiki has none.
- A script of the wiki imports its own code and the one of the kit. See
  [how to run it](../guides/drop-the-copy.md#a-script-of-the-wiki-that-imports-the-kit).
- The skill Wiki Viva says how to update such a wiki. It only had the sync.

## In every wiki

- `wiki action list` shows the actions in any state, and `wiki action transition` changes the
  state, the next step or the text of one. See
  [From the command line](../guides/native-action-board.md#from-the-command-line).
- The tool that takes the copy out has `--as-written`, for the pages that tell which commands
  ran on a day. See [The pages](../guides/drop-the-copy.md#1-the-pages).

## Upgrading

Use the reviewed `v9.4.0` tag after publication, on a new branch of the wiki. The installed
command does not change: the one of v9.3.0 runs this version.

If the wiki has its own `scripts/wiki_action.py`, take it out first. The new command has
`list` and `transition`, and [`wiki action-queue`](../guides/derived-action-queue.md) has the
queue.

**Without a copy of the kit**, this is all:

```sh
wiki use v9.4.0
wiki check
```

Put `wiki.lock` in the commit. A script that calls `wiki_core.drive_links` now has to say the
folder of the wiki, with `root=`. The role of a coordinator that came back to the wiki by hand
may go away again.

**With a copy**, take this version with the sync, as in
[v9.3.0](wiki-viva-v9.3.0.md#keep-the-copy-and-take-this-version-with-the-sync), with the new
tag. A wiki on a version from before v9.3.0 also does
[what those notes ask for](wiki-viva-v9.3.0.md#in-both-ways).

If the repository already has the hook before a push, run `wiki pre-push --install` once in
each clone. The new hook needs the
[installed command](../../../README.md#install). Do it before the copy goes away, because the
older hook calls the copy.
