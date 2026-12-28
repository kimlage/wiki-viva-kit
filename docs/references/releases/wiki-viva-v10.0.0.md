# Wiki Viva v10.0.0

The kit is smaller. You can change the next step of an action without adding a receipt.
You can keep your existing pages, receipts and ordinary folder readings. Before upgrading,
check who can read the whole wiki. A reader who may see only part of it now needs a
separate environment. See the [changelog](../../../CHANGELOG.md#1000).

On a Mac, `wiki desk --install` can replace the app in place without reading the Desktop folder if you keep its name and omit `--shortcut`.

## What changed

- **Actions.** The command line records changes of state and terminal evidence. Give a
  reason for a state change. Keep ordinary edit reasons in Git or the page. The board
  still records its own proofs. Upgrade readers before writers start using v8 receipts.
- **Reading.** Task packets, protected ingestion and the `context` and `context-flow`
  commands are gone. Use [local ingestion](../guides/bounded-ingestion.md) only where the
  operator may read the whole checkout. An ordinary audit can open any file in its inventory.
  A folder, a revision or a profile does not limit access.
- **Review.** Check which pages a change affects during review. Drop the impact ledger
  checks. `wiki check` still finds broken links and pages that nothing links to. Retire old
  benchmark, export and scheduling jobs. Use `wiki find` to locate evidence. Check the
  [full list of removed commands](../guides/lean-core-upgrade.md#commands-to-retire)
  for scripts and integrations that need changes.

On 2026-12-28, the tracked Python files under `wiki_core/` and `scripts/` contained
99,539 lines at v9.6.0 and 85,588 after the two rounds of removals (`9b10504e`). This counts
comments and blank lines and excludes tests, apps, tools and the launcher.

## Upgrading

**1. Prepare on the old version.** Only an operator allowed to read the entire checkout
should run the following checks. Have the approved branch and its history available.
Finish pending action changes, board answers, contributions and protected readings first.
Check local jobs against the removal list above. Keep the old kit
available for unfinished migrations. Run these commands from the wiki:

```sh
wiki version
wiki check
```

Keep each wiki's `llm.prompt_versions.context_deep_read` unchanged. If absent, it still
defaults to v4. Ordinary requests from v1 through v6 keep their identity. For a recorded
reading, use its original source, folder, context, index and limits. Repeat the same
`--profile` and every `--repo` selection if you used them. This example uses the
default profile and no external files.

```sh
wiki llm-context-pass --source memories/garden/beds.md --folder memories/garden --context garden --check
wiki consolidate --check
```

Keep the request, result and event. For an unfinished ordinary reading, record the result
with `--request` and the exact saved request path. Finish readings and close their events
before choosing v7 for the new instructions. Changing prompts creates a new request.

**2. Check access before switching.** Look for denials in `context_access` in
`wiki.config.yaml` and in `context.yaml` manifests. A tracked file still counts. Only repository
ignore rules can exclude an untracked manifest. Personal ignore rules do not count.
Stay on the previous version until the host isolates restricted data outside the checkout,
including any copies or history that a restricted reader could reach. Verify the separation
before removing the old denial. Only an operator with full access should continue.

**3. Try the version on a new branch.** To test a local checkout of the kit before publication,
replace the example path with its absolute path:

```sh
git switch -c wiki/upgrade-v10
export WIKI_KIT=/path/to/wiki-viva-kit
wiki version
wiki check
```

A legacy denial stops `wiki check`, `wiki ingest`, `wiki llm-context-pass` and
`wiki consolidate`. This is a migration warning. It cannot protect files from other tools.
If it appears, stop, return to step 2 and repeat the check after isolation.

```sh
wiki today --check
wiki action-queue --check
```

Repeat the two reading checks from step 1. Check that the same reading has no pending work.

**4. Adopt the reviewed version after publication.** Unset `WIKI_KIT` after the trial.
In a wiki without a copy, run `wiki use v10.0.0` on the upgrade branch to write `wiki.lock`.
With a copy, [sync the kit](wiki-viva-v9.3.0.md#keep-the-copy-and-take-this-version-with-the-sync)
using the new tag. Repeat the version and wiki checks in step 3 and the reading checks.
Review and merge the upgrade before cleanup. Restart any running desk with the updated
wiki. If you use the [Mac app](../guides/desk.md#the-mac-app), quit and reinstall it from
the permanent wiki folder.

**5. Optional cleanup.** Skip this if other systems use receipt IDs. On Windows, only
the preview (`--dry-run`) works. Skip cleanup or use macOS or Linux to apply it.
Start a separate clean branch from the updated approved version. Review the preview
before removing old same-state receipts.

```sh
wiki action compact-receipts --dry-run
wiki action compact-receipts
git diff
```

Check that state changes, terminal evidence and dialogue remain. Receipts needed to prevent
duplicate contributions stay. Relinking can change IDs. Git retains the original history.
Record the change in the wiki log if required, run `wiki check` and review this change
separately. See [cleanup and recovery](../guides/lean-core-upgrade.md#optional-one-time-cleanup).
