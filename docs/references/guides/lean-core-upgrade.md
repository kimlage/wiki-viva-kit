# Upgrading to the next major version

## Action receipts

On 2026-12-28, editing the next step with `wiki action transition` still
added a full receipt for each edit. The command now records a receipt only
for a change of state or a terminal fact. Keep the reason for other edits in
Git or in the body. Completion and cancellation still need evidence.

A v8 receipt binds the page, prior state and chain, the exact file read by
the writer, and terminal evidence. Next steps, priorities, blocker details
and text can change before or after the transition in one proposal. The
existing board and contribution workflows keep their separate proofs.
Readers must support v8 before writers switch. No conversion is required
for v1–v7 chains.

## Optional one-time cleanup

Work on a clean branch with the new kit. Finish pending board reviews and
answer reconciliation first. The cleanup removes same-state entries,
including old comment and contribution receipts. The dialogue, body,
terminal facts and every state transition stay on the page. Relinking the
remaining entries changes their IDs. Older IDs and edit reasons remain in
Git. Skip cleanup if another system still depends on those IDs.

```sh
wiki action compact-receipts --dry-run
wiki action compact-receipts
git diff
wiki check
```

Review this as a separate change. The audit accepts only the exact compacted
history against the approved base. Each write uses the action lock and checks
the original bytes again. If a page changed during the run, inspect that change
and repeat the preview. Pages already compacted need no further writes.
