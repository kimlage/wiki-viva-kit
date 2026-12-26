# wiki_core

Deterministic Python core for the wiki viva kit.

This package owns configuration loading, source manifests, extraction, chunking,
indexes, gates, graph checks, page types, score events, quality telemetry,
Wilber/AQAL quadrant contracts, the local web cockpit read/action model and
portable export/import helpers. The retired release-certification and drift
machinery is removed; downstream adoption uses
`wiki_sync_from_kit.py`. The web package also owns safe source triage,
ingestion wizard planning and proposal-branch Git workflow contracts for the
localhost operator API. It intentionally does not embed an LLM client.

[paths.py](paths.py) discovers canonical actions and sources in the configured
directories anywhere under `paths.memory_root`, including nested contexts, while
[traversal.py](traversal.py) prunes symlinks and nested Git repositories. The
legacy global directories remain supported and need not exist in a local-only
layout. Global projections reference those same pages; a shared source keeps
one canonical page referenced by its consumers. Discovery grants no access.

For consumers upgrading this behavior, no relocation or duplicate index is
required. Preserve page IDs, context, owner and existing writer/CAS contracts.
Preserve the consumer's explicit [nested-source selection](../docs/references/guides/source-registry-consumer-policy.md).
Without that policy, recursive discovery remains the default. Configuration
fallback checks the source's own sources directory's `config` subtree before
the legacy global config; explicit `config_ref` still takes precedence. Regenerate
affected projections through the consumer's reviewed sync PR and its gates.

[action_state.py](action_state.py) is the shared read/compatibility vocabulary;
[action_transition.py](action_transition.py) is the fail-closed writer. It
enforces the transition table, action contract fields, safe chained receipts,
atomic persistence and PR-base audit diagnostics without disabling legacy
reads. Concurrent writers share a hashed per-action lock below ignored
`data/derived/` with `flock` on macOS/Linux. Action writes fail closed on
Windows until handle-pinned reparse-point traversal exists; static flat
snapshot builds remain supported there. The temporary file is fsynced before
atomic replacement and POSIX also fsyncs the parent directory.

[check.py](check.py) runs the existing checks over the same material, each page
opened once, and [check_messages.py](check_messages.py) turns their messages into the
page, the line, what is wrong and how to fix it, in each language, with the reasons of
[check_reasons.py](check_reasons.py). [command_names.py](command_names.py) writes each
command there in the form that runs where the message is read. In a large wiki, [check_apart.py](check_apart.py)
runs some of them at the same time. A rule stays in the module that already had it. See
the [guide](../docs/references/guides/wiki-check.md).

[append_only.py](append_only.py) says which pages only grow, for every check that asks,
and which of their lines the change did not write.

[today.py](today.py) builds the read-only list of what waits for the owner from
active actions and request lists. [today_dates.py](today_dates.py) reads and
writes its dates, [today_items.py](today_items.py) reads the one-line requests
and their cards, and [today_text.py](today_text.py) writes the Markdown from the
payload alone. [today_answers.py](today_answers.py) alone writes and reads the line
of an answer, and [today_history.py](today_history.py) asks Git whether a range only
has answers and whether one was lost. See [Today](../docs/references/guides/today.md).

[work.py](work.py) puts together what is happening now, from three readers that fail
apart: the list of the day, [work_proposals.py](work_proposals.py), which asks GitHub
with `gh`, and [work_t3_code.py](work_t3_code.py), which reads the conversations of
T3 Code. [work_agents.py](work_agents.py) has the model that any reader of agents
fills in and the only rule about what a task is doing, and
[work_text.py](work_text.py) writes the text. See [Work](../docs/references/guides/work.md).

[temporal.py](temporal.py) owns the canonical semantic-time parser, explicit
precision and conflict rules. [web/temporal.py](web/temporal.py) adapts current
page/source/ingestion/action/decision/receipt read models and emits the
count-reconciled `temporal_graph.json`; the static snapshot is complete, while
the same builder provides fingerprint-bound cursor pagination for a future
transport. See the [temporal kernel guide](../docs/references/guides/temporal-kernel.md).

[experience_packs.py](experience_packs.py) is the public facade for the
declarative pack kernel. Its split validation/state/lifecycle modules verify
registry and immutable tree hashes, exact licensed asset inventories, privacy,
namespaces, dependencies, slots, receipts and installed composition. Mutations
use one POSIX operation lock plus semantic compare-and-swap and rollback; the
consumer's configured memory root is never hardcoded. Packs cannot execute
code or weaken core gates. See the
[experience-pack authoring guide](../docs/references/guides/experience-pack-authoring.md).

[revision_folder.py](revision_folder.py) keeps the pages of one Git revision in a
private folder, for readers that need a folder, and leaves the branch, the index
and the files of the repository as they are. [web/desk.py](web/desk.py) is the
local service of the desk and its export to one file. When a wiki has answers on,
[web/desk_answers.py](web/desk_answers.py) keeps what the owner answers until it is
in the approved branch, [web/desk_clone.py](web/desk_clone.py) is the only one of them
that uses the network and makes commits, and [web/desk_state.py](web/desk_state.py) holds
the private folder and the sessions. See [Desk](../docs/references/guides/desk.md).

Agent-facing commands live in [scripts](../scripts/README.md). The
[context operation runbook](../docs/references/guides/context-operation.md)
connects restrictive policy and revision-bound packets to external task
execution and independent integration. [Schedule advice](../docs/references/context-schedules.md)
is optional and does not install or execute a scheduler.

[freshness_impact.py](freshness_impact.py) evaluates actual changed pages and
both historical and current dependencies. Documentary classifications are
per-proposal review inputs, not persistent hash contracts. See
[scoped freshness](../docs/references/freshness-impact.md).

[action_contribution.py](action_contribution.py) writes one reviewed action body
and its existing memory-log annotation, protected by immutable-parent policy,
CAS, exact-head review and Git readback. See
[agent contributions](../docs/references/guides/agent-contributions.md).

Snapshot [projection](web/snapshot_projection.py) builds and validates the read
models. [Publication](web/snapshot.py) owns disk revisions, locks, atomic
promotion and recovery. Existing public imports remain available.
