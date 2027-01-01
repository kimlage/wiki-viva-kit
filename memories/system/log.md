---
page_id: system-memories-log
page_type: system_log
context: system
visibility: private_self
updated_at: 2027-01-01
stale_after_days: 180
sources_policy: append_only_memory_changes
gate: github_pr
sensitive_data_policy: private_sensitive_allowed
---

# Memory log

Append-only record of changes in the [memories/](../index.md) layer.

## [2027-01-01] The name of an ingestion proposal

The [ingestion flow](wiki/ingestion-flow.md) says that the name of a proposal ends
with a short hash of its source address, so two sources with the same name keep a
proposal each. The [notes of version 12.0.1](../../docs/references/releases/wiki-viva-v12.0.1.md)
list the corrections of this version.

## [2026-12-29] The Desk and the retired city

The [command reference](wiki/command-reference.md) no longer lists the synthetic
city builder or its hosting preview. The [Desk](../../apps/wiki-desk/README.md)
has its own browser tests. The [local operator](../../docs/references/guides/local-operator.md)
and snapshot commands still work without a bundled client.

## [2026-12-28] Local source intake and historical records

The [ingestion flow](wiki/ingestion-flow.md) uses the original source, folder
and recorded request. The [audit guide](wiki/gates-and-audit.md) keeps secret
and public privacy checks. The [upgrade steps](../../docs/references/guides/lean-core-upgrade.md)
explain how to retire restricted reads and keep earlier events and receipts.

## [2026-12-28] Action history and retired commands

The [command reference](wiki/command-reference.md) lists the tools that remain.
The [upgrade guide](../../docs/references/guides/lean-core-upgrade.md) explains
how to keep the state changes and evidence when removing ordinary edits.
The [perceptive layer](wiki/perceptual-layer-insight.md) describes how to review
a proposal from the underlying sources.

## [2026-12-25] A button on the desk to read the sources again

The [command reference](wiki/command-reference.md) says that the desk has an Update button, in a
wiki where a source says who reads it. This change does not renew source dates.

## [2026-12-25] A page of the desk for the work of the agents

The [command reference](wiki/command-reference.md) says that the desk has one more page, Work, in a
wiki with `work.agents` on. This change does not renew source dates.

## [2026-12-25] A command that says what is happening

The [command reference](wiki/command-reference.md) has `wiki work`, which puts together the
list of the day, the proposals on GitHub and the conversations of the agents on this computer.
This change does not renew source dates.

## [2026-12-25] A command to read the sources again

The [command reference](wiki/command-reference.md) has `wiki refresh`, which says when each
source was last read and keeps the state of a round that reads them again. This change does
not renew source dates.

## [2026-12-25] The link to causal review leads to a section that exists

The [gates and auditing](wiki/gates-and-audit.md) page linked a section of the freshness
reference that the reference no longer has. The link now leads to the section that says
causal receipts are retired. This change does not renew source dates.

## [2026-12-25] A command to list and change the actions

The [command reference](wiki/command-reference.md) has `wiki action`, which lists the actions
in any state and changes one through the writer of the action board. This change does not
renew source dates.

## [2026-12-25] A relation field may be left out

The [gates and auditing](wiki/gates-and-audit.md) page says that the audit accepts a page
of the ontology without a relation field as it accepts one with an empty list. This change
does not renew source dates.

## [2026-12-25] An ingestion event has no date of review

The [gates and auditing](wiki/gates-and-audit.md) page says that an ingestion event and a
closed log are not among the pages past their review date. This change does not renew
source dates.

## [2026-12-25] Say where a generated page is not written

The [daily operation](wiki/daily-operation.md), the [ingestion flow](wiki/ingestion-flow.md),
the [gates](wiki/gates-and-audit.md) and the [governance of PRs](wiki/pr-governance.md) say
that a page kept as a [short text](../../docs/references/guides/generated-pages.md) is not
written with its command. This wiki keeps the contents of its four generated pages. This
change does not renew source dates.

## [2026-12-25] Write the commands by their name

The [operations](../operations.md), the [input stage](input-stage.md), the
[source registry](source-registry.md) and the [operational pass](operational-pass.md)
have the commands by their name, as the generators now write them. The
[command reference](wiki/command-reference.md) says how to ask for the options of a
command. This change does not renew source dates.

## [2026-12-24] List the installed command

The [command reference](wiki/command-reference.md) has the command `wiki`, which runs the
others in the version of the kit that each wiki names. This change does not renew source
dates.

## [2026-12-23] Say that an old entry of the log is not rewritten

The [gates and auditing](wiki/gates-and-audit.md) page says that an old entry of the
log or of an ingestion event may cite a file that is gone, and that only what a
proposal writes there is judged. This change does not renew source dates.

## [2026-12-23] Read the types and the templates of the kit

The [gates and auditing](wiki/gates-and-audit.md) page says that the check of the
methodology reads in the kit a template that the wiki does not have, and that it no
longer asks for the files of the program. This change does not renew source dates.

## [2026-12-23] Ask for one check in the pages of the system

The [command reference](wiki/command-reference.md), the
[daily operation](wiki/daily-operation.md), the [architecture](wiki/architecture.md),
the [privacy](wiki/privacy.md), the [approvals](git-approvals.md) and the
[privacy perspective](perspectives/privacy-publication.md) ask for the check of the
whole wiki where they listed the older commands, and so does the page of the
[kit](wiki-viva-kit.md). The [gates and auditing](wiki/gates-and-audit.md) page says
which fields are judged only by the path of a page. This change does not renew
source dates.

## [2026-12-23] Describe the new checks of the audit

The [gates and auditing](wiki/gates-and-audit.md) page tells of the checks of the
page headers and of the repeated text, and that the check of relations reads every
page of the memory. This change does not renew source dates.

## [2026-12-22] Index the check of the whole wiki

The [command reference](wiki/command-reference.md) and the
[gates and auditing](wiki/gates-and-audit.md) page list the command that checks the
whole wiki in one run. This change does not renew source dates.

## [2026-12-22] Index the answers that the desk can record

The [command reference](wiki/command-reference.md) says that the desk writes the
answers of the owner when the wiki has them on. This change does not renew source dates.

## [2026-12-22] Index the answers of the list of the day

The [command reference](wiki/command-reference.md) says that the read-only list of
the day also shows what the owner answered. This change does not renew source dates.

## [2026-12-22] Index the desk

The [command reference](wiki/command-reference.md) lists the local, read-only page
for the list of the day. This change does not renew source dates.

## [2026-12-22] Index the list of the day

The [command reference](wiki/command-reference.md) lists the read-only command
for what waits for the owner today. This change does not renew source dates.

## [2026-11-15] Update queue projection inputs

The [cockpit](../operations.md) and [operational pass](operational-pass.md)
declare action pages as queue inputs. No source date was renewed.

## [2026-11-15] Index derived action queue

The [command reference](wiki/command-reference.md) lists the read-only derived
queue and its validation. This change does not renew source dates.

## [2026-11-14] Index optional pre-push checks

The [command reference](wiki/command-reference.md) lists the opt-in local
pre-push command. This change does not renew source dates.

## [2026-11-14] Update source registry projection

The [source registry](source-registry.md) declares its exemption input. This
generated update does not renew source dates.

## [2026-11-14] Index read-only integration observation

The [command reference](wiki/command-reference.md) lists the read-only
integration observation CLI. This change does not renew source dates.

## [2026-11-14] Index optional session hooks

The [command reference](wiki/command-reference.md) lists the optional session
hook adapter. This change does not renew source dates.

## [2026-11-12] Restore authorized Drive publication

Restore [Drive publication](../../scripts/wiki_drive_publish.py) under the owner's
direction to remove the general suspension introduced by
[PR #236](https://github.com/kimlage/wiki-viva-kit/pull/236) and propagated by
[PR #239](https://github.com/kimlage/wiki-viva-kit/pull/239). Keep per-file and
destination authorization, privacy, secrets and local dry-run. Public synthetic
tests cover the code only; concurrency and interrupted-effect limits remain in
[issue #234](https://github.com/kimlage/wiki-viva-kit/issues/234). No Drive account
was authenticated or used. Historical suspension records and source dates remain.

## [2026-11-09] Record Drive publisher suspension

The [command reference](wiki/command-reference.md) identifies the publisher's
offline planning mode and temporary suspension. No source date was renewed.

## [2026-11-05] Align source workflow references with folder authority

The [ingestion flow](wiki/ingestion-flow.md), [gates](wiki/gates-and-audit.md)
and [command reference](wiki/command-reference.md) distinguish host-bound
folder stages from the shared-cache compatibility route and retired v1 flags.
This update does not verify or renew any source date.

## [2026-11-04] Make local folder entry discoverable

The [ingestion process](ingestion-process.md) and [meta-wiki](wiki/index.md)
link the local folder route and distinguish its coverage from the approved v1
packet. This documentation change did not refresh or verify a source.

## [2026-11-04] Document independent Git reader

The [command reference](wiki/command-reference.md) lists the reader for an
explicitly selected file and revision in a local independent repository. No
source verification date was renewed.

## [2026-11-03] Clarify ingestion command examples

The [command reference](wiki/command-reference.md), [ingestion flow](wiki/ingestion-flow.md)
and [gate guide](wiki/gates-and-audit.md) show approved source-bound ingestion
and recording commands. The [bounded ingestion guide](../../docs/references/guides/bounded-ingestion.md)
identifies compatibility mode and the retained legacy prompt examples. No source
verification date was renewed.

## [2026-10-30] Scoped information dependencies and source review

The [shared contract](../../docs/references/guides/information-impact.md)
separates integration integrity, dependent review and readiness for declared
current use. The [input stage](input-stage.md), [operational pass](operational-pass.md)
and [operation cockpit](../operations.md) declare their actual projection fields;
navigation and diagnostic records keep their separate meanings. These producer
declarations preserve the visible publication text and dates. No source was
refreshed or factually verified by this migration.

The public wiki exercises the shared scoped policy with no source executor
qualified by default. The existing native source queue retains obligations,
attempts and unresolved provenance; collection cannot clear factual review.
The reader reports verification scope, observation date and concrete impediments.
Execution retains its own revision-bound admission and explicit model policy.

## [2026-10-29] Count unrelated freshness debt once

The [auditor](../../scripts/wiki_audit.py) enriches an existing stale-page warning
with its impact scope instead of emitting the same debt twice. Unknown evidence,
other diagnostics, global budgets and factual blockers remain unchanged. The
[freshness guide](../../docs/references/freshness-impact.md) explains the count;
synthetic Git tests cover both unrelated debt and subsequent factual edits.

The normal browser gate also exposed a pending agent-capability probe that was
aborted only by React cleanup after entering demo. The existing synchronous
navigation guard now cancels that probe too. A regression test fails before
the fix and passes only when cancellation occurs in the same navigation task.
The browser network check compares response completion and navigation using
browser timestamps, so delayed delivery of a Node event cannot misclassify a
response completed before navigation. It retains pending reads from before
the observer mark and rejects new requests or completed reads crossing demo.

## [2026-10-15] System | Readable action outcomes

- Separate recorded action state from unverified current executor connection and
  general automation in the [native board](../../docs/references/guides/native-action-board.md).
- Open related artifact pages through the existing reader, display human page
  titles, and preserve original dialogue and completion receipts in details.
- Public synthetic checks cover terminal read-only navigation, retained provenance,
  inert local paths and unchanged literal events. No runtime or authority change.

## [2026-10-14] System | Explicit context coordinators

- Added [context coordinator routes and packets](../../docs/references/guides/context-coordinators.md) over canonical action identities, with shared bootstrap, scoped pages, revision hashes and unmapped-action reporting.
- Added atomic next-step directions and append-only questions/linked answers on action pages, with v4 receipts compatible with prior history. Account requirements are explicit and unverified until the executing service confirms them.
- The native board displays and filters coordinators while preserving domain owners. Runtime admission and execution remain disconnected and cannot be inferred from packet generation.

## [2026-10-14] System | Native action board

- Added the [native action board](../../docs/references/guides/native-action-board.md)
  over canonical action pages, with context filters, source reading, guarded
  state/priority edits and receipt v3 compatibility with v1/v2 history.
- Added same-origin loopback UI hosting and an optional Hermes Desktop view of
  the same board. No task import, executor activation or private fixture.

## [2026-10-06] System | Synthetic Vercel preview command

- Added `wiki_vercel_preview.py` to the [command reference](wiki/command-reference.md).
  It packages only the committed public demo for a read-only Vercel function,
  with immutable outputs, pinned integrity and explicit JSON route errors.
- The [deployment guide](../../docs/references/templates/deploy/web-cockpit/README.md)
  documents the separate provider-authentication check and consumer-owned C3
  catalog update. The command does not export consumer memory, configure access
  or deploy; existing static and local-operator defaults remain unchanged.

## [2026-10-06] System | Independent PR review policy

- The kit requires a reviewer independent of the author, who may be another
  agent or a human, plus all applicable gates and CI on the reviewed head.
  Review records identify the reviewer, SHA, findings and resolution; a head
  change requires renewed review. Agent review is not human review.
- Aligned [Git approvals](git-approvals.md),
  [PR governance](wiki/pr-governance.md), the
  [operational contract](operational-wiki-contract.md) and portable operating
  references with [AGENTS.md](../../AGENTS.md).
- Consumers retain their own review policy. Privacy, secret detection, proposal
  transitions, legacy identifiers and historical evidence remain intact.
  This policy does not configure hosting, access controls or credentials.

## [2026-08-28] System | V8.1 source operations consolidated for downstream migration

- Consolidated the v8 living-world runtime with the dedicated source operations
  workspace while preserving the v8 operator security contract.
- Added portable migration guidance for existing consumers, including additive
  source-contract migration and generated source/cockpit read models.
- Confirmed that v6-to-v8 replacement is a downgrade and must be rejected at B0;
  downstream adoption now pins the v8.1 tag and exact kit SHA in `kit.lock`.
- Corrected snapshot freshness to use the snapshot's declared `generated_at`
  date so reproducible fixtures and deployed snapshots do not drift with the
  host clock.

## [2026-08-27] System | Source operations workspace and lifecycle contract

- Added a self-contained two-dimensional source workspace with persistent
  source registry, record inspection, source-level refresh, governed
  configuration previews and operation history.
- Separated source scope (`item`, `collection`, `account`, `endpoint`,
  `repository`) from lifecycle (`one_shot`, `on_demand`, `event_driven`,
  `recurring`). Only recurring sources can become due from elapsed time.
- Source refresh now inventories the full declared source or RAW collection so
  it can detect new, changed, removed or inaccessible records; selecting one
  record no longer narrows a folder refresh to one file.
- Clarified the honest pre-ingestion state as "registered, not yet ingested".
  Existing ingest evidence takes precedence over contradictory legacy `never`
  metadata.
- Updated the public methodology recipe and generated source registry to the
  explicit source-kind and lifecycle contract.

## [2026-08-26] System | Methodology source migrated and meta-wiki refreshed

- Versioned the compatible correction as Wiki Viva `v6.9.3`, aligning the
  runtime version, public release notes and downstream upgrading guidance.
- Verified that this repository is the Wiki Viva Kit documenting its own
  operation through the [meta-wiki](wiki/index.md), while downstream consumer
  wikis own their domain-specific sources.
- The complete public source inventory remains one canonical source, one
  [source configuration](../sources/config/wiki-viva-methodology-v5.md) and one
  [input channel](input-channels/methodology-reference.md).
- Migrated the existing methodology source to the `wiki_source_recipe.v1`
  contract introduced after that source was created: repository platform,
  stable locator, one selected stream, explicit targets, on-demand schedule and
  no authentication requirement.
- Ran a new deterministic ingest and delegated deep read with no secret or PII
  finding, then closed the real
  [2026-08-26 ingestion event](ingestion/events/2026-08-26-wiki-viva-methodology-v5-md.md)
  into the root entity, meta-wiki index, architecture and ingestion process/flow.
- Updated the architecture to match the implementation: configuration uses
  PyYAML `safe_load` plus strict validation, and recipes are execution manuals,
  not automatic connectors or credentials.
- Clarified that derived cursors are processing checkpoints, while the closed
  event and versioned sync receipt prove canonical completion. The source read
  model now uses that receipt as a clean-clone freshness fallback only for a
  single selected stream; multi-stream sources still require individual cursors.
- Completed the pinned provenance contract for every current page type:
  methodology-backed rules and perspectives reference the canonical source;
  generated dashboards and subjective journals now make `source_refs` optional
  instead of forcing an invented evidence relationship.
- Made web snapshots date-deterministic: page, operation, source-stream and
  template-block freshness now use the snapshot's declared `generated_at`
  instead of drifting with the machine's current date; `--out` also accepts an
  external directory and reports an absolute path instead of failing after the
  snapshot was written.

## [2026-07-16] System | Public branches consolidated before main review

- `wiki/integracao-final-20260716` now contains the complete v8 living-world
  line, the simple B0/C1/C2/C3 kit-sync flow and the current `origin/main`
  fixes for configured language, audit newline preservation and atomic job
  records. The branch has not been promoted to `main`.
- The isolated Cycle 1 performance work was ported as a public-synthetic,
  fail-closed evidence harness. It instruments ingestion and snapshot loading,
  provides deterministic fixture profiles and keeps heavy profiles behind
  explicit plan and authorization checks.
- Superseded public plan, rehearsal, package and portability branches were
  joined by ancestry while retaining the integration tree. Their historical
  commits remain reachable, but retired lanes, capsules and certification
  files were not restored.
- The separate private-mirror lineage remains excluded from the public
  integration boundary. Branch and worktree deletion follows only after the
  consolidated tree passes the normal project gates.

## [2026-07-12] System | Configured-language CLI regression coverage

- The quadrant contract CLI regression test now compares output with the
  repository-configured language instead of assuming English, so localized
  downstream wikis exercise the same contract without patching the shared suite.
- [Operational pass](operational-pass.md) was regenerated for the current
  source/action/context state required by CI.

## [2026-07-12] System | V8 rc8 pins S9 with exact public and private automated proof

- Current public payload `S9` is
  `b45378d37e96eed04fb355392d10bd8471c5fda7`; package
  `wiki-viva-v8-rc8` pins that exact subject. Its complete 102-cell browser,
  1,356-test Python, 489-test frontend, 106-test Node and deterministic public
  matrix pass on that exact subject; no historical count is promoted to S9.
- Historical rc4/S4 and rc5/S6 remain immutable. `S7=fa83a705...` closes
  RT-142 by replacing invented `pages.snapshot_id` proof with manifest
  integrity and accepting the current action migration event kinds.
  `S8=d0a6168c...` closes RT-143 by observing the atomic
  `/api/snapshot/boot` envelope consumed by the UI; its 102/102 public and 2/2
  downstream receipts remain S8-only evidence.
- S9 implements RT-144 after real 390x844 inspection found inner label overflow
  in all five mobile view controls despite zero document overflow. Mobile icons
  are hidden, spacing is tightened and the regression requires five controls
  with zero `scrollWidth - clientWidth` overflow.
- The exact private S9 adoption passed 2/2 mandatory downstream cells on the
  first attempt in 7.8 seconds with 0 skips/retries. Redacted preflight
  aggregates are 562 pages, 772 temporal events, one active pack and one
  adapter file. Manual mobile reinspection measured five 62 px controls,
  44 px minimum height and zero inner/document overflow; Timeline exposed 772
  events across sanitized lane counts 143/29/11/8/562/19.
- The official read-only upgrade preflight consumed current gate evidence bound
  to the exact private subject and returned ready with 0 blockers, toolkit
  drift 0, five required gates passing, a real snapshot and one expected
  local-overrides warning. The redacted report stays in the private ignored
  evidence cache; its public-safe SHA-256 is
  `0e38c895350097485f701f8a2285ed604d4744f626b4db34fef3a62bc9614e23`.
- Independently revalidated Claude direction remains future kit input, not rc8
  evidence: Setup Studio, a contract interview wizard, Quiet Reference
  Library/Knowledge Garden, Module Orbit plus bento docks, and separate pack
  series for finance, teams, PDLC, notes, studies and references.
- RT-145 records a non-blocking P2 observability residual: closing/reloading a
  client during a large atomic boot write can log expected
  `BrokenPipeError`/`ConnectionResetError` tracebacks. A future narrow
  write/flush guard and aborted-client test must not hide serialization or
  unexpected server faults.
- Human conceptual, privacy and VoiceOver review, merge and external E5 remain
  mandatory before any tag. Consumer-semantic evidence for RT-09/10/29/33/36,
  RT-47 and RT-48 also remains explicit; the exact public/private automated
  suites and machine-readable upgrade preflight are complete.

## [2026-07-12] System | V8 rc5 closes downstream attestation and observer boundaries

- Current public browser-closure payload `S6` is
  `b852a992afa3eae64e220c461c2eff052572377c`; package
  `wiki-viva-v8-rc5` pins that exact subject. Historical rc4/S4 remains
  immutable evidence for its own parser and live-to-demo closure.
- Immediate predecessor `S5=605ad66b...` closes RT-138 by shipping
  `assets/FIRST_PARTY_ASSET_LICENSE.md` instead of referencing an absent
  downstream `../../LICENSE`, and closes RT-139 by including `presentation`
  when the downstream E2E independently recomputes pack composition.
- Exact `S5` passed 1,356/1,356 Python tests, 489/489 frontend tests, 106/106
  Node gates and the deterministic non-browser stack. Those counts remain S5
  evidence. Exact `S6` independently repeated 1,356/1,356 Python tests in
  346.27 seconds with the two known multiprocessing warnings.
- `S6` closes RT-140 by measuring each observed request against its route at
  start and finish and forcing the actual live-to-demo transition in the
  regression. Exact `S6` passed 102/102 browser cells on the first attempt,
  with 0 skips/retries in 6.0 minutes; retained result:
  `public-mrhjnxhu-0b3e0e14-d9d3-430c-9b11-8c03b3bb3fed/run-result.json`.
- RT-141 records one non-blocking P2 hygiene residual: the runtime
  `.wiki-viva/pack-operation.lock` path still lacks a portable ignore contract.
- The private pilot remains in upgrade. Exact rc5 import, protected downstream
  reconciliation and the redacted real-data operator/browser proof are still
  mandatory before adoption can be claimed.

## [2026-07-12] System | V8 rc4 closes real parser and live-to-demo boundaries

- Final public pressure payload `S4` is
  `f7c9d0ad837b303e388b3b1c1dbaaeff9df3b1bb`; package
  `wiki-viva-v8-rc4` pins that exact subject.
- A real downstream audit proved that the action writer's valid default YAML
  was outside the flat frontmatter parser's accepted subset. Intermediate
  `S3=8904d69d...` introduced indented sequences and unwrapped long scalars;
  exact replay of four legacy terminal actions then produced zero flat-parser
  and transition diagnostics.
- The exact `S3` browser run was rejected at 101/102 when one live manifest
  completed between `popstate` and the demo render. `S4` moves abort to the
  navigation notification and retains effect cleanup as an idempotent guard.
- Exact `S4` passed 1,356/1,356 Python tests, 489/489 frontend tests, 106/106
  Node gates and 102/102 browser cells on the first attempt with 0
  skips/retries in 5.9 minutes. Audit is 0 errors / 6 date-driven warnings;
  methodology, operation, input stage, 26-payload snapshot, demo, packs,
  build, architecture, assets and bundle are green.
- The private pilot already holds exact rc3 with zero portable drift. Its next
  boundary is the reviewed three-file rc4 import, Finance pack installation,
  regenerated real artifacts and the non-skippable downstream browser proof.

## [2026-07-12] System | V8 rc3 pressure payload proven

- Public pressure payload `S2` is
  `f0936539ca44c34ff5eacf5817b22ff9451b9cef`; historical `S=b781882a...`
  remains immutable evidence for its exact subject.
- Exact `S2` passed 1,355/1,355 Python tests, 489/489 frontend tests, 106/106
  Node gates and 102/102 public browser cells on the first attempt with 0
  skips/retries in 6.4 minutes. Normal audit remains 0 errors / 6 date-driven
  freshness warnings; demo, build, architecture, assets and bundle are green.
- The delta closes config-driven portable links, acyclic source integration,
  content-bound pre-gate action adoption, exact reverse-order rollback with a
  disposable Git proof, JSON/Markdown fixture parity and one broken demo link.
- A ninth read-only Claude checkpoint recovered the completed structured
  workflow behind the visible rate-limit stop. It produced the rollback/report
  residuals above and four future design directions, but no repository write or
  second plan.
- Upgrade package `wiki-viva-v8-rc3` pins `S2`. The next gate is faithful
  private import, Finance pack activation, real-data audit/operator/browser
  proof and a redacted three-boundary migration report.

## [2026-07-12] System | V8 exact public payload proven; private adoption next

- Portable payload `S` is
  `b781882a11e8bbac3ae9684d199979a1f4ee1bf7`. Its first 102-cell browser
  attempt was rejected at 84 passed / 18 failed; the failure exposed a real
  compatibility-route write bug, stale browser expectations and measurable
  short/tall-phone occlusion.
- After the corrections, exact `S` passed 102/102 public browser cells on the
  first attempt with 0 skips/retries in 5.8 minutes, 1,339/1,339 Python tests
  with 0 skips in 355.06 seconds, 489/489 frontend tests and 106/106 Node gates.
  Build, architecture, assets, snapshot, packs, demo, bundle and matrix gates
  are green; browser closure remains deliberately narrower than full release.
- Upgrade package v2 and the current release-truth plan now pin exact `S` and
  declare the temporal, appearance, asset, experience-pack and downstream
  adapter contracts. Consumer-owned config, memory, pack lock, adapter manifest
  and runtime config remain blocked from portable import.
- Eight process/filesystem checks found no newer Claude-authored project plan,
  repository edit, test result or screenshot. The detached Claude worktree is
  historical July 1 material; only previously recovered and independently
  reproduced observations were consolidated.
- The next required boundary is the private pilot: read-only preflight, Finance
  dry-run, three reviewable commits, real operator identity, non-empty
  Chronoscope, themes, desktop/mobile/fallback and the two mandatory downstream
  browser cells. Human merge/tag and external E5 authority remain pending.
- The first redacted private preflight correctly blocked blind import: the
  branch, pinned source, real snapshot and privacy checks passed, while 1,486
  portable differences and unsafe historical drift-ignore patterns remained.
  Package v2 now treats CI workflows as consumer-owned policy. Private-only
  tests/scripts must move under the already blocked private extension surface.
  The follow-up semantic read proved that page-type local overlays are not yet
  loaded by the runtime, so dependency and base page-type/template registries
  are now protected consumer-owned merge surfaces: preserve local extensions,
  add public minimums and prove the merged result instead of claiming a
  nonexistent overlay capability.
- A second semantic check found that one upstream test intentionally assumes
  the public English fixture while the private suite correctly exercises its
  Portuguese configuration. Package v2 therefore protects the complete
  downstream test suite as consumer-owned integration policy. Public core tests
  remain proven on exact `S`; the private suite remains mandatory on exact `P`
  without byte-copying incompatible test policy between repositories.
- The private audit also proved that `wiki_audit.py --public-export` is not a
  valid whole-repository preflight for a private PII-bearing wiki: it correctly
  blocks private pages when forced through the public boundary. Package v2 now
  requires normal private audit before import and reserves public-boundary proof
  for the redacted migration report. Toolkit drift evidence is likewise the
  package-aware pinned-tree comparison, not the legacy prefix-only script.

## [2026-07-11] System | V8 release readiness reopened

- A current-HEAD public code review, real-browser navigation/UX pass and
  sanitized private-downstream validation reproduced release-blocking gaps
  that the prior green ledger did not cover.
- The v8 implementation remains the architectural foundation, but its release
  status is blocked until privacy projection, canonical action state, Genesis,
  keyboard focus, route transitions, mobile target stability, snapshot
  atomicity and ingestion-event truth pass current closure tests.
- The single active correction and extension contract is the
  [release truth, temporal world and experience packs plan](../../docs/references/proposals/wiki-viva-release-truth-temporal-world-experience-packs-plan-2026-07-11.md).
- The plan sequences stabilization before a temporal kernel, clearer visual
  themes and complete installable experience packs. Public synthetic fixtures
  remain the proving ground; private data is used only as sanitized downstream
  pressure.
- A second-agent checkpoint was recovered and adjudicated rather than treated
  as evidence by volume. Independent reproduction confirmed Genesis 0 and
  Galaxy, refuted the alleged native-Enter and out-of-viewport mobile failures,
  and found a Sources-URL/Quadrants-runtime identity split.
- The adversarial pass also elevated revision-mixed dynamic reader content and
  destructive unowned snapshot output to P0, and independently confirmed that
  the former default loopback CORS trust exposed the nonce/mutation surface to
  another local browser app. The public worktree now uses default-deny direct
  CORS, a same-origin Vite proxy and a versioned security handshake that rejects
  stale operator processes before mutation.
- Public closure candidates now cover fail-closed export projection, explicit
  Genesis empty-world state, native keyboard traversal, canonical/legacy action
  state parity, revision-bound content, owned output promotion, deploy-boundary
  preflight, WebKit target geometry and actionable source-lifecycle authoring.
  They remain uncommitted review candidates, not release evidence.
- The post-review non-browser ledger is now 787 Python tests with zero skips,
  402 frontend tests, 15 static gates, clean build/bundle, deterministic
  methodology/operation/input/demo checks and normal/public audit with zero
  errors. Hypothesis is required so frontmatter collection fails loudly, while
  tests for downstream-only finance scripts remain with their downstream
  owner. The final browser rerun, mandatory real-operator cells and human gate
  remain blocked work rather than being hidden as skips or retries.
- A second read found no newer parallel-agent artifact. Its coordinator state
  is complete but its task cards are stale, so only independently reproduced
  findings and the current repository ledger are used as release truth.
- A third live check again found no newer Claude transcript, workflow result or
  repository write. A fresh adversarial review instead reopened the release
  machinery itself: project-level Playwright config leaked downstream tests,
  minimal hand-authored JSON could fabricate E5, dirty receipts did not bind
  bytes, and stale snapshots/reports could be recarimbados as current.
- A fourth process/filesystem check found the Claude worker and preview still
  alive but sleeping. No project artifact changed; the only recent local
  session write was runtime plugin inventory metadata, not analysis. The
  canonical plan therefore records another verified no-delta and does not use
  process liveness as evidence of completed parallel work.
- A fifth live check at 16:40 BRT found no Claude project-store write in the
  preceding 30 minutes. The same long-sleeping worker and public/private Vite
  previews were still alive. A 16:41 refresh touched only the small local
  plugin-inventory manifest whose listed plugin record still dated from
  2026-07-09; it added no project analysis. No new plan, code edit, verifier
  output or evidence manifest existed to merge, so the already adjudicated
  Claude set remains the complete parallel input for this round.
- A sixth live check at 17:51 BRT extended the negative-delta window to 90
  minutes: no Claude project-store or repository artifact changed, while the
  worker remained alive but sleeping. The only fresh local-session file was the
  runtime plugin inventory, whose listed plugin record still dated from
  2026-07-09. It is not project analysis, so there is still no second plan,
  code patch, verifier result or visual manifest to merge.
- `wiki_release_receipt.v1` is now explicitly closure-only. It binds staged,
  unstaged, untracked and clean-submodule state; requires raw gate evidence and
  allowlisted command IDs; uses one-read/no-follow evidence hashing and atomic
  readback; distinguishes public-safe from private-internal output; and always
  blocks local E5 until an external signed CI/reviewer authority exists.
- The canonical plan now records these reproductions as RT-57 through RT-67.
  None is hidden behind the historical v8 release note or a coordinator label.
- Exact release cells are now a receipt invariant: gate files and
  `project::spec::title` cells must equal the versioned Playwright matrix, and
  the normalized receipt records their count and digest. A nondeterministic
  public-scan false positive discovered during the full slice is tracked as
  RT-78: opaque cryptographic digests are excluded from prose PII matching,
  while the same Luhn-valid digits remain blocked in human-controlled IDs.
- Independent follow-up review then reopened two apparently green slices.
  Browser-evidence helper arguments also exposed an in-repo tracked-file
  deletion path (RT-71). Demo read-only tests had missed a Genesis guide intercept, a live-to-demo
  POST race and a real-snapshot GET in the background (RT-68 through RT-70).
  Atomic snapshot tests had missed active-prune deletion, lease symlink escape,
  unowned revision removal, wrong-hash reuse and false post-commit failure
  semantics (RT-72 through RT-77). These findings remain blockers until their
  minimized repros turn green; earlier focused pass counts do not override them.
- The corrected demo slice now completes Genesis 0 through 8 by touch and
  keyboard, keeps every mutation surface inert, aborts live reads when crossing
  into demo and rejects any `/api/**` request. Its focused ledger is 411/411
  Vitest tests, 4/4 no-retry browser cells, a 3/3 keyboard repeat and an exact
  unchanged release collection of 66 public plus 2 downstream cells. This is a
  closure candidate only; the independent adversarial rereview and full public
  browser matrix still govern acceptance.
- That independent rereview then reopened RT-69: the mutation POST was blocked,
  but a delayed runtime-config lookup could still start the operator health GET
  after the browser URL had already crossed into demo. The accepted contract is
  zero new operator GET/OPTIONS/POST after that boundary; the earlier 4/4 and
  411/411 results are retained as historical controls, not closure proof.
- The same rereview added RT-79 and RT-80. At 390x844 the stage-2 Create
  surface avoids the guide but compresses its template overview into an
  unreadably narrow column and gives the disabled CTA insufficient visual
  distinction. The full Genesis keyboard helper also focuses targets directly;
  it proves Enter activation, not native Tab order or focus visibility. Both
  need dedicated responsive and accessibility evidence.
- RT-81 keeps platform evidence honest: the flat Windows branch has a local
  monkeypatched control, while current CI is Ubuntu-only. A real
  `windows-latest` flat-build/path-safety job remains required; live revision
  publication stays explicitly Darwin/Linux-only.
- A new `snapshot-flat-windows` workflow candidate now runs four narrow
  flat-build/path-safety controls on `windows-latest`; its YAML and the same four
  tests are green locally. RT-81 closes only after the real Windows runner is
  green on the reviewed commit.
- The independent RT-08 rereview confirmed the original prune/lease/hash/server
  and post-commit repros green, then opened RT-82 through RT-84. Strict revision
  validation still missed symlink/extra-file inventory and manifest-repo versus
  owner identity, the durability claim
  exceeded the fsync trace for rename/exchange source directories, and
  activation cleanup could remove its marker before a failed `rmdir`, leaving
  an unreconcilable empty orphan. These remain blockers despite the preceding
  119-test green slice.
- A final RT-08 pathname-race review kept 15 focused controls green but opened
  RT-87 through RT-90 with four minimized reproductions: an external file could
  appear after activation validation and be clobbered by `os.replace`; a prune
  victim could be replaced after leased validation and the replacement deleted
  by pathname; a cleanup receipt minted before rename could authenticate a
  pre-existing empty collision for later deletion; and the one-second health
  cache could false-green same-size corruption when mtime was restored because
  ctime was absent. These are release blockers until the no-clobber/CAS,
  quarantine/revalidation, rename-before-receipt and ctime controls pass.
- Post-fix hooks reopened RT-88/89 one layer deeper. Swapping the random prune
  quarantine inside `shutil.rmtree` still deleted the replacement, and swapping
  cleanup after receipt fsync let an external empty inode inherit the
  name-bound receipt. Closure now requires descriptor-relative deletion and a
  cleanup receipt bound to dev/inode/type, not another pathname recheck.
- Independent rereview of the receipt handoff then opened RT-91 and RT-92.
  Python accepted a private-adoption preflight whose consumer/snapshot source
  SHAs differed from the gate subject after all repository-authored hashes were
  refreshed, and the required visual manifest could point to a nonexistent
  image because only its metadata strings were validated. Private consumer
  identity must be cross-bound in Python, and every referenced visual must be
  safely opened and hash/size/signature checked before closure can pass.
- The same rereview opened RT-93: changing only an existing action's `page_id`
  produced no transition diagnostic because history bound lifecycle/support but
  not identity. Receipt v1 now needs immutable existing action IDs and
  page-ID-bound transition entries before the action gate is complete.
- The receipt rereview then opened RT-94 and RT-95. Python accepted a fabricated
  one-public/one-downstream-cell matrix from a derived path instead of binding
  the tracked 68+2 contract, and coherent `99.99.99` runtime-version claims
  passed because file hashes were checked but runtime/browser identity was not.
  The canonical matrix must be an exact tracked dependency, and executable
  runtime/browser versions must be cross-checked or remain release blockers.
- RT-96 records the same provenance review's stale-run replay: a coherent gate
  and terminal dated in 2000 still validated inside a receipt created in 2026.
  Release closure now needs bounded run duration and an internal
  terminal-finish-to-receipt window without making historical receipts expire
  against the current wall clock.
- RT-97 through RT-99 extend that rereview: public raw/support/terminal evidence
  was secret-scanned but not PII-scanned; a five-field invented snapshot
  manifest passed without binding a bundle; and local release Playwright could
  reuse a stale server on port 4173 after building the current subject. Public
  evidence scanning must be scope-aware, the open snapshot artifact kind must
  be removed or fully closed, and release runs must own their server/port.
- RT-100 applies the same no-clobber rule to release evidence itself: Node and
  Python still mutated by pathname after a precheck. Unique run artifacts and
  receipts must be immutable create-once outputs; an occupied or raced path
  blocks without unlinking, truncating or replacing external bytes.
- RT-101 was discovered by the final public snapshot gate: the graph compiler
  had flattened all frontmatter links and mislabeled reciprocal
  `related_pages` as `source_ref`, inventing three provenance cycles in real
  methodology/perception pages. Relation compilation now preserves field
  semantics so only authored `source_refs` carry source provenance, while
  reciprocal related-page navigation stays legal without weakening the
  no-cycle source gate.
- RT-102 was exposed only by the first complete 68-cell hardened wrapper:
  three nested contexts and a snapshot intercept still hard-coded port 4173,
  contradicting the new unique-port server contract. They now inherit the
  actual Playwright project/request origin; five affected cells pass on a
  dedicated non-default port.
- RT-103 records a second evidence-ownership conflict: ad-hoc Playwright cleared
  the parent `test-results` directory and deleted earlier immutable
  `release-runs`. Disposable local artifacts now live in a disjoint child, and
  the Node gate proves that child cannot contain the release root.
- RT-104 separates concerns in the browser matrix. The local-only/zero-write
  Genesis proof no longer duplicates a direct keyboard-like journey that
  failed once under the full GPU sequence; native Tab/Enter remains mandatory
  in dedicated Chromium/WebKit cells, while the zero-write cell uses a
  deterministic pointer path. The isolated control passed 10/10 before this
  separation and the focused post-fix set is green without retries.
- The next complete public wrapper then passed all 68 canonical cells in 4.7
  minutes on first attempt, with zero skip and zero retry across Chromium
  performance/desktop, WebKit keyboard/mobile, forced fallback and Firefox.
  This is current-worktree E2 evidence only: the dirty subject still cannot
  mint E5, and the private 2-cell adoption matrix plus human review remain
  independent gates.
- Primary-source visual precedents are governed by the new
  [visual inspiration register](../../docs/references/visual-inspiration/index.md),
  with explicit borrow/reject, license and evidence status rather than an
  untracked mood board.

## [2026-07-10] System | Canonical action-state authoring

- The public [action template](../../docs/references/templates/wiki/action.md)
  now authors the same `action_state`, next-step, ownership, due/blocker and
  receipt fields consumed by the v8 work model.
- Human `status` wording remains readable during migration, while runtime state
  is restricted to `open`, `in_progress`, `blocked`, `waiting_human`, `done`
  or `cancelled`. Recurrence remains cadence metadata rather than a false work
  state.

## [2026-07-10] System | Collection-owned subworld contract

- [People registry](../people/index.md) now declares a typed `person`
  collection while remaining intentionally empty in the public kit; this makes
  the privacy-safe empty state explicit and lets downstream private members
  populate the subworld without changing their canonical `moc_parent`.
- Collection membership is separate from hierarchy, compiles to the typed
  `collection_member` relation and activates linked block scope only when a
  collection is declared. Legacy ontology indexes without a collection keep
  their descendant behavior.

## [2026-07-09] System | v8 downstream upgrade commands documented

- The [command reference](wiki/command-reference.md) now documents the three
  read-only v8 downstream tools: consumer inventory validation, preflight and
  deterministic migration-report compilation.
- Their public package, allowlist/blocklist, redaction boundary and per-repo
  rollback are documented in the
  [v8 downstream upgrade runbook](../../docs/references/guides/wiki-viva-v8-downstream-upgrade.md).
- This log entry records documentation/tooling only; it does not claim that the
  blocked release candidate has a final public SHA or that any private consumer
  has been migrated.

## [2026-07-07] System | Quadrant terminology clarified

- Public quadrant labels now use the stronger operational vocabulary approved
  for the open-source kit: Q1 `Identity & intent`, Q2 `Outputs & evidence`, Q3
  `Culture & relations` and Q4 `Systems & governance`.
- Internal facet IDs remain stable (`intencao`, `pratica`, `relacoes`,
  `sistemas`) so existing frontmatter and projection data do not require a data
  migration.
- [Wiki Viva v6.9.2](../../docs/references/releases/wiki-viva-v6.9.2.md)
  versions this as a terminology/documentation patch before downstream private
  migration.

## [2026-07-07] System | Quadrant classification contract tightened

- `q0_core` is now treated as the active root/center only, not as a bucket for
  structural pages that lacked classification.
- The cockpit now uses canonical Wilber/AQAL quadrant placement visually:
  Q1 upper-left, Q2 upper-right, Q3 lower-left and Q4 lower-right. The quadrant
  compass and in-scene quadrant pills clear the reader selection before flying
  the camera to the chosen region.
- Sources, source catalogs, source registries, logs, ingestion events and
  dashboards are classified as Q2 when they are observable evidence/traces of
  the wiki's work.
- Operational rules, context hubs, input channels, source configs, processes,
  gates and governance surfaces are classified as Q4 because they coordinate the
  system.
- The genesis tutorial now includes the real source/evidence and quadrant-flight
  flow, and the open-source docs cite the Integral/AQAL sources behind the
  methodology.
- [Wiki Viva v6.9.1](../../docs/references/releases/wiki-viva-v6.9.1.md)
  versions the open-source correction before any private downstream migration:
  scene/minimap quadrant order, quadrant camera flight and a richer recursive
  company-root demo around Clearpath Labs.
- The quadrant projection compiler now honors explicit `quadrant:` frontmatter
  before falling back to `home_quadrant` and page-type defaults, so canonical
  perspective pages such as Q2 artifacts/evidence, Q3 roles/relationships and
  Q4 systems/processes no longer collapse to the generic `perspective` default.

## [2026-07-06] System | Modular template blocks (v2) + demo generator

- New CLI [wiki_build_demo.py](../../scripts/wiki_build_demo.py) documented in the
  [command reference](wiki/command-reference.md): builds the reproducible cockpit
  demo (a fixture-wiki under the demo-wiki fixtures directory) with the SAME
  `build_snapshot` any wiki uses — replacing the hand-curated sample JSON. It
  exercises the v2 block contract: quadrants with sub-lens interiors, the
  relations module, tools, combined lenses on the root.
- The templates registry gains schema `wiki_templates.v2` (a `blocks:` section
  and per-type `blocks`/`identity`/`subpages`/`can_anchor_blocks`), resolved by
  [wiki_core/template_blocks.py](../../wiki_core/template_blocks.py) into two new
  snapshot payloads (`blocks.json`, `block_stacks.json`). New page types
  `template_block`, `skill`, `tool`. Block validation runs WARN-first in
  [wiki_audit.py](../../scripts/wiki_audit.py). No canonical memory content
  changed by this entry beyond this log and the command reference.

## [2026-07-03] System | Assisted source/template migration CLI documented

- New CLI [wiki_migrate_templates.py](../../scripts/wiki_migrate_templates.py)
  documented in the [command reference](wiki/command-reference.md): deterministic,
  additive-only, dry-run-first migration that brings legacy `source`/
  `source_config` pages up to the platform/locator/owner + `sync` + recipe
  contract, and reports pages missing pinned template fields. It never invents
  data — unknown values become `TODO` placeholders for the PR reviewer.
- New [template-authoring guide](../../docs/references/guides/template-authoring.md)
  ("how to create a custom type in YAML") documents the fixed primitive
  vocabulary, the `facets:` block for the Focus view, and the source recipe.

## [2026-07-01] System | Cockpit core routes have DOM visual smoke coverage

- The React cockpit test suite now renders `/ops`, `/review`, `/sources`,
  `/health` and `/pages/:id` under a DOM test environment with the Three.js
  scene mocked as a textual fallback.
- This gives the route layout and 2D evidence surfaces regression coverage
  before adding heavier screenshot-based visual tests.
- `SystemScene` itself now falls back to a 2D branch/node freshness panel when
  WebGL is unavailable or reduced-motion is requested.

## [2026-07-01] System | Web snapshot carries downstream context metadata

- The web snapshot manifest now includes `default_context` and `karma_enabled`
  alongside `memory_root`, letting the cockpit avoid hardcoded `system` fallback
  for localized downstream repos.
- Snapshot tests now include a dense synthetic `memorias/` fixture with context
  `financeiro` and karma disabled, proving the public kit behavior without
  private downstream data.

## [2026-07-01] System | Web cockpit runtime config supports deploy adapters

- The web cockpit now reads `wiki-cockpit.config.json` at runtime, separating
  `api_base`, `snapshot_base`, `repo_label` and `mode` from the compiled React
  bundle.
- [web-cockpit-deployment.md](../../docs/references/guides/web-cockpit-deployment.md)
  documents Vercel as static/read-only and GCP Cloud Run as a future controlled
  operator adapter that must still write through proposal branches and PRs.

## [2026-07-01] System | Source inbox gains ingestion wizard pipeline

- The `/sources` cockpit view now builds a local ingestion plan after source
  triage, showing the ordered pipeline from source pre-scan to proposal preview,
  ingest dry-run, LLM request handoff and PR gate.
- The operator API gained `/api/ingestion/plan` and `/api/ingestion/run`, both
  backed by the existing deterministic CLIs rather than a parallel ingestion
  path.
- Write steps remain dry-run by default and are constrained by proposal-branch
  conditions, preserving the GitHub PR human gate.

## [2026-07-01] System | Local cockpit operates proposal Git and source triage

- The localhost operator API now separates fixed allowlisted actions from
  proposal Git workflows: `/api/git/workflow` supports proposal branch creation,
  proposal switching, staging known changed paths, committing, publishing and
  opening draft PRs with dry-run as the UI default.
- The cockpit gained a `/sources` view backed by `/api/sources/triage`; it
  previews deterministic source manifests, `wiki.targets.yaml` targets and
  detector findings before any ingestion persistence.
- [threejs-operational-dashboard-plan-2026-07-01.md](../../docs/references/proposals/threejs-operational-dashboard-plan-2026-07-01.md)
  now records this local-first implementation boundary and keeps Vercel/GCP as
  later deployment adapters rather than prerequisites.

## [2026-07-01] System | Local web cockpit command surface documented

- [command-reference.md](wiki/command-reference.md) now documents the local web
  cockpit CLIs: [wiki_web_snapshot.py](../../scripts/wiki_web_snapshot.py)
  generates the static/local JSON read model, and
  [wiki_web_server.py](../../scripts/wiki_web_server.py) serves the
  localhost-only operator API with allowlisted actions.
- The command lifecycle now includes optional
  [wiki_web_snapshot.py](../../scripts/wiki_web_snapshot.py) output before PR
  validation, keeping the web interface tied to deterministic Markdown/Git
  state instead of a separate database.

## [2026-06-26] System | AQAL quadrant contract exposed for external consumers

- [quadrants.py](../../wiki_core/quadrants.py) centralizes the canonical
  Wilber/AQAL mapping: Q1/I interior individual, Q2/It exterior individual,
  Q3/We interior collective and Q4/Its exterior collective.
- [wiki_quadrant_contract.py](../../scripts/wiki_quadrant_contract.py) prints
  the same contract as JSON or Markdown so external applications do not infer
  semantics from diagrams, templates or historical proposal wording.
- [input_stage.py](../../wiki_core/input_stage.py) now reuses that contract, so
  generated input-stage catalogs and external integration output share the same
  source of truth.
- [command-reference.md](wiki/command-reference.md) documents the new CLI, and
  [test_aqal_quadrants.py](../../tests/test_aqal_quadrants.py) verifies both
  the Python contract and CLI output.

## [2026-06-26] System | Operational pass filters insight claim noise

- [operational_pass.py](../../wiki_core/operational_pass.py) now treats claim
  status `insight` and accepted-insight aliases as consolidated, non-actionable
  claim states.
- Body status parsing now accepts `Status:` in addition to `State:` and
  `Estado:`, matching claim pages that keep epistemic status in prose instead
  of frontmatter.
- This prevents process insights that mention risk from appearing as operational
  problems after they have already been accepted.
- Factual/confirmed claims still surface when they explicitly preserve an open
  qualifier such as open risk, open gap, `risco aberto` or `lacuna que segue
  aberta`, or when `risk of`/`risco de` appears as an explicit bullet item.
- [test_operational_pass.py](../../tests/test_operational_pass.py) and the
  [v6.8.8 release note](../../docs/references/releases/wiki-viva-v6.8.8.md)
  document the expected behavior.

## [2026-06-26] System | AQAL stakeholder perspective boundary hardened

- The AQAL check still confirms the canonical mapping: Q1/I interior
  individual, Q2/It exterior individual, Q3/We interior collective and Q4/Its
  exterior collective.
- [stakeholder.md](perspectives/stakeholder.md) and the
  [perspective registry](perspectives/index.md) now state that topical
  stakeholder extraction is cross-quadrant and is not the Q3 AQAL contract.
- [aqal-quadrant-alignment-2026-06-25.md](../../docs/references/reports/aqal-quadrant-alignment-2026-06-25.md)
  records the downstream compatibility rule, and
  [test_aqal_quadrants.py](../../tests/test_aqal_quadrants.py) prevents the
  stakeholder perspective from being treated as "Q3 = people/roles".

## [2026-06-26] System | Input stage ready queue excludes configured-only sources

- [input_stage.py](../../wiki_core/input_stage.py) now keeps `configured`
  sources in the full catalog without listing them as actionable `ready_inputs`.
- Source states `staged`, `ready_for_ingest` and `blocked` are preserved in the
  input-stage status mapper instead of collapsing to `configured`.
- [wiki_input_stage.py](../../scripts/wiki_input_stage.py) `--ready` now prints
  only `staged` or `ready_for_ingest` rows; docs were updated in
  [command-reference.md](wiki/command-reference.md),
  [ingestion-flow.md](wiki/ingestion-flow.md) and the
  [default process guide](../../docs/references/guides/default-open-source-process.md).
- [test_input_stage.py](../../tests/test_input_stage.py) and the
  [v6.8.7 release note](../../docs/references/releases/wiki-viva-v6.8.7.md)
  document the expected behavior.

## [2026-06-26] System | Daily cockpit filters closed owner actions

- [wiki_operation_compile.py](../../scripts/wiki_operation_compile.py) now
  excludes explicitly closed or resolved action pages from the generated owner
  actions table.
- The pending queue remains a deterministic list of recorded action ids; only
  the cockpit's active owner-action table drops completed historical rows such
  as `concluida_em_YYYY-MM-DD` or `resolved_at_YYYY-MM-DD`.
- [test_operation_compile.py](../../tests/test_operation_compile.py) and the
  [v6.8.6 release note](../../docs/references/releases/wiki-viva-v6.8.6.md)
  document the expected behavior.

## [2026-06-26] System | Operational pass primary actions balance contexts

- [operational_pass.py](../../wiki_core/operational_pass.py) now selects the
  short `Primary actions` block with a context-balanced round-robin after
  building the existing pending/attention candidate list.
- The full action table and action eligibility rules are unchanged; only the
  daily short-memory excerpt is balanced before truncation.
- [test_operational_pass.py](../../tests/test_operational_pass.py) and the
  [v6.8.5 release note](../../docs/references/releases/wiki-viva-v6.8.5.md)
  document the expected behavior.

## [2026-06-26] System | Operational pass short memory balances contexts

- [operational_pass.py](../../wiki_core/operational_pass.py) now selects the
  short `Review now` block with a context-balanced round-robin, so one noisy
  context cannot hide other active review signals.
- The full [operational-pass.md](operational-pass.md) attention table still
  keeps every problem and uncertainty; only the top short-memory excerpt is
  balanced for daily entry.
- [test_operational_pass.py](../../tests/test_operational_pass.py) and the
  [v6.8.4 release note](../../docs/references/releases/wiki-viva-v6.8.4.md)
  document the expected behavior.

## [2026-06-26] System | Operational pass filters factual claim noise

- [operational_pass.py](../../wiki_core/operational_pass.py) now treats explicit
  factual/closed claim statuses as consolidated evidence, not as operational
  attention items caused by historical words like "pending", "risk" or
  "unknown" in titles or body text.
- Statusless or open claims still surface when their content contains attention
  markers, preserving the previous behavior for real uncertainty.
- [test_operational_pass.py](../../tests/test_operational_pass.py) and the
  [v6.8.3 release note](../../docs/references/releases/wiki-viva-v6.8.3.md)
  document the regression and expected behavior.

## [2026-06-26] System | Versioned cockpit stops storing stale Git provenance

- [wiki_operation_compile.py](../../scripts/wiki_operation_compile.py) no longer
  writes `generated_from_commit` or `generated_from_branch` to the generated
  [operations.md](../operations.md) cockpit.
- The cockpit now tells agents to verify live Git state with
  `git status --short --branch` and the PR before acting, because branch/commit
  snapshots become stale after merge and are not canonical memory.
- [daily operation](wiki/daily-operation.md),
  [gates and audit](wiki/gates-and-audit.md), the
  [command reference](wiki/command-reference.md) and the
  [v6.8.2 release note](../../docs/references/releases/wiki-viva-v6.8.2.md)
  document the new contract.

## [2026-06-26] System | AQAL default prompt fallback hardened

- [wiki_core/config.py](../../wiki_core/config.py) now defaults
  `context_deep_read` to `v3`, matching [wiki.config.yaml](../../wiki.config.yaml)
  and the canonical root-holon AQAL contract.
- [pipeline.py](../../wiki_core/ingest/pipeline.py),
  [quality.py](../../wiki_core/quality.py) and
  [wiki_llm_context_pass.py](../../scripts/wiki_llm_context_pass.py) no longer
  fall back to the historical `v1` prompt when `prompt_versions` is absent.
- The [AQAL quadrant alignment check](../../docs/references/reports/aqal-quadrant-alignment-2026-06-25.md)
  and [v6.8.1 release note](../../docs/references/releases/wiki-viva-v6.8.1.md)
  record that the kit's public contract is `I/It/We/Its` with Q2/Q3/Q4 boundary
  rules, not entity buckets such as "Q3 = people" or "Q2 = files".

## [2026-06-26] System | Perspective declarations audited beyond source configs

- [wiki_audit.py](../../scripts/wiki_audit.py) now validates declared
  perspectives in `root_entity.perspective_bundle`, root entity frontmatter,
  input channels and source configs, instead of checking only source configs.
- [test_wiki_audit.py](../../tests/test_wiki_audit.py) covers missing
  perspective ids across all four declaration surfaces, so a root-level or
  channel-level typo cannot silently reach the input stage or delegated LLM
  package.
- [operations.md](../operations.md) and
  [operational-pass.md](operational-pass.md) were recompiled for the current
  branch/date.

## [2026-06-26] System | Proposal branch state as historical provenance

- [wiki_operation_compile.py](../../scripts/wiki_operation_compile.py) now
  renders the `wiki/*` branch state as historical compile-time provenance, not
  as an active instruction to open or check a PR after the page has already been
  merged.
- [operations.md](../operations.md) was recompiled with the safer wording, and
  [test_operation_compile.py](../../tests/test_operation_compile.py) blocks the
  old active-instruction wording from returning.

## [2026-06-25] System | AQAL quadrant boundary alignment

- [wiki_core/input_stage.py](../../wiki_core/input_stage.py) now clarifies the
  canonical Wilber/AQAL quadrant semantics around the root holon: Q1 is lived or
  declared interior stance, Q2 is observable output/evidence, Q3 is shared
  meaning and roles-as-lived, and Q4 is systems/processes/governance.
- [input-stage.md](input-stage.md), the root entity template, the kit root page,
  the perspective pages and the default process guide were updated so external
  apps cannot reduce Q3 to a roster or Q2 to any document/repository.
- [context_deep_read.v3.md](../../wiki_core/llm/prompts/context_deep_read.v3.md),
  [perspectives/index.md](perspectives/index.md) and the
  [AQAL quadrant alignment check](../../docs/references/reports/aqal-quadrant-alignment-2026-06-25.md)
  now explicitly reject lossy external mappings such as "Q3 = any people/roles
  list" or "Q2 = any file/repository"; delegated reads must classify the fact
  in relation to the root holon and keep administered structures in Q4 unless
  shared meaning or roles-as-lived are present.
- Historical proposal and input-channel labels were also tightened so external
  apps cannot cite the kit as teaching "Q3 = people/roles" out of context.

## [2026-06-25] System | Compile-time branch state label

- [wiki_operation_compile.py](../../scripts/wiki_operation_compile.py) now labels
  the branch hint as compile-time state, so a cockpit page merged from a
  proposal branch does not pretend to know the reader's current local branch.
- [operations.md](../operations.md) was recompiled with the explicit
  compile-time wording.

## [2026-06-25] System | Dynamic operation branch state

- [wiki_operation_compile.py](../../scripts/wiki_operation_compile.py) now renders
  the cockpit state hint from the current branch: approved `main`, proposal
  `wiki/*` branch or a generic branch-policy warning.
- [operations.md](../operations.md) was recompiled so the generated cockpit no
  longer claims every state is an open PR by default.

## [2026-06-25] System | Generated dashboards declare MOC parent

- [wiki_operation_compile.py](../../scripts/wiki_operation_compile.py) now emits
  `moc_parent` pointing to [memories/index.md](../index.md) for the generated daily cockpit
  [operations.md](../operations.md).
- [operational_pass.py](../../wiki_core/operational_pass.py) now emits the same
  root MOC parent for [operational-pass.md](operational-pass.md), keeping the
  generated transversal dashboards attached to the top navigation map.

## [2026-06-25] System | Machine-readable quadrant contract

- [wiki_input_stage.py](../../scripts/wiki_input_stage.py) now emits canonical
  Wilber/AQAL `quadrant_semantics` and a Q2/Q4 boundary rule in
  [input-stage.md](input-stage.md), separate from the routing-only
  `quadrant_map`.
- The delegated LLM context request now carries the same quadrant semantics, so
  external consumers no longer need to infer whether Q2 means
  exterior-individual artifacts or Q4 means exterior-collective systems.

## [2026-06-25] System | Integral quadrant semantics

- The root entity template, kit dogfood root page, perspective pages and LLM
  deep-read prompt now state the Wilber/AQAL quadrant mapping explicitly:
  Q1/I interior individual, Q2/It exterior individual, Q3/We interior
  collective and Q4/Its exterior collective.
- The kit now records the Q2/Q4 boundary directly: owned artifacts, direct
  outputs and evidence are Q2; coordination platforms, channels, workflows,
  process infrastructure and governance systems are Q4.

## [2026-06-25] System | v6.8 root entity and input stage

- Runtime anchor bumped to `wiki_core.__version__ = "6.8.0"` and release notes
  were added in
  [wiki-viva-v6.8.md](../../docs/references/releases/wiki-viva-v6.8.md).
- [wiki.config.yaml](../../wiki.config.yaml) now declares a `root_entity`, and
  [wiki_input_stage.py](../../scripts/wiki_input_stage.py) compiles
  [input-stage.md](input-stage.md) from the root entity, input channels, source
  pages and source configs.
- [wiki_core/input_stage.py](../../wiki_core/input_stage.py),
  [context_pass.py](../../wiki_core/llm/context_pass.py),
  [pipeline.py](../../wiki_core/ingest/pipeline.py) and
  [consolidate.py](../../wiki_core/consolidate.py) now carry inherited
  perspectives, input-channel metadata and target pages through the source
  ingestion flow.
- The open-source kit dogfoods the model through
  [wiki-viva-kit.md](wiki-viva-kit.md),
  [methodology-reference.md](input-channels/methodology-reference.md) and
  [wiki-methodology-maintenance.md](processes/wiki-methodology-maintenance.md).

## [2026-06-16] System | v6.7 hierarchy quality gate and skills

- Runtime anchor bumped to `wiki_core.__version__ = "6.7.0"` and release notes
  were added in
  [wiki-viva-v6.7.md](../../docs/references/releases/wiki-viva-v6.7.md).
- [quality.py](../../wiki_core/quality.py) and
  [wiki_quality_report.py](../../scripts/wiki_quality_report.py) now expose
  `relation_pages_without_parent`; the kit config sets
  `audit.quality_max_relation_pages_without_parent: 0`.
- [wiki.page-types.yaml](../../wiki.page-types.yaml), typed templates such as
  [action.md](../../docs/references/templates/wiki/action.md) and portable
  skills in [.skills/README.md](../../.skills/README.md) now route relation
  pages through `moc_parent` and preserve hub-first consolidation.

## [2026-06-16] System | Short-term memory in the operational pass

- [operational_pass.py](../../wiki_core/operational_pass.py) now renders a
  compact "Short-term memory" section at the top of
  [operational-pass.md](operational-pass.md), listing review items, primary
  actions, pending decisions and latest updates before the full diagnostic
  tables.
- [operational-pass.md](operational-pass.md) now uses `stale_after_days: 1`, so
  the resumption state is treated as daily memory instead of long-lived
  reference.
- The structural rationale is recorded in
  [hierarchical-navigation-and-short-term-memory-2026-06-16.md](../../docs/references/proposals/hierarchical-navigation-and-short-term-memory-2026-06-16.md):
  context hubs carry the main synthesis, while relation pages remain
  supporting evidence and generated indexes.

## [2026-06-16] System | Public-boundary privacy examples

- [privacy.md](wiki/privacy.md) now describes CPF/CNPJ detector coverage without
  synthetic numeric examples, so public-export audit does not flag the
  documentation itself as PII.

## [2026-06-15] System | OKF v0.1 interoperability

- Added deterministic Open Knowledge Format interop in
  [okf.py](../../wiki_core/okf.py), plus export/check/import-preview/visualize
  CLIs:
  [wiki_okf_export.py](../../scripts/wiki_okf_export.py),
  [wiki_okf_check.py](../../scripts/wiki_okf_check.py),
  [wiki_okf_import.py](../../scripts/wiki_okf_import.py) and
  [wiki_okf_visualize.py](../../scripts/wiki_okf_visualize.py).
- The OKF adapter preserves the richer Wiki Viva contract instead of replacing
  it: `page_type`, `page_id`, context, tags, privacy and source metadata remain
  as extension fields; reserved source indexes/logs are exported as
  `_wiki_viva_reserved/` concepts while generated OKF indexes satisfy v0.1.
- Runtime anchor bumped to `wiki_core.__version__ = "6.6.0"` and release notes
  were added in [wiki-viva-v6.6.md](../../docs/references/releases/wiki-viva-v6.6.md).

## [2026-06-12] System | Operational pass for sources, actions and contexts

- Added deterministic core [operational_pass.py](../../wiki_core/operational_pass.py)
  and CLI [wiki_operational_pass.py](../../scripts/wiki_operational_pass.py) to
  compile canonical sources, actions, claims, decisions, context hubs and
  pending-action queues into [operational-pass.md](operational-pass.md).
- The new pass turns source-state review into a first-class consolidation step
  before PRs: each context gets source freshness, action pressure,
  problems/uncertainties and top next steps.
- CI now checks the operational-pass page alongside the cockpit, source
  registry, quality report, audit and consolidation gates.
- Runtime anchor bumped to `wiki_core.__version__ = "6.3.1"` and the command
  reference, daily-operation page, release notes and operation compiler skill
  document the new step.

## [2026-06-12] System | Generated dashboards keep entities linked

- [wiki_operation_compile.py](../../scripts/wiki_operation_compile.py) now links
  the decision title directly in the decisions table, avoiding generated rows
  that name a decision as plain text while linking only the page id.
- [operational_pass.py](../../wiki_core/operational_pass.py) now emits
  structured attention reasons from page status instead of copying arbitrary
  body lines into the generated dashboard. This prevents generated pages from
  reintroducing unlinked known-entity mentions from source text or headings.

## [2026-06-12] System | Cockpit parses inline action-state detail

- [wiki_operation_compile.py](../../scripts/wiki_operation_compile.py) now
  parses action state lines like `State: pending — detail` /
  `Estado: pendente — detalhe`, matching the operational-pass parser and
  preventing owner actions from falling back to "no state" when the page carries
  an inline explanation.
- [test_operation_compile.py](../../tests/test_operation_compile.py) covers the
  inline-detail case so generated operations dashboards keep action states
  consistent with typed action pages.

## [2026-06-12] System | Operational pass surfaces pending decisions

- [operational_pass.py](../../wiki_core/operational_pass.py) now emits a
  dedicated pending-decisions section and `pending_decisions` JSON payload,
  linking each decision to its status, update date and related action ids.
- [test_operational_pass.py](../../tests/test_operational_pass.py) covers the
  decision queue so human choices are part of the deterministic operational
  pass, not only the daily cockpit.

## [2026-06-12] System | Operational pass compiles consolidation outputs

- [operational_pass.py](../../wiki_core/operational_pass.py) now emits a
  consolidation-output matrix with action, problem, claim, decision, dense
  context and explicit non-ingestion counts per context.
- The pass also links pending decisions to the action pages they block, making
  owner choices visible before the agent starts editing target pages.
- Runtime anchor bumped to `wiki_core.__version__ = "6.3.2"` and
  [test_operational_pass.py](../../tests/test_operational_pass.py) covers the
  new matrix, JSON payload and decision/action blocker table.

## [2026-06-12] System | Cockpit keeps enriched pending queues compilable

- [wiki_operation_compile.py](../../scripts/wiki_operation_compile.py) now
  accepts operational detail after a pending action id and Markdown-linked queue
  rows when compiling the daily cockpit.
- This lets the queue page carry deadlines, blockers and context without making
  the cockpit silently omit actions from the generated pending-action list.
- Runtime anchor bumped to `wiki_core.__version__ = "6.3.3"` and
  [test_operation_compile.py](../../tests/test_operation_compile.py) covers the
  enriched queue-row formats.

## [2026-06-12] System | Operational pass closeout template

- Added
  [operational-pass-closeout.md](../../docs/references/templates/wiki/operational-pass-closeout.md)
  as the reusable report template for closing cross-context source/action
  consolidation rounds.
- [daily-operation.md](wiki/daily-operation.md) and
  [command-reference.md](wiki/command-reference.md) now document the boundary:
  the operational pass compiles source/action state, while the closeout proves
  requirements and keeps unopened live sources visible as actions, decisions or
  blocked-source rows.
- Runtime anchor bumped to `wiki_core.__version__ = "6.3.4"`; no runtime
  behavior changed beyond the version marker.

## [2026-06-12] System | Source configs feed deep-read perspectives

- [wiki_llm_context_pass.py](../../scripts/wiki_llm_context_pass.py) now applies
  `perspectives_required` and `perspectives_optional` from a repo-local source
  page's matching `source_config`, found through `config_ref` or shared
  `source_refs`.
- New helper [source_config.py](../../wiki_core/source_config.py) centralizes the
  lookup/merge behavior and [test_source_config.py](../../tests/test_source_config.py)
  covers explicit config refs and source-ref fallback.
- [ingestion-flow.md](wiki/ingestion-flow.md) and
  [command-reference.md](wiki/command-reference.md) document the automatic
  perspective application.

## [2026-06-12] System | Source configs validate perspective ids

- [wiki_audit.py](../../scripts/wiki_audit.py) now checks
  `perspectives_required` and `perspectives_optional` on `source_config` pages
  against existing `perspective` pages when perspective coverage is enabled.
- [source-config.md](../../docs/references/templates/wiki/source-config.md)
  documents the perspective fields, and [wiki.page-types.yaml](../../wiki.page-types.yaml)
  types them as lists.
- Changed ingestion event pages keep unlinked entity mentions as warnings, not
  errors, because generated events preserve extracted source text; canonical
  pages remain under the stricter changed-page rule.

## [2026-06-12] System | Durable events drop integration boilerplate

- [consolidate.py](../../wiki_core/consolidate.py) no longer emits the
  repeated integration instruction into generated event pages; the operational
  instruction remains in the integration packet where the agent actually uses
  it.
- [test_consolidate.py](../../tests/test_consolidate.py) now asserts generated
  events do not reintroduce the "cataloging is not ingesting" boilerplate.

## [2026-06-12] System | Canonical perspective set expands

- Added canonical perspective pages for stakeholders, finance, publication and
  operations under [perspectives](perspectives/index.md), complementing the
  existing technical and project lenses.
- The perspective registry now exposes six reusable lenses for deep-read
  extraction and integration: technical, project, stakeholder, financial,
  publication and operations.

## [2026-06-12] System | Ingestion closure report

- New deterministic module [closure.py](../../wiki_core/closure.py) and CLI
  [wiki_ingestion_closure_report.py](../../scripts/wiki_ingestion_closure_report.py)
  report whether normalized ingestion events have `consolidated_into`, how many
  candidate claims/decisions/actions they still carry, and which `ingested`
  source pages lack a matching closed event.
- New synthetic test [test_ingestion_closure_report.py](../../tests/test_ingestion_closure_report.py)
  covers closed events, open events, candidate counts and source gaps.
- [command-reference.md](wiki/command-reference.md) documents the report and its
  temporary source-gap budget for gradual adoption.

## [2026-06-12] System | Critical page types gain real shapes

- [wiki.page-types.yaml](../../wiki.page-types.yaml) now declares concrete
  shapes for critical content types: action, claim, context_note, decision,
  meeting, person, project, source and source_config.
- The source shape now requires typed provenance fields and evidence refs while
  keeping `source_refs` optional for root/source-of-record pages.
- [test_page_types.py](../../tests/test_page_types.py) asserts that the repo
  registry keeps these critical shapes instead of collapsing back to generic
  contracts.

## [2026-06-12] System | Quality ratchet includes low-density pages

- [wiki_quality_report.py](../../scripts/wiki_quality_report.py) now supports
  `--max-low-density` under `--check`, alongside `--max-bad-repetition`, and
  reads defaults from `audit.quality_max_*` when flags are omitted.
- The GitHub workflow runs `wiki_quality_report.py --check`; the open-source
  kit keeps the default zero low-density pages and zero bad repetition blocks.
- [command-reference.md](wiki/command-reference.md) documents both thresholds.

## [2026-06-12] System | Quality sees legacy events and checkout drift

- [quality.py](../../wiki_core/quality.py) now counts real ingestion events by
  the canonical events directory, including legacy pages that still carry a
  source/catalog page type but declare `event_id` or `source_id`.
- The synthetic example event
  [2026-06-09-example.md](ingestion/events/2026-06-09-example.md) now has
  `consolidated_into`, so the kit baseline no longer advertises an unclosed
  event.
- The historical toolkit-drift helper gained checkout comparison before that
  release machinery was retired; active ingestion-flow docs now reference
  `wiki_llm_context_pass.v3`.

## [2026-06-12] System | Impact ack audit works in PR CI

- [wiki_audit.py](../../scripts/wiki_audit.py) now recognizes impact-ack ledger
  lines added through `origin/main...HEAD`, in addition to `main...HEAD`.
- This keeps the `audit_impact` gate deterministic in GitHub Actions PR
  checkouts where a local `main` branch may not exist.

## [2026-06-12] System | Source refresh cadence and Obsidian directory-link warnings

- [wiki_source_registry.py](../../scripts/wiki_source_registry.py) now renders
  next suggested refresh, refresh status and policy for canonical source pages.
- Source and meeting templates document `refresh_policy`,
  `refresh_cadence_days`, optional `next_refresh_at` and `refresh_trigger`.
- New guide [source-refresh-cadence.md](../../docs/references/guides/source-refresh-cadence.md)
  defines cadence choices for recurring sources, event-driven sources,
  archival references and meetings.
- [wiki_audit.py](../../scripts/wiki_audit.py) now warns on Markdown links that
  point to local directories, because Obsidian may interpret them as note
  creation instead of folder navigation; link `README.md` or `index.md`
  instead.
- [wiki-viva skill](../../.skills/wiki-viva/SKILL.md) now tells agents to use
  source refresh metadata and concrete local index-file links.

## [2026-06-12] System | v6.3 quality and cost telemetry

- Runtime bumped to `wiki_core.__version__ = "6.3.0"` in
  [wiki_core](../../wiki_core/__init__.py).
- New deterministic quality module [quality.py](../../wiki_core/quality.py) and
  CLI [wiki_quality_report.py](../../scripts/wiki_quality_report.py) report
  information density, link density, same-context/same-type repetition,
  consolidation gaps, estimated context tokens and cache reuse.
- Cost is now visible as telemetry for control and comparison, but it is not a
  hard budget gate.
- Synthetic fixtures for the open-source pilot live in
  [v63-quality-cost](../../docs/references/fixtures/v63-quality-cost/multiperspective-source.md)
  and are linked from the v6.3 roadmap
  [wiki-viva-v6.3-quality-cost-control-2026-06-12.md](../../docs/references/proposals/wiki-viva-v6.3-quality-cost-control-2026-06-12.md).
- Command reference [command-reference.md](wiki/command-reference.md) now
  documents the quality report CLI.

## [2026-06-11] System | v6.2 page graph reachability baseline

- Root MOC [index.md](../index.md) now links the docs/memory boundary review
  [docs-review.md](docs-review.md), making the operational rule reachable from
  the graph root.
- Ingestion events catalog [README.md](ingestion/events/README.md) now links the
  synthetic normalized event [2026-06-09-example.md](ingestion/events/2026-06-09-example.md),
  so the v6.2 reachability gate has a connected baseline before new events land.
- Page type registry [wiki.page-types.yaml](../../wiki.page-types.yaml) added
  with shapes for the kit's current page types; [wiki_audit.py](../../scripts/wiki_audit.py)
  now validates declared types, minimal frontmatter, field types, directories,
  section contracts and template coverage. The example event gained a stable
  `page_id` to satisfy the new ingestion-event shape.
- Perspective-aware deep reads added: template
  [perspective.md](../../docs/references/templates/wiki/perspective.md), registry
  [perspectives/index.md](perspectives/index.md), baseline perspectives
  [technical.md](perspectives/technical.md) and [project.md](perspectives/project.md),
  prompt [context_deep_read.v3.md](../../wiki_core/llm/prompts/context_deep_read.v3.md)
  and cache/request validation for `perspectives_required`.
- Consolidation impact closure added: integration packets are now
  `wiki_integration_packet.v2` with `impact.must_update`/`impact.should_review`;
  generated events carry `affected_pages` and `impact_closure`; the auditor
  blocks `must_update` entries that are not closed as updated, no-change with
  reason or blocked with reason.
- Template overlays added: [templates.py](../../wiki_core/templates.py) resolves
  base template plus optional overlay, [wiki_new.py](../../scripts/wiki_new.py)
  instantiates typed pages with `template_id`/`template_version`/`template_ref`,
  and the kit ships generic overlay
  [perspective-example.md](../../docs/references/templates/overlays/perspective-example.md).
- Open-source v6.2 pilot metrics recorded in
  [wiki-viva-v6.2-pilot-metrics-2026-06-11.md](../../docs/references/reports/wiki-viva-v6.2-pilot-metrics-2026-06-11.md):
  synthetic source, 1 chunk, 2 required perspectives, 1 cache result, 0 pending
  calls and 0 perspective coverage errors.

## [2026-06-10] System | v6.1: real consolidation (ingestion that integrates knowledge)

- New [scripts/wiki_consolidate.py](../../scripts/wiki_consolidate.py): generates the normalized event from the llm cache (quadrants filled, `consolidated_into: []` to close) + the integration packet (related pages, overlapping claims, potential conflicts); `--check` in CI while there is a read source without integration.
- `audit_consolidation` gate in [scripts/wiki_audit.py](../../scripts/wiki_audit.py): a new event requires `consolidated_into`, the target's reverse reference to the source (`source_refs`) and claims linked or `sem_claim: <reason>` — not skippable.
- [scripts/wiki_build_index.py](../../scripts/wiki_build_index.py) `--rebuild` now also indexes the wiki's own pages (`page:<page_id>`): retrieval finds the existing knowledge before integrating the new.
- Skills (wiki-viva, llm-context-agent, ingestion-agent, router) and method pages ([ingestion process](ingestion-process.md), [ingestion flow](wiki/ingestion-flow.md), [gates and audit](wiki/gates-and-audit.md), [command reference](wiki/command-reference.md)) with the full "ingesting = integrating" checklist; the cockpit shows "Sources awaiting consolidation".

## [2026-06-10] System | v6 Phase 2: external-tool entities + per-source config

- External-tool entities (item 8): new page_types `meeting`, `external_card`, `calendar_event` in [scripts/wiki_audit.py](../../scripts/wiki_audit.py) (ONTOLOGY_DIRNAME_TYPES, en+pt superset: meetings/reunioes, cards/cartoes, calendar/calendario); templates [meeting.md](../../docs/references/templates/wiki/meeting.md), [external-card.md](../../docs/references/templates/wiki/external-card.md), [calendar-event.md](../../docs/references/templates/wiki/calendar-event.md). Live connectors (Jira/Calendar) stay with the agent/skill, not in the toolkit.
- Per-source config (item 9/6): page_type `source_config` in the sources group; template [source-config.md](../../docs/references/templates/wiki/source-config.md) (ingestion/search/business rules, read by the agent). The [source registry](source-registry.md) gained a Config column (reads `config_ref` from the source page; links only when the file exists).
- "Configure a source" process: new [reference/sources.md](../../.skills/wiki-viva/reference/sources.md) in the wiki-viva skill (create the source page + a config page + register it; model meeting/card/calendar as linked entities).

## [2026-06-10] Source registry + people ontology + enriched person/source templates

- Canonical source registry wired into the docs: root MOC [index.md](../index.md) now links [system/source-registry.md](source-registry.md) (ingestion state + last update, generated by [scripts/wiki_source_registry.py](../../scripts/wiki_source_registry.py)); command reference [command-reference.md](wiki/command-reference.md) registers the CLI (quick-map row + `--write`/`--check` subsection).
- New people ontology hub [people/index.md](../people/index.md) (`ontology_index`): the people registry — one page per person with contacts + a sourced perspective; mentions of a person link here.
- Person template enriched: `contacts:` frontmatter, a Contacts table, a Perspective section (sourced viewpoint over time, each position linking its claim/decision), the "mention becomes a link" rule, and the optional `config_ref:` for single-purpose pages.
- Source template enriched: `source_type`/`ingestion_state`/`last_ingested_at` frontmatter (fed to the registry) plus an Ingestion log table — the page is the hierarchical node holding that source's log, indexed by the registry.
- Obsidian conventions: "bring information WITH links" (named entity becomes a link; auditor warns on unlinked known-entity mentions; a person mention becomes a link) and a new *Single purpose and rules on a separate page* section (`config_ref:` for heavy rules; the source registry indexes sources with state + last update).

- Rich representation made method, not afterthought: new *Rich representation by default* guideline in [obsidian-conventions.md](../../docs/references/templates/wiki/obsidian-conventions.md) — pages SHOULD illustrate with Mermaid + tables, architecture/flow/relationship/process pages MUST carry a diagram, with a "which diagram for what" mapping (flowchart/stateDiagram/sequenceDiagram/er-classDiagram/mindmap/timeline) and diagram authoring rules. Referenced from the methodology source ([wiki-viva-methodology-v5.md](../sources/wiki-viva-methodology-v5.md)) and the [operational-wiki-contract.md](operational-wiki-contract.md).
- Methodology source page enriched: principles as a table, a Mermaid flowchart of ingestion-as-compilation, and a rich-representation section linking the convention.
- Meta-wiki integrated as a first-class context rather than a separate manual: [README.md](../../README.md) "Official documentation" reframed around dogfooding ("open the root map of content and you are already inside the living wiki"); root MOC [index.md](../index.md) gained a Mermaid mindmap of the wiki's own structure (contexts + method + meta-wiki), a dedicated meta-wiki section and a method/operation table; meta-wiki [index.md](wiki/index.md) gained a Mermaid map of its pages and a "where to start" table.

## [2026-06-10] Debts resolved | karma display i18n, gate hardening, index pruning, CLI robustness

- Badge names/criteria and journey levels now render in the configured language (BADGE_DISPLAY/LEVEL_DISPLAY pt+en); persisted ids untouched. Generator i18n leftovers closed; NEW tests/test_i18n_tables.py enforces pt/en key+placeholder parity across every string table.
- Gates hardened: orphan context-pass requests no longer jam the gate; prompt checksums pinned (wiki_core/llm/prompts/.checksums — editing a prompt without a conscious bump fails the audit); provenance check never silently disabled; cache_key validated (hex64); auditor faster.
- index_source prunes previous versions of a re-ingested source; 'blocked' is a legitimate gate state; tables/CSV keep their shape through chunking; CLI edge cases fixed (archive, gc, export, drive_links, publisher, drift).

## [2026-06-10] License | MIT + contributing guide

- [LICENSE](../../LICENSE): MIT — free for any use, modification and redistribution.
- [CONTRIBUTING.md](../../CONTRIBUTING.md): ground rules (English official, per-language output tables with key parity, determinism, gates green, no personal data, persisted identifiers frozen) and the wiki/<topic> PR workflow.
- README license section updated; runtime-path references in the command reference made audit-compliant.

## [2026-06-10] English as the official language | core + README + Drive rule

- Toolkit core fully in English (docstrings, comments, CLI/error messages, deep-read prompt — same v1, cache keys unaffected). Generated OUTPUT stays in the configured language; the insight proposal generator gained its per-language string table (was hardcoded Portuguese).
- New root [README.md](../../README.md): the meta-wiki is the official documentation; quickstart, principles, doc map. Last two templates and the E2E fixtures translated.
- Drive rule completed in the kit: [scripts/wiki_drive_publish.py](../../scripts/wiki_drive_publish.py) + `wiki_core/drive_links.py` + [.env.example](../../.env.example) (non-versioned artifacts live in a personal Drive folder; wiki pages point to the Drive link via the versioned manifest).
- Personal-only tests excluded; per-repo test skipif'd. 216 tests green, gates green.

## [2026-06-10] P1/P2 closure | Physical archiving + freshness budget + doc-code gate

- [scripts/wiki_archive.py](../../scripts/wiki_archive.py): physically archives resolved proposals (superseded/rejected) and their events into ingestion/archive/ via git mv, transitioning the gate to archived, adding stale_exempt and rewriting inbound links/refs.
- Freshness budget gate: `audit.freshness_budget` in wiki.config.yaml — the audit FAILS when total stale pages exceed the budget (0 disables; off by default in the kit).
- Doc-code gate: every tracked `wiki_*.py` CLI must appear in [command-reference.md](wiki/command-reference.md) and vice versa (errors both ways).

## [2026-06-10] P2 | Robustness: content chunking, deterministic dir-hash, NFKD slugify, drift check

- chunking.py: content-based boundaries (paragraphs/lines) instead of a fixed word window — editing one paragraph only changes that paragraph's chunk (was rebuilding all downstream); structure preserved. cache.py: cache_key no longer includes the whole-source hash — identical chunks dedupe across versions/sources (was invalidating 100% of the cache on any edit). Finding 4.
- source_manifest.py: deterministic sha256_directory_listing (no mtime, no dotfiles) — directory-source source_id now matches between local and clean clone/CI. Finding 3.
- ids.py: slugify normalizes accents (NFKD); accent collisions gone.
- The historical toolkit-drift helper detected differences between branches
  before downstream adoption moved to the idempotent sync command.

## [2026-06-10] P1 | Scale: incremental index + orphan GC + faster auditor

- index/sqlite.py: `index_source` reindexes ONE source incrementally (was a full FTS rebuild per ingestion); `build_index` prunes sources whose chunks file is gone; new `prune_index`. Pipeline uses the incremental path.
- [scripts/wiki_gc.py](../../scripts/wiki_gc.py): garbage-collects orphan derived artifacts (old source versions not referenced by a live proposal) + prunes the index. Dry-run by default; refuses to delete when no live source is found.
- wiki_audit.py: `tracked_files` memoized (was ~8x/run, ~16 git forks per audit).

## [2026-06-09] P0 | Cost: Batches exporter + operating discipline

- [scripts/wiki_export_batch.py](../../scripts/wiki_export_batch.py): exports pending LLM context packets in the Message Batches API format (-50%), deterministically and WITHOUT an LLM client (respects delegating intelligence to the agent). `custom_id` = chunk `cache_key`.
- New meta-wiki page [memories/system/wiki/operation-costs.md](wiki/operation-costs.md): where the cost actually goes (agent session and human time dominate; ingestion is pocket change) and the levers (session discipline, budget alert, Batches, model by profile). Registered in the meta-wiki index.

## [2026-06-09] setup | Open-source kit initialized

- Living wiki initialized from the reusable kit: deterministic core in
  [wiki_core/](../../wiki_core/README.md), `wiki_*` CLIs in [scripts/](../../scripts/README.md),
  portable skills in [.skills/](../../.skills/README.md) and templates in
  [docs/references/templates/wiki/](../../docs/references/templates/wiki/README.md).
- Example context created ([example/index.md](../example/index.md)); contexts
  are configurable in [wiki.config.yaml](../../wiki.config.yaml).
- Active gates: audit, coverage, cockpit and core tests.

## [2026-06-09] i18n | Open-source project fully in English

- `language: en` set in [wiki.config.yaml](../../wiki.config.yaml); the generated
  cockpit ([operations.md](../operations.md)) is now rendered in English via the
  language-keyed string table in [wiki_operation_compile.py](../../scripts/wiki_operation_compile.py).
- All authored content translated to English: [AGENTS.md](../../AGENTS.md), every
  page under [memories/](../index.md) (methodology pages, meta-wiki, perceptive layer,
  example context and event), the `wiki-*` skills, the page templates under
  [docs/references/templates/wiki/](../../docs/references/templates/wiki/README.md),
  [docs/README.md](../../docs/README.md), the PR template and config comments.
- Language-dependent gate checks made bilingual so English content passes: the
  coverage required mentions are language-keyed, and the quadrants section/names
  accept Portuguese or English ([wiki_audit.py](../../scripts/wiki_audit.py),
  [wiki_check_methodology_coverage.py](../../scripts/wiki_check_methodology_coverage.py)).

## [2026-09-30] system | Sealed demo admin journeys and portable source icons

- Aligned the shared presentation and process-bound administrative implementation
  with synthetic tests. Ritual phrases, dock state and URLs grant no authority;
  the demo sends no administrative API requests.
- Preserved all 102 prior public browser cells and the two downstream cells,
  and recorded four real demo journeys. An active collection test verifies the
  complete inventory without reviving retired release certification.
- Consumer-only source icons can be declared separately while retaining the
  same integrity, provenance, license and budget checks. No consumer brand,
  icon or personal information is included in the public kit.
- The [adoption guide](../../docs/references/guides/sealed-demo-admin-journeys.md)
  describes the source pin and explicit consumer migration through B0/C1/C2/C3.

## [2026-09-30] system | Explicit Personal Finance 0.1.1 compatibility adoption

- The published pack contract requires EN/ES/PT-BR. Added an explicitly selected 0.1.1 source and content-preserving 0.1.0 upgrade; 0.1.0 source/default and capabilities remain intact.
- [Upgrading](../../docs/references/guides/personal-finance-locale-upgrade.md) uses normal bounded lifecycle mutation. The [repeat-safe C3 helper](../../scripts/wiki_pack_adopt.py) checks existing source/installed pins and receipts before reporting unchanged.
- [Synthetic tests](../../tests/test_personal_finance_upgrade.py) prove legacy locale failure, preserved authored pages/templates/config, repeatable zero-write plans, receipt closure and refusal of immutable-bundle drift. All fixture bytes originate in the public kit.


## [2026-10-14] system | Reuse YAML parsing within snapshot compilation

- The [snapshot compiler](../../wiki_core/web/snapshot.py) reuses identical parsed frontmatter only during one compilation, while preserving current file/body reads, source revision checks and independent mutable mappings.
- Bounded context-local reuse is discarded on return or failure. No persistent cache, TTL change, runtime dispatch, action transition or access grant was introduced.
- [Parser regression tests](../../tests/test_frontmatter_compilation_cache.py) cover freshness, mutation isolation, thread/scoped cleanup, size limits and safe loader semantics. [Snapshot parity](../../tests/test_snapshot_frontmatter_cache.py) verifies identical complete payloads with reuse enabled and disabled.
- The [upgrade note](../../docs/references/guides/snapshot-parsing-reuse.md) records an isolated public fixture measurement and normal downstream adoption; it does not claim a consumer deployment.


## [2026-10-14] system | Preview provenance and malformed action dialogue

- The [preview adapter](../../wiki_core/web/vercel_preview.py) verifies runtime bytes against Git HEAD and frontend bytes against an isolated committed-source build before emitting a deployable package. Local dependency trees, environment and npm configuration are excluded; the receipt records the verification. [Upgrade instructions](../../docs/references/templates/deploy/web-cockpit/README.md) describe the dependency download and byte comparison.
- The [dialogue validator](../../wiki_core/action_dialogue.py) validates stored event shape and references for page audits, reads and appends. Malformed records yield a controlled coordination error without changing history or granting execution.
- [Preview regressions](../../tests/test_vercel_preview.py), [isolated-build checks](../../tests/test_preview_isolated_build.py) and [HTTP regressions](../../tests/test_web_server.py) use public synthetic inputs. These corrections do not install or activate consumer runtimes.


## [2026-10-19] system | Preserve authored roles on individual Markdown links

- [Occurrence roles](../../wiki_core/markdown_link_roles.py) carry an explicitly authored navigation or change-target intent with the literal link hash. CommonMark verifies the actual adjacent token pair and source span; uncertain syntax remains a citation. A hash is not authentication or semantic approval.
- The [input-stage producer](../../wiki_core/input_stage.py) qualifies only its target-pages column. The [generated artifact](input-stage.md) retains its prior generation date; input source dates and factual source/config cells are unchanged.
- The [existing freshness projector](../../wiki_core/freshness_impact.py) retains factual occurrences, evidence metadata and historical dependencies. [Synthetic regressions](../../tests/test_freshness_impact.py) cover a navigation-table path to a fiscal action, a generated-target path, genuine evidence and a second factual citation to the same endpoint. [Parser controls](../../tests/test_markdown_link_roles.py) cover code copies, altered links, HTML, reference links and ambiguous declarations.
- [Adoption instructions and limits](../../docs/references/freshness-impact.md) retain per-origin review for legacy citations. No runtime, account, bot, scheduler or consumer adoption is activated by this change.

## [2026-10-19] system | Explicit incremental input-stage publication

- The [input-stage writer](../../wiki_core/input_stage.py) adds opt-in `if_changed=True`, exposed as `--write --if-changed` in the [existing CLI](../../scripts/wiki_input_stage.py). Default generation remains unchanged. Exact supported modern or complete legacy Markdown keeps its bytes, inode, mtime and date; unsupported output regenerates normally.
- The ignored JSON catalog is validated separately against current complete inputs at its own generation date. A missing or changed catalog is generated now, rather than backdated to an unchanged Markdown page. The CLI reports publication/cache changes and execution time separately. [Usage and limits](../../docs/references/guides/default-open-source-process.md) distinguish checks, publication and source freshness.
- [Public synthetic regressions](../../tests/test_input_stage.py) retain whole-document, compilation-time and raw-hash consumers. A real source policy change still propagates through the ordinary Git freshness engine when its Markdown row is unchanged. No seed filter, consumption schema, account grant, runtime or consumer installation is introduced.

## [2026-10-19] system | Software records under living rules

- Documented the [existing v1 composition](../../docs/references/guides/software-change-records.md) in the [portable skill](../../.skills/wiki-viva/SKILL.md): canonical rules retain dates, limits and real factual support; historical origins and recording destinations require exact per-origin review.
- The [composite synthetic case](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/tests/test_software_change_records.py) covers two new records, inherited metadata/introduction, rule contexts and six old obligation occurrences. Negative controls retain stale rules/facts, real financial claims and actual-change propagation. It does not establish closure of a consumer wiki or activate execution.
- The [input-stage CLI](../../scripts/wiki_input_stage.py) emits a verified JSON catalog at its own generation date after a hidden-model change. [Regression tests](../../tests/test_input_stage.py) reject mismatching/malformed caches and retain read-only Markdown behavior. No graph schema or evaluator behavior changed.

## [2026-10-19] system | Validate cache dates without Markdown

- The [input-stage reader](../../wiki_core/input_stage.py) accepts only canonical ISO dates from an existing JSON catalog when Markdown is absent. The [CLI](../../scripts/wiki_input_stage.py) uses the current date for a JSON fallback; only a verified complete cache can retain its earlier date. [Regressions](../../tests/test_input_stage.py) cover invalid strings, integers, a divergent model and valid retained dates while preserving stored bytes.
- The [single-page HTTP regression](../../tests/test_web_server.py) resolves the existing configured action template and overlay, with an isolated synthetic output directory. Localized consumer paths use the same creation, editing, idempotency and stale-CAS assertions.

## [2026-10-23] system | Current policies and bounded agent delegation

- The [memory router](../../.skills/wiki-memory-router/SKILL.md),
  [coordination guide](../../docs/references/guides/context-coordinators.md),
  [subagent brief](../../docs/references/templates/wiki/subagent-brief.md) and
  [operational contract](operational-wiki-contract.md) now carry current policy
  sources, canonical task/base references, source evidence and consolidation
  destinations through the existing handoff. Each executing instance verifies
  its own tools, host/session and account. Unchanged blockers have a finite
  stopping condition and retain the same action/event/run identities.
- The [contribution adapter](../../wiki_core/action_contribution.py) supports an
  explicitly committed consumer policy for local validation of the exact
  reviewed proposal. The default still requires remote GitHub checks; local
  validation preserves independent review, configured human requirements,
  observed remote failures, canonical revision checks and branch protections.
  [Validation and recovery](../../docs/references/guides/agent-contributions.md)
  distinguish real local gate receipts from remote CI and uncertain effects.
- The [sync manifest](../../docs/references/upgrades/sync-manifest.yaml) explicitly
  includes the portable brief and synthetic coordination/contribution tests.
  The [public PR template](../../.github/pull_request_template.md) requires
  synthetic fixtures and rejects private data even on a page labeled private.
- Initial targeted checks passed 111 synthetic contribution tests across the
  [base](../../tests/test_action_contribution.py),
  [recovery](../../tests/test_action_contribution_recovery.py) and
  [validation](../../tests/test_action_contribution_validation.py) suites, plus
  21 [coordination tests](../../tests/test_coordination.py). These working-tree
  results use local Git fixtures and an explicit GitHub test double; they are
  not live CI, a merge, downstream adoption or execution evidence. Runtime
  connectivity, execution readiness and access verification remain unclaimed.

## [2026-10-24] system | Isolate canonical contribution annotations

- The [canonical log writer](../../wiki_core/action_transition.py) now emits a
  material-bound heading and a producer-declared destination link. Separate
  contributions on one day remain distinct, and the exact prior annotation
  format remains readable for retained-proposal recovery.
- [Documentary support](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/wiki_core/contribution_records.py) derives one
  observation for the exact new annotation and one structured selector for its
  canonical body receipt. Earlier log remainder and consumption hashes stay
  intact. Existing qualifications, historical artifacts, factual dates and
  unqualified dependencies remain governed by their approved contract.
- A separately reviewed v2 contract can identify exact historical ingestion
  destination occurrences for the fixed canonical annotation. The projector
  checks each existing source binding and its unchanged event hash; the helper
  extends only that explicit context to its receipt-proved new record.
  Unqualified context and historical remainder dependencies stay factual.
- [Synthetic regression coverage](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/tests/test_contribution_document_records.py)
  exercises historical remainder consumption, consecutive preparations with
  real local producers/gates, replay and legacy compatibility. Receipt forgery
  remains covered by the [effect proof controls](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/tests/test_contribution_effects.py).
  These tests do not establish an operator account, private C3, remote merge,
  selected-checkout adoption or a served runtime.


## [2026-10-25] Revocable documentary proposal effects

- The existing [admin command bus](../../wiki_core/web/admin/plans.py) now has fixed documentary prepare, publish and promote operations. The [adapter guide](../../docs/references/guides/revocable-documentary-proposals.md) distinguishes material integrity, live session authority, independent review, repository gates and served adoption.
- The [native session guard](../../wiki_core/web/admin/sessions.py) registers in-flight effects and bars new admissions after lock. Pending or uncertain outcomes are explicit; revocation is not rollback. Model tools and existing role capabilities are unchanged.
- [Local admission coverage](../../tests/test_normal_proposal_admission.py) exercises real writer/C2/local Git preparation, unchanged-material revocation, current-session resumption and byte-bound inputs. Controlled provider behavior does not prove a live account or consumer adoption.
- Synchronous proposal routes require the live session. Unsupported contribution batches and asynchronous routes do not become alternatives for this integration. Consumers adopt the reviewed kit SHA and qualify the actual selected operator independently.
- Review corrections preserve the absent human-review policy's false default and keep a private RAM-only credential exclusively for native lock confirmation. The cockpit distinguishes removed local access, admitted effects draining and uncertain remote outcomes; late responses cannot announce an obsolete completion or reactivate access.
- The [audit regression](../../tests/test_wiki_audit.py) rejects historical impact acknowledgments introduced only relative to a stale local main. Current impact evidence is evaluated against the single selected PR base, including in local validation.

## [2026-10-25] Explicit documentary introductions

- The [documentary view selector](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/wiki_core/document_view_selectors.py) can select a whole parser-delimited Markdown introduction as an explicitly reviewed factual record. The [contract](../../docs/references/freshness-impact.md#explicit-view-entries-opt-in-v2) keeps frontmatter common, exact BASE/CURRENT hashes, real context dependencies, WHOLE fallback and page freshness unchanged.
- [Synthetic regressions](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/tests/test_document_preamble.py) distinguish an independent introduction from necessary approval context, retain whole-document consumers and stale factual prerequisites, and reject invalid or uncovered selections. This capability does not qualify any consumer's actual independence or source freshness.

## [2026-10-26] Reviewed causal boundaries and precise ingestion guidance

- The optional [causal review contract](../../docs/references/freshness-impact.md#reviewed-causal-boundaries-opt-in-v2) binds complete BASE/CURRENT inputs, occurrence obligations and independent review evidence. It distinguishes an unchanged, fresh, causally reviewed consumer from an unexamined fresh page while retaining real prerequisites and downstream debt.
- [Synthetic coverage](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/tests/test_causal_review.py) preserves competing causes, historical selection scope, trust markers and stale-source blockers. No source date, account permission or promotion authority is granted by the new record.
- Corrected [ingestion guidance](ingestion-process.md) against the existing producer: secret screening precedes persistence, dry-run and score conditions are explicit, and consolidation presence checks remain distinct from source-backlink and synthesis audits. Historical update labels are retained; this is a normative review, not external factual revalidation.
- Reconciled the complete [gates guide](wiki/gates-and-audit.md) and [PR governance](wiki/pr-governance.md) against the current verifier: freshness errors remain distinct from warnings, source targets have explicit backlink semantics, legacy-event skips do not waive other gates, and transition validation does not claim retrospective history validation. Normative review dates identify this check without renewing external facts.

## [2026-10-26] Operating-cost guidance with explicit evidence limits

- Reviewed the [operating-cost guide](wiki/operation-costs.md) against the existing exporter, result writer and independent review policy. June estimates remain historical; no current billing, discount, quality guarantee or CI allowance is inferred.
- Clarified that [batch export](../../scripts/wiki_export_batch.py) prepares JSONL without submission or authentication, and that [result recording](../../scripts/wiki_llm_context_pass.py) requires the result argument and valid provenance. Runtime behavior and model defaults are unchanged.
- Consumer CI policy remains explicit. Local deterministic checks use computation even though they do not call a model; their mandatory gates are preserved.

## [2026-10-26] Complete units in reviewed causal updates

- The [causal verifier](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/wiki_core/causal_review.py) compares the exact complete record when reviewing an unchanged unit beside a repaired sibling. Freshness must hold in both snapshots; a sibling's date cannot renew an old assertion.
- The [document projector](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/wiki_core/document_records.py) identifies exact representation carriers only after checking coverage, selectors, contexts and the interpretation of every preserved component. Raw identities and all factual edges remain available to WHOLE consumers.
- [Synthetic regressions](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/tests/test_causal_review.py) retain real stale prerequisites, common premises, WHOLE demand, changing scope and evidence, competing causes and independent review. The [contract](../../docs/references/freshness-impact.md#reviewed-causal-boundaries-opt-in-v2) distinguishes untouched historical debt from the factual requirements of the actual change. No factual date, credential, permission or runtime configuration is altered.

## [2026-10-26] Explicit citations of previously applicable rules

- The existing [causal contract](../../docs/references/freshness-impact.md#reviewed-causal-boundaries-opt-in-v2) accepts independently reviewed BASE evidence for an exact new citation between already-consumed units. Complete scope, consumer bytes, authority text and local mandatory context remain guarded; factual prerequisites retain their freshness checks.
- The [applicability verifier](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/wiki_core/causal_authority.py) refuses new scopes, incomplete proofs, ambiguous occurrences, removed or reclassified relations and unreviewed meaning. [Synthetic tests](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/tests/test_causal_authority.py) distinguish documentary applicability from account authorization and retain competing causes. No historical relation, source date, permission or runtime setting is rewritten.

## [2026-10-26] Reviewed revalidation of intact normative rules

- The existing [causal contract](../../docs/references/freshness-impact.md#reviewed-causal-boundaries-opt-in-v2) can record an actual sourced review of a complete intact normative rule through the `revalidated` disposition. It requires a stale BASE, fresh CURRENT, unchanged cadence, complete normative contexts and independent review of the exact pair.
- The [revalidation verifier](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/wiki_core/causal_revalidation.py) preserves real prerequisites and competing causes. [Synthetic regressions](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/tests/test_causal_revalidation.py) reject inherited dates without proof, factual contexts, future verification, missing current evidence and replayed reviews. This mechanism does not revalidate external facts, change action/source states, or grant operational permissions.

## [2026-10-26] Occurrence-bound reconciliation of repaired premises

- The [causal contract](../../docs/references/freshness-impact.md#reviewed-causal-boundaries-opt-in-v2) can explicitly reconcile an intact consumer with a substantively repaired premise on that same arrival and seed. Complete scope, retained factual relations, freshness, other causes and independent review remain required.
- The [reconciliation verifier](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/wiki_core/causal_reconciliation.py) also proves exact append-only remainder equivalence without clearing WHOLE consumers or new records. [Arrival regressions](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/tests/test_causal_upstream_repairs.py) and [append regressions](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/tests/test_causal_append_partition.py) distinguish supported reconciliation from branch borrowing, scope loss, source aliases and stale replay. No account, credential or operational authority changes.

## [2026-10-26] Preserve relations throughout repaired factual context

- The [reconciliation verifier](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/wiki_core/causal_reconciliation.py) now checks retained relations and mandatory contexts throughout the already-consumed BASE closure. A second path to the same authority cannot hide a removed, retargeted or reclassified relation behind a repaired premise.
- [Synthetic counterexamples](https://github.com/kimlage/wiki-viva-kit/blob/c46568234f8d16d81f1e38140246a31d4faff9c8/tests/test_causal_reconciliation_review.py) cover deeper chains, cycles, multiplicity and changed contexts. Supported additions and unique relocations retain their existing limits; newly added prerequisites remain subject to factual freshness. This corrects the [PR141 review finding](https://github.com/kimlage/wiki-viva-kit/pull/141#discussion_r4383669406) without granting operational authority or reclassifying consumer data.

## [2026-10-27] Read-only lookup with explicit source provenance

- The [local lookup command](../../scripts/wiki_find.py) reuses the existing FTS index and returns source identity, location and available provenance for each match. The [command reference](wiki/command-reference.md) distinguishes index unavailability, invalid indexes and a successful search without matches.
- [Lookup regressions](../../tests/test_wiki_core.py) cover read-only access, context filtering before result limits, unsafe catalog paths and WAL handling. [Indexed-page coverage](../../tests/test_consolidate.py) preserves local page identity. Context filters select results; they do not grant access or prove source freshness.

## [2026-10-27] Origin-qualified source captures and conservative index reconciliation

- [Source identity](../../wiki_core/source_manifest.py) distinguishes equal basenames and bytes at different locations. New captures carry explicit origin and observed-time metadata; legacy captures remain discoverable through verified original manifests without rewriting their identities.
- [Incremental indexing and rebuild](../../wiki_core/index/sqlite.py) share the same selection rule. Unknown ordering, incomplete extraction and missing prior artifacts remain explicit diagnostics; no timestamp grants factual freshness or account authority.
- [Synthetic ingestion regressions](../../tests/test_source_origin_index.py) and [source-check regressions](../../tests/test_context_pass_source_artifacts.py) preserve complete captures after failed retries, reject ambiguous origin and keep read-only legacy discovery available. The [CLI guide](../../scripts/README.md#source-identity-and-index-reconciliation) documents the upgrade and limits. No raw files or consumer indexes are migrated automatically.

## [2026-10-27] Verified evidence links on action cards

- The [action dialogue](../../apps/wiki-cockpit/src/components/ActionDialogue.tsx), next step, blocker and page body reuse one [safe Markdown renderer](../../apps/wiki-cockpit/src/components/EvidenceMarkdown.tsx). Display aliases do not modify stored events, links, task state or authorization.
- The [page-content reader](../../wiki_core/web/content.py) resolves authored communication links against the same verified revision. [Published artifact links](../../wiki_core/web/repository_links.py) point to exact regular Git blobs on the configured supported repository host; untracked paths, symlinks, unpublished revisions and unsafe protocols remain unavailable. The cockpit does not serve arbitrary local files or grant new account access.
- [Content regressions](../../tests/test_web_content.py) and [card navigation tests](../../apps/wiki-cockpit/src/components/EvidenceMarkdown.test.tsx) verify pinned destinations, snapshot stability, inert unsafe links and original event preservation. Following evidence is distinct from answering a question, authorizing an operation or integrating its result.

## [2026-10-27] Context-bound reading and content-based directory identity

- [Contextual reading](../../wiki_core/llm/context_pass.py) binds recorded results to chunk bytes, supplied semantic context, source origin, prompt and model/schema. Request, check, recording, audit, quality and consolidation use the same validation; an existing cache file alone cannot prove reading.
- [Directory capture](../../wiki_core/source_manifest.py) hashes visible regular-file paths and bytes, rejecting unreadable entries and symlinks explicitly. Existing captures remain historical; no consumer source, cache, factual date, account or permission is migrated automatically.
- The [CLI guide](../../scripts/README.md#context-bound-reading-and-directory-captures) describes result fields and compatibility. [Synthetic regressions](../../tests/test_wiki_core.py), [failure cases](../../tests/test_robustness.py) and the existing [ingestion benchmark](../../tests/test_wiki_performance.py) distinguish valid reuse, changed context, incomplete results and source read failures. The binding proves the supplied packet, not current external facts or verified account access.

## [2026-10-27] Existing entry points by task and effect scope

- The [command reference](wiki/command-reference.md#common-flows) groups existing find, context, source and action methods by intended task. It distinguishes local inspection from external refresh/publication and received-result comments from documentary integration.
- The [router](../../.skills/wiki-memory-router/SKILL.md) retains checkout instructions, factual coverage requirements and canonical-change gates while avoiding global maintenance for a simple lookup. The [CLI introduction](../../scripts/README.md) points to the same map; no command, service, index, writer or authorization mechanism is added.
- The task map lives in the portable [CLI guide](../../scripts/README.md#task-entry-points), selected by C1. The public reference links to it; translated consumers can retain their own memory roots and route to the same map without copying the public memory tree.

## [2026-10-28] System | Simplify the operating core

- Retired executable release certification and documentary hash/record contracts.
- Kept source dependency review, exact-head independent review, canonical action
  writes and public/privacy gates; [freshness rules](../../docs/references/freshness-impact.md).
- Split [snapshot projection](../../wiki_core/web/snapshot_projection.py) from
  [publication and recovery](../../wiki_core/web/snapshot.py), preserving APIs.
- Narrowed [consumer sync](../../docs/references/upgrades/sync-manifest.yaml) to
  omit public demonstration bundles and generic Python suites.
- Links to removed implementation in earlier entries now point to the immutable
  pre-migration Git revision; historical assertions and dates are preserved.


## [2026-10-28] Complete simplification scope

- [Snapshot projection](../../wiki_core/web/snapshot_projection.py) shares one page
  graph across block, quality and graph views within each build; subsequent builds
  still read changed Markdown. Synthetic parity covers the complete payload.
- [Consumer sync](../../docs/references/upgrades/sync-manifest.yaml) also excludes
  generic frontend/script tests and their fixtures, retaining runtime and native
  downstream integration. Generic suites remain maintained and tested in the kit.
- Removed the unused downstream adapter-manifest generator and retired test marker;
  the [command reference](wiki/command-reference.md) reflects active entry points.
- Extended existing ingestion, action and sync integration scenarios to prove
  consolidation provenance, safe reingestion, board readback and Git rollback.
  [Release scope](../../docs/references/releases/operating-core-simplification-2026-10-28.md).

## [2026-11-02] Revision-bound reader and phase 1 context packets

The [context reader guide](../../docs/references/guides/context-reader.md) records
scoped Git reads, stable CommonMark sections and v1 approved-manifest packets.
The [command catalog](wiki/command-reference.md) links the new reader and policy
commands; the [portable CLI entry points](../../scripts/README.md#revision-bound-context)
distinguish content revision from current policy authority and legacy adapters.

The [pipeline](../../wiki_core/ingest/pipeline.py) and
[LLM request CLI](../../scripts/wiki_llm_context_pass.py) deliver actual policy
and required perspective bodies. [Caller regressions](../../tests/test_wiki_pipeline.py)
cover changed content under stable IDs and explicit policy failure. The
[coordination fixture](../../tests/test_coordination.py) measures serialized
output only: 45,766 bytes across 27 snapshot payloads versus 2,554 bytes in one
packet, with no files written. These synthetic results do not establish token
or latency savings, source freshness, external access or platform enforcement.
Existing source verification dates remain unchanged.

## [2026-11-02] Optional operator and finite proposal workflows

The [local operator contract](../../docs/references/guides/local-operator.md)
preserves generic code/content/frontend observations, finite proposals and
exact-head adoption. Execution extensions are disabled by default; source-review
jobs require an explicit installation choice. HTTP writes and gates share the
current effect-specific administrative session boundary.

[Generic adoption regressions](../../tests/test_proposal_adoption.py) retain
remote/base/head checks, revocation, recoverable intermediate state, concurrent
main protection and observation after a lost response. The
[operator regressions](../../tests/test_runtime_observations.py) distinguish
content changes from loaded code/configuration and prove that observation does
not launch effects. Historical implementation remains recoverable in Git;
source verification dates and paused installation state are not renewed.

## [2026-11-02] Context hubs resolved by authored identity

The [auditor](../../scripts/wiki_audit.py) discovers declared context hubs by
`page_id`, `page_type` and `context` beneath the configured memory root, including
nested folders. Missing and duplicate hubs remain explicit failures; folder
names do not determine ownership or access. [Synthetic cases](../../tests/test_wiki_audit.py)
cover nested domains, missing hubs and ambiguity without changing source dates.

## [2026-11-02] Bounded canonical ingestion and selective context preflight

The [canonical ingestion command](../../scripts/wiki_ingest.py) exposes approved
context and positive UTF-8 ceilings for context and the complete request. The
[bounded request contract](../../docs/references/guides/bounded-ingestion.md)
counts actual canonical output, preserves every chunk and mandatory body, and
returns a recoverable blocker before persistence on overflow or unavailable
context. Recording revalidates current context and limits; compatibility stays
explicit. [Production regressions](../../tests/test_ingestion_budget.py) cover
large sources, UTF-8 boundaries, mandatory overflow and result binding.

The [context flow command](../../scripts/wiki_context_flow.py) and
[integration guide](../../docs/references/guides/context-impact-integration.md)
connect impact by selected content/revision to canonical requirements and an
independent preflight. Requirements remain on the page; there is no additional
queue or graph and no automatic approval or merge. The
[agent skill](../../.skills/wiki-llm-context-agent/SKILL.md) routes missing input
and specific approval through supported native interfaces and the coordinator's
existing blocker channel. No source verification dates, credentials, services
or installed schedules are changed by these contracts.

## [2026-11-02] Empty-capture admission and exact approved request lookup

The [ingestion boundary](../../wiki_core/ingest/pipeline.py) revalidates source
authority and bytes before persistence even when extraction produced no chunks.
[Empty-capture regressions](../../tests/test_ingestion_budget.py) retain every
prior artifact, index and cursor after revocation or source mutation. Approved
[recording](../../scripts/wiki_llm_context_pass.py) opens the exact source
request/capture instead of global request discovery; compatibility remains
explicit. Invalid cache keys are not echoed in errors. These checks do not
claim a sandbox or additional cache permissions, and source dates stay intact.

## [2026-11-03] Authorized dynamic collection selection

The [bounded query contract](../../docs/references/guides/context-dynamic-selection.md)
connects current owner authorization, immutable Git selection, task packets and
reported results. Predicates and separate membership/selected-byte digests remain
on the existing canonical information requirement and inventory edge. The
[finite flow](../../scripts/wiki_context_flow.py) revalidates current sets and
produces one-hop impact candidates for new, removed or changed matching pages;
it does not verify external facts, schedule work or approve/merge proposals.
[Synthetic regressions](../../tests/test_context_dynamic_selection.py) cover the
protected CLI/HTTP handoff, canonical preflight and later set invalidation without
a global snapshot. Generic readiness requires explicit authorized revalidation.
No source verification date or published release/tag changes.

## [2026-11-03] Dynamic selection review corrections

[Selection receipts](../../wiki_core/context_selection.py) bind approved historical
authority coverage before current-authorized reads, so empty/nonmatching sets
cannot conceal revocation or owner changes. The
[preflight](../../wiki_core/context_integration.py) also compares the exact proposal
HEAD and refuses a consumer within its own selected set. A hub may share its
directory with queried pages: its explicit structural exclusion avoids counting
or duplicating the required anchor body. Focused synthetic cases preserve the
earlier review receipts; no release/tag or source verification dates change.

## [2026-11-03] Canonical task packets and nested editorial hubs

The [operational contract](operational-wiki-contract.md) and
[command reference](wiki/command-reference.md) now distinguish profile routing
and dialogue history from canonical protected task content. Legacy profile
packet reads return a constant migration response; exact-path dialogue retains
the guarded action writer. The [operation cockpit](../operations.md) projection
now covers explicitly typed nested context hubs and the root index, with no
symlink traversal. These are technical contract and projection corrections;
no source evidence, factual verification or existing publication date was renewed.

## [2026-11-03] Shared nested editorial input targets

The [input stage](input-stage.md) and auditor now share authored editorial hub
discovery at any memory depth, preserving root-entity → domain-hub target order.
Missing, ambiguous and cyclic hubs remain explicit warnings, with no inferred
context-policy authority. The [process guide](../../docs/references/guides/default-open-source-process.md#context)
documents the source of that resolution and the retained flat layout. The input
stage's dependency projection now includes the consumed hub metadata. This is a
technical routing correction; no existing publication/source date was renewed.

For this input-target correction, a missing hub is required only for a domain
registered in `contexts`. A distinct administrative `default_context` needs no
separate domain hub; ambiguous/cyclic declarations and unexpected source labels
still remain explicit diagnostics. This preserves the existing public catalog's
administrative system label without inventing a domain or concealing a missing
configured domain hub.

Input-stage hub eligibility now rechecks original typed metadata, including the
matching editorial context and a nonblank string page ID. A conventional
missing-primary-page fallback is diagnostic only; its filename cannot promote a
wrong-context or malformed page into the domain hub. The flat root-entity
exception requires the explicitly configured root page.
