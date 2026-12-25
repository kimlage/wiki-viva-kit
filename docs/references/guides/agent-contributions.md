# Agent contributions to canonical actions

An optional local agent can use the [native board](native-action-board.md),
[context packets and dialogue](context-coordinators.md), and the same
command `wiki contribution`. No Hermes, Dot,
provider SDK, account, scheduler or second task database is required. The agent
application already open on the project remains the executor; the kit never
launches another agent. Claude, Codex, Hermes or a manual operator can supply
reviewable material through this trusted local interface.

This increment covers **one existing action's body and its deterministic
annotation in the existing memory log**, not arbitrary files or complete
project integration. The request still has exactly one authored file; the
log annotation is generated from its link, material hash and receipt time.
Its exact append-only bytes are revalidated on every use. It is not a second
task database or an additional business claim. Lifecycle, questions, answers and direction still
use the existing canonical transition API. The contribution cannot replace
frontmatter, ownership, tool scope or authority. It preserves legitimate
canonical dialogue suffixes, with receipts checked against a known Git base;
conflicting body edits or unproved metadata changes are refused.

## Request and independent review

A request uses `schema_version: wiki_action_contribution.v1` and contains:

- `task_ref`: `{repo_id, action_id}` from the canonical wiki.
- `run_ref`: `{runtime, task_id, run_id}` with stable, nonempty strings. Runtime
  names are open vocabulary; these are references, not claims of live access.
- `session_ref`: `{session_id, coverage}`; optional `thread_id`, `turn_id`,
  `lineage` and `history_ref` remain the original author's identifiers.
  `coverage` is a nonempty string (maximum 2,000 characters) describing retained
  history and its limitations. A reference grants no transcript access and does
  not imply full history or private reasoning is available.
- `effect_key`: a stable, bounded key assigned before the material hash; reuse
  with different material is an explicit conflict.
- `files`: exactly one `{path, base_sha256, sha256, text}`. Text is the complete
  proposed UTF-8 action document, whose frontmatter must equal the known base.
  `base_commit` (full Git SHA) is recommended on that file; without it the port
  searches at most 200 ancestor changes for the pinned base hash.

`material_sha256` is optional on the request and returned by the port. Compute
it over the entire request **except that field**, using UTF-8 JSON with sorted
keys, `ensure_ascii=False`, `allow_nan=False`, and separators `(',', ':')`.
The file's `sha256` binds its complete text, not only the body. Do not change the
request or replace original run/session references after review.

The separate review object contains `material_sha256`, `reviewer_session_id`,
`evidence_ref`, `report: {criteria, findings}` and `decision: approved`. Criteria
must be a nonempty list of text criteria or structured objects
`{criterion, met: true, evidence_refs: [nonempty references]}`. Findings must be
a list; each retained finding must explicitly state `blocking: false`. Missing,
ambiguous or blocking findings refuse integration. The complete original report
is preserved, without deleting nonblocking findings to obtain approval. The
reviewer session must differ from the author session. These assertions come from the trusted local
adapter and are recorded as **independent agent/operator review**, never as a
fabricated human approval, provider execution, permission grant or CI pass.

Before integration, an independent reviewer must inspect the **generated
proposal commit**, including canonical dialogue, receipt and log annotation.
Supply a separate `head_review` with the same complete review fields plus
`proposal_commit` equal to that full Git SHA. The material review from before
preparation cannot satisfy this check. The head report stays external to the
candidate to avoid a circular commit hash; its original report and hash are
returned with the integration result. Missing/wrong head, self-review or
blocking findings refuse the merge. This is independent agent/operator review,
not human approval. The existing explicit human-review policy still applies
when enabled. A ready draft or null GitHub review decision is never a substitute.

## CLI and Git workflow API

```sh
wiki contribution prepare --root /path/to/project \
  --request /path/to/request.json --review /path/to/review.json --apply
wiki contribution publish --root /path/to/project \
  --request /path/to/request.json --apply
wiki contribution integrate --root /path/to/project \
  --request /path/to/request.json --pr 123 \
  --head-review /path/to/generated-head-review.json --apply
wiki contribution reconcile --root /path/to/project \
  --request /path/to/request.json --pr 123 --apply
```

Omitting `--apply` validates operation-specific prerequisites and performs no
effect or Git object/ref import. Preparation checks the required material
review, approved base, source reconciliation and policy/log overlap; it does
not run gates or create a proposal. Publication requires a validated retained
candidate and origin. Integration checks the PR, applicable gates, sources and
exact-head report before returning ready; pending gates remain explicit waits.
Reconciliation may query remote identities but only validates objects already
retained locally. Missing required objects are unknown, never a successful
readiness result. A successful dry run does not promise future network success
or replace the real gates. The corresponding
`run_git_workflow` operations are `prepare_contribution`,
`publish_contribution`, `integrate_contribution` and `reconcile_contribution`,
with `request`, optional `review`, `head_review`, and `pr` in the payload. Existing operator
HTTP authorization applies to this API; it is not an unauthenticated bot route.

Preparation starts from the approved Git base, creates an isolated proposal,
and invokes the real auditor, input-stage check, PR summary and diff check.
In a wiki with a copy of the kit, the first three are the ones of that copy, as
it is in the proposal. In any other they are the ones of the kit that runs
`wiki contribution`, and they work on the proposal, not on the checkout.
Consumer-owned `approval.contribution_gates` can add argv arrays of normal
project gates. Model work and auditing hold no application checkout lock.
Ref installation then revalidates HEAD, policy and source bytes under the
canonical writer's cross-process guards and Git ref CAS. It never switches the
application's branch, stages its files or overwrites disjoint WIP. The existing
memory log is a shared overlapping resource: uncommitted log changes are a
conflict, and its source bytes are revalidated under its own cross-process
guard before proposal installation and again against canonical Git before
integration. An intervening append requires reconciliation of the existing
proposal under normal project review/CI, without repeating the model/body
work, inventing a new review or granting another authority. The existing memory log receives only the generated annotation. The action's
existing history receives a body-integration receipt binding material, review,
references, effect key and before/after body hashes (plus base-comparable revisions insensitive only to terminal
newlines, matching the auditor's Git wrapper). Exact requested body bytes are
still enforced at proposal use and readback. Generated receipt time is
not a refresh of the business evidence or a waiver of freshness checks.

Publication/integration currently implements the consumer's `github_pr`
policy. Other policies return `waiting_policy_adapter`; no GitHub account is
created. Publication opens a draft. Mark it ready through the project's normal
review process. Integration checks the exact proposal head, target branch,
the configured validation policy, outstanding review/draft status and current
committed policy before an exact-head merge. An explicitly configured
`approval.require_human_review: true` additionally requires a real GitHub user
approval of that commit. The local review JSON cannot satisfy that human gate.
No access or a pending required gate is a refusal/wait, never successful adoption.
GitHub PR remains the promotion mechanism; another integration policy requires
its own explicit adapter.

### Validation when a consumer does not use remote CI

`approval.contribution_validation` defaults to `github_checks`: integration
requires a nonempty set of successful GitHub checks, preserving the public
kit's CI policy. A consumer that deliberately uses local verification can
commit this explicit policy through its normal independent review:

```yaml
approval:
  gate: github_pr
  contribution_validation: local_gates
  contribution_gates:
    - [python3, scripts/project_checks.py, --check]
```

The additional command above is illustrative; each consumer lists its real
applicable gates. Missing policy retains `github_checks`; unknown values refuse.
The request and review cannot select this policy, supply commands or substitute
successful gate receipts. An uncommitted policy change cannot enable it.

In `local_gates` mode, real integration reruns the existing mandatory gates,
documentary-support gates when applicable, and configured `contribution_gates`
in a temporary detached clone of the exact reviewed `proposal_commit`. The clone
uses retained local Git objects. Policy, and the gates of a copy of the kit, come
from that commit's approved parent, never uncommitted application files. Without
a copy, the gates of the kit are the ones of the kit that runs. Diff hygiene compares the
commit with its parent. A failure, unavailable command, changed HEAD, changed
tracked file/index or unexpected untracked output refuses promotion; normal
ignored caches remain allowed. The application checkout stays untouched.

The result identifies `validation_policy: local_gates`, `validation_commit`,
`validation_policy_sha256` and the existing `gate_receipts` with actual command,
exit code and output hash. `remote_check_receipts` reports GitHub observations
separately, including an honest empty list. No GitHub check or human approval is
created. Any observed remote check that is not successful still blocks, as do
drafts, requested changes and an explicitly required human review. Local gates
never replace independent review of the exact generated head.

After the local gates, integration rereads canonical policy and overlapping
action/log bytes, the PR and proposal head before the normal
`--match-head-commit` merge. GitHub branch protections remain authoritative; no
administrative bypass is requested. An uncertain merge still requires
reconciliation without repeating the effect. A local-mode dry run performs no
gates and returns `validation_status: local_validation_required` with
`gates_not_run: true`, rather than claiming integration readiness. Selecting
local validation never waives source freshness or independent review.

## Documentary freshness

The contribution writes only the action and its existing memory log. No hash
contract is regenerated. Migrate old support configuration using
[scoped freshness](../freshness-impact.md#migrating-from-documentary-contracts)
before preparing new contributions. Approved-parent policy, exact material and
head review, action/log CAS and readback remain required.

## Recovery and adoption coverage

A prepared proposal is identified by its Git branch and recorded effect, so a
repeated identical preparation reuses it. Source changes during preparation or
after its freeze cause an explicit conflict. Reprepare only after inspecting
that conflict; do not silently discard dialogue, replace the request, reopen a
question or rerun a model. No exclusion of all history is used as a shortcut.

After a timeout or `unknown`, call **reconcile only**. It queries the PR and
reads actual Git objects and bytes; it never repeats the merge. A failed
readback stays unknown/refused. The PR number is optional during recovery:

```sh
wiki contribution reconcile --root /path/to/project \
  --request /path/to/original-request.json --apply
```

The unchanged request/effect key locates its deterministic proposal branch.
Discovery queries only that branch in the origin repository and at most 100
matching PRs. Multiple results (including a full 100-result window) are
ambiguous. Both supplied and discovered PRs must match the complete origin,
head repository/owner, branch, target branch and exact commit identity. Every
present local or remote proposal ref must agree. A deleted branch after merge
can be read through the origin's exact PR head ref. Candidate bytes still pass
the full material, body, log, history, independent-review and reference checks
against freshly observed canonical ancestry. A second PR read detects changed
identity. No title, branch name or stored material hash alone proves the effect.

Recovery imports Git objects through unique temporary refs, then deletes only
its own refs with CAS. It updates no permanent ref, FETCH_HEAD, tag, worktree or
index; it never prepares, pushes, creates, reopens or merges. Valid retained
proposals without a visible PR return `prepared_ref_no_pr_observed` or
`published_ref_no_pr_observed`; an open PR returns `waiting_pr`, and an observed
unmerged closure returns `closed_unmerged_pr`. None authorizes repetition.
No retained ref/PR is `unknown` (`contribution_effect_not_observed`), not proof
of absence. Query and fetch failures remain unknown; conflicting identities or
bytes are refused. Coverage is the current configured proposal namespace: a
changed proposal prefix may make older evidence undiscoverable. Do not broaden
the scan or change the frozen request to force a match. No durable recovery
ledger or additional task store is introduced.

Even a successful remote merge is not proof of
local application adoption: `remote_merged` and `source_commit` report Git
facts, while `canonical_body_adopted` requires the selected checkout to contain
the merged source and matching action and generated-log bytes. Otherwise the result is
`waiting_worktree_adoption`. The operator owns that adoption; the port does not
reset, stash or update the active checkout. `served_adoption_verified` remains
false: reader/service adoption is a separate operator readback, not implied by
this receipt. Completion of one card body does not prove complete project or
runtime integration.

Tests distinguish synthetic adapter reports and mocked GitHub CI from real
local Git/CLI execution. Neither proves a model or provider was called. Public
fixtures contain only fictional content; personal configuration and material
remain in each private consumer.

## Read-only integration observation

Run `wiki integration-check --root /path/to/repo [--pr N] [--json]`
to observe GitHub proposal readiness and local branch/worktree hygiene. Without
`--pr`, the command inventories proposals, local and remote branches and
worktrees. A filtered observation does not claim that the global branch inventory
is complete. It reads destination policy from the retained object for the live
default branch and does not fetch, run gates, change refs, post, merge or clean
anything. Missing local objects, provider access, policy or a supported adapter
produce a named wait rather than a readiness claim. The GitHub adapter refuses an
inventory at its 1,000-proposal bound instead of presenting a truncated result.

Each proposal reports `integrable`, `waiting:<event>`, `fix:<finding>` or
`done`; hygiene findings are separate. Every open proposal with a completed
failing CI check on its observed head reports `fix:ci_failed` with the names of
the failed checks, even when it is a draft or awaits another condition. For a merged or closed proposal the
command reads canonical action pages from the observed default-branch commit.
When an open action cites that proposal in its next action, body or evidence
references and predates closure, it reports `fix:action_stale` with action ID,
proposal and responsible owner. A later action update or receipt is current;
terminal actions do not produce the finding. A date-only `updated_at` on or
after the proposal's closure date counts as current; an earlier date can still
be ambiguous when its possible time zones overlap closure. Absent links,
unreadable sources or missing closure timestamps are indeterminate and
name the next event and responsible role. `done` describes the proposal only
and never proves the action is closed. Links and qualified `owner/repo#number`
references identify their repository. A bare number is not attributed to this
repository when the action also cites another repository with the same number;
an explicit link to this repository still identifies it. Common file paths are
not repo references; where an extensionless path and a repo reference cannot be
distinguished, the observation waits for reconciliation. This is an advisory snapshot, not an
approval or authorization. Recheck current head, base, policy and observations
before an effect. For closed, unmerged proposals, an explicit reason comment is
checked when a branch or worktree remains, or when closure occurred after the
consumer's optional `approval.closure_reason_after` date (`YYYY-MM-DD`); the
default is no cutoff and does not inspect historical closures without residue.

For durable PR-to-action association, include the full repository-qualified PR
URL in the reason of a real action transition or contract update, using the
canonical action writer. The checker also reads that URL from a hash-intact
`action_state_history` receipt. Branch names can be reused and commit trailers
can disappear during squash, so neither is treated as an identity. An absent,
unreadable or altered receipt is not proof of a relationship; older unrelated
proposals therefore remain indeterminate until evidence is recorded. A receipt
hash detects alteration but does not by itself authenticate the author or prove
that the action was reconciled.

Consumers adopting this association contract set the exact effective adoption
instant in their own `wiki.config.yaml`, for example:

```yaml
approval:
  action_association_adopted_at: "2026-11-15T12:00:00Z" # example only
```

The cutoff is the configured timezone-aware instant, compared to the PR's
provider `createdAt`: PRs created at or before it without an association are
`informational / legacy_without_action_receipt`; PRs created strictly after it
without an association in the observed default-branch actions report
`fix:action_association_required` and an explicit warning. Open PRs also wait
for association before being called integrable. An open PR's candidate action
may exist only on its head, which this canonical-base observation does not read;
verify that head and reconcile the new PR with its canonical action before
closure. A missing or
invalid cutoff, creation timestamp, or action source remains a distinct wait;
none is silently classified as legacy. This is an advisory command, whose zero
exit code means the observation succeeded, not that every association exists.
The example is not the private wiki's adoption date: record its real effective
instant in the consumer migration when that contract is adopted.
For example, a consumer may set:

```yaml
approval:
  closure_reason_after: 2026-01-01
```

The cutoff comes from the proposal's destination branch; if that historical
branch was deleted, the current default-branch policy is used. An unreadable
policy on an existing destination produces a named wait. A branch demonstrably
reused by an open proposal is not treated as residue of the closed proposal.
With `--pr`, a remaining same-name branch needs a reuse check even when its head
matches, because the filtered view does not include other proposals.
Use `Disposition-Reason:`, `Motivo:` or `Reason for closure:`; an unrecognized
comment leaves `waiting:verify_closure_reason`. An invalid cutoff or unavailable
closure timestamp produces a named wait. An orphan branch or a
worktree finding does not authorize deletion.

The GitHub adapter accepts an independent native approval on the exact commit
with the full SHA in its body, or a comment by a different GitHub account from
the proposal author with separate lines `Head: <full SHA>` and `Review:
approved`. A comment claiming another reviewer under the author's own account
cannot establish independence. `Responsible-Thread: <thread reference>` in an
exact-head comment supplies the optional routing field. Shared-account agent
reviews therefore need independent verification outside this adapter.

With `require_human_review: true`, the GitHub adapter reports
`waiting:human_review_identity`: GitHub's `User` account type cannot establish
that a human operated a shared account. The integrator verifies the owner's
approval under the destination policy. With `local_gates`, the command may report `integrable` when the integration
operation is the next executable step; `required_at_integration` explicitly
requires running local gates on the exact head. It does not claim they passed:
the existing contribution contract reruns them, and a comment cannot replace
that run. The JSON `pending` array retains all simultaneously observed waits. For a destination
without a supported policy adapter, follow its own repository rules; this
command cannot infer them from prose.
