# Upgrading to Wiki Viva v10.0.0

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

Before switching to version 10, merge the action changes in open proposals.
If one stayed open, the command refuses to edit that action and leaves the page as it was.
Merge the change, or finish it with the previous version.

The command compares the action with the approved branch: the one in `approval.default_branch`
of `wiki.config.yaml`, or else `main` or `master`. In a copy without that branch or its history,
it also refuses to edit an action with older receipts. Bring the branch first:

```sh
git fetch origin main:refs/remotes/origin/main
```

Add `--unshallow` in a shallow copy. If the approved branch has another name, write that name in
`approval.default_branch` and use it in the command. A folder without Git needs nothing, nor does
a wiki that declares no name and has a single local branch.

## Optional one-time cleanup

Work on a clean branch with the new kit. Finish pending board reviews and
answer reconciliation first. The cleanup removes same-state entries,
including old comment receipts. Receipts with contribution keys stay to
prevent duplicate submissions. Dialogue, body, terminal facts and every
state transition stay on the page. Relinking the
remaining entries changes their IDs. Older IDs and edit reasons remain in
Git. Skip cleanup if another system still depends on those IDs.

On Windows, `--dry-run` works, but applying the cleanup stops with
`action_writes_unsupported_on_windows`. Skip cleanup or apply it on macOS or Linux.

```sh
wiki action compact-receipts --dry-run
wiki action compact-receipts
git diff
```

If the wiki requires a log entry, record the cleanup in its log. Run `wiki check`.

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

## Task reads and source ingestion

The 2026-12-28 review of `wiki check` and source ingestion found that
ordinary intake used the local folder route. The kit no longer authorizes
task reads by revision, folder policy or digest.

**Before switching**, look for restricted readers and denied paths. Keep a
restricted workflow on its previous version until the host isolates the
data and an operator is authorized to read the entire checkout. A folder,
a profile, a Git revision or a digest grants no access. The ordinary audit
can open any file in its inventory. Never convert a partial secret scan
into a global scan for a restricted caller.

`wiki check`, `wiki audit`, `wiki page-graph`, `wiki ingest`, `wiki llm-context-pass`
and `wiki consolidate` stop on a legacy denial in `context_access` or a `context.yaml` manifest.
A `context.yaml` that the ignore rules of the repository leave out is not a
manifest and is not opened. The ignore rules of the computer do not count.
Move restricted data outside the checkout before switching. Only after verifying
isolation, remove the old denial and repeat the checks. This migration check
does not protect the checkout from other tools or enforce per-path permissions.

- Remove the `context` and `context-flow` commands from local workflows. Retire the
  `WIKI_COORDINATION_*` settings, packet and source-stage options of
  `wiki coordination`, and protected packet and preflight requests. The
  operator index and dialogue remain. The operator reports the protected
  capability as retired. The response to `wiki coordination --profile NAME`
  keeps `coordination_context_required` and drops the `migration` object.
  Update clients to check that no task content is returned and that
  `runtime_connected` and `execution_ready` remain false.
- Remove `--context-*` selections from restricted audit, input-stage and
  methodology jobs by retiring the jobs. These flags fail before execution.
  Retire private tests importing the removed policy and packet modules.
  Test actual file isolation and historical folder contents separately.
- After confirming access, use [local ingestion](bounded-ingestion.md)
  with the same folder, source and context for preparation and recording.
  Keep original captures, dates, receipts, results and events. No page
  migration is required. Historical protected caches stay separate and
  are excluded from generic scans. Finish outstanding protected stages with
  the earlier kit.

## Finish ordinary readings before changing prompts

Without an explicit `llm.prompt_versions.context_deep_read` the default stays
at v4. Upgrading with the same version keeps the identity of ordinary folder
requests from v1 through v6. Record pending results with their original
source, context, folder, index and limits. Repeat the original `--profile`
and each `--repo` selection when recording and checking the reading.
For `wiki llm-context-pass`, give the exact saved path with `--request`
when recording. Omit `--request` with `--check`. Follow the
[local commands](bounded-ingestion.md) even if an older prompt describes
a retired route.

Before selecting a different prompt, finish each pending reading and close
its event. Check the selected source with `wiki llm-context-pass --check`
using its original selectors, then run `wiki consolidate --check`. This also
applies to wikis using the implicit v4 default. Choose v7 explicitly for
the new recording instructions. Changing versions creates a new request
and can require a fresh reading of unchanged material. Keep old receipts.

## Reviewing changes

Remove `impact` from `check.run` when convenient. An old entry is ignored.
The audit no longer accepts `--only impact`, `--only impact_closure`,
`--query-*`, `--freshness-*` or `--documentary-only`. Drop
`wiki page-graph --check --impact --base REF`. `wiki check` finds broken links
and pages that nothing links to.
Remove `freshness_reviews` from new proposal reviews. Check dependencies
during review and keep existing dates. The operator retains its source queue.

Old `context_access`, impact switches, exemptions, base and ledger paths
no longer activate these checks. The old `freshness_scope: impact` never
turns a scoped budget into a global one. Review the budget before changing
that scope. Keep `information_impact: use_scoped` if the operator still plans
source reviews. Historical requirements and acknowledgements can stay on
disk. The audit no longer demands new entries or closure fields.

Run `wiki check`, `wiki today --check` and `wiki action-queue --check` on
an authorized checkout. Secret detection, public privacy checks and nested
repository boundaries still apply.
