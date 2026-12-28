# Upgrading to the next major version

## Action receipts

On 2026-12-28, editing the next step with `wiki action transition` still
added a full receipt for each edit. The command now records a receipt only
for a change of state or a terminal fact. Keep the reason for other edits in
Git or in the body. The CLI requires a nonempty `--reason` for changes
of state, including completion and cancellation. Both terminal states also
require their own evidence. For an ordinary edit the reason is optional.

A v8 receipt binds the page, prior state and chain, the exact file read by
the writer, and terminal evidence. Next steps, priorities, blocker details
and text can change before or after the transition in one proposal. The
existing board and contribution workflows keep their separate proofs.
Finish pending board answers or contributions before editing the same action
in the CLI. Their replay requires a receipt for every intervening edit.
Python integrations that implement those board workflows must pass
`board_proof=True` when calling `transition_action_page`.
Readers must support v8 before writers switch. No conversion is required
for v1–v7 chains.

## Switching versions during a proposal

If a v9.5.0 CLI transition kept the step from the Git base, you can update
it in the new version before the proposal merges. For example, after
`wiki action transition action-prune in_progress --reason Started` run
`wiki action transition action-prune in_progress --next-action Review`.
The audit verifies the v6 or v7 receipt with the inherited step and every
other bound value intact. No new receipt is needed for the edit.

If the pending change also set a different step, the old receipt holds
only its digest. The new writer refuses an edit it cannot verify against
HEAD and the main branch's merge base. Merge the earlier change before
switching writers, then retry. Terminal proof and completion times stay
bound to their original receipts.

## Optional one-time cleanup

Work on a clean branch with the new kit. Finish pending board reviews and
answer reconciliation first. The cleanup removes same-state entries,
including old comment receipts. Receipts with contribution keys stay to
prevent duplicate submissions. Dialogue, body, terminal facts and every
state transition stay on the page. Relinking the
remaining entries changes their IDs. Older IDs and edit reasons remain in
Git. Skip cleanup if another system still depends on those IDs.

```sh
wiki action compact-receipts --dry-run
wiki action compact-receipts
git diff
wiki check
```

Review this as a separate change. The audit accepts only the exact compacted
history against the approved base. Preview and apply both refuse the entire
cleanup if any file to be compacted differs from HEAD or is untracked.
Commit those files first. Each write uses the action lock and checks
the original bytes again. If a page changed during the run, inspect that change
and repeat the preview. Pages already compacted need no further writes.

## Commands to retire

The 2026-12-28 review found no current wiki workflow behind these commands.
Check local scripts, checklists and tests for these names before upgrading.
Keep a checkout of the previous release available for historical exports
or unfinished one-time migrations.

| Removed | What to check |
| --- | --- |
| `performance`, `insight-job` | Retire synthetic benchmark plans. Use `wiki find` to locate evidence for a proposal. |
| `okf-export`, `okf-check`, `okf-import`, `okf-visualize` | Remove the bundle smoke test from PR checklists. Keep any existing exports. |
| `context-schedule` | Remove requests for wake advice. The kit never installed a scheduler. |
| `audit-proposal`, `scripts/wiki_sync_guarded.py` | Retire calls to these restricted entry points. Ordinary audits and sync require their own authorization and do not provide the same access limits. |
| `quadrant-contract` | Python callers can still read `wiki_core.quadrants.quadrant_contract`. |
| `migration-inventory`, `action-adopt` | Finish any old baseline migration before upgrading. Existing adoption receipts remain verifiable. |

The Python modules for failure routing and its GitHub adapter, performance
plans, insight proposals, OKF, context schedules and the old frontmatter
inventory are gone too. Remove imports of them in host adapters. The Drive
link helper, modular templates, source migration and quadrant projection
report remain available.

Check downstream tests that assert the exact IDs or positions of historical
edit receipts before compacting. Test the retained state changes and evidence
against the base. Historical edit assertions can use the original Git revision.
