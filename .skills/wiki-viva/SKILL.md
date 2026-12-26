---
name: wiki-viva
description: "Set up and operate a Markdown/Git living operational wiki: configure the repo, ingest sources, run delegated deep reading, consolidate memory, compile the cockpit, update the kit and ship through privacy-aware PR gates."
---

# Wiki Viva — setup and operation

Use this skill in repositories that use or are adopting Wiki Viva Kit. The
deterministic pipeline owns extraction, indexing, audits and read models. The
agent owns contextual reading and writes only reviewable proposals; no embedded
LLM client is required.

## Start every session

1. Read the `AGENTS.md` and the `wiki.config.yaml` of your wiki.
2. Inspect `git status`, current branch, worktrees and relevant open PRs.
3. Resolve the configured memory root, root entity and context hubs.
4. Preserve user changes and avoid competing with an active worktree.
5. Keep public-kit fixtures synthetic and private consumer data private.

The skills, the guides and the pages write the commands by their names. Where
[`wiki`](../../scripts/README.md#the-installed-command) is not installed, the file of the
command does the same, from the root of a wiki that has a copy of the kit:

```text
wiki check                 python3 scripts/wiki_check.py
wiki input-stage --ready   python3 scripts/wiki_input_stage.py --ready
```

For a local folder entry, read the applicable physical instruction chain and the
context index, within the task's authorized scope. A folder or link is not an
access grant. See [bounded ingestion](../../docs/references/guides/bounded-ingestion.md)
for selection, independent repositories and the local route's limits.

When serving as coordinator, follow the [coordinator role](reference/coordinator.md)
at opening and every resumption. Product integration remains with the assigned
integrator; the host must independently enforce current pauses and authority.

## Lifecycle

```mermaid
flowchart LR
    Configure --> Ingest --> Context["Delegated LLM context"]
    Context --> Consolidate --> Snapshot --> Review --> PR
    Copy["Update a copy"] --> B0 --> C1 --> C2 --> C3 --> Review
    Lock["Update wiki.lock"] --> Use["wiki use"] --> Check["wiki check"] --> Review
```

### Configure

Set `repo_id`, `owner_label`, `root_entity`, contexts, paths and privacy policy
in `wiki.config.yaml`. Shared code must not hardcode a consumer path or context.

### Ingest and read

In any wiki, start with the local commands: `wiki ingest --folder FOLDER --source FILE
--context CONTEXT`, then `wiki llm-context-pass --record-result` and `wiki consolidate`
(see [operating](reference/operating.md#2-ingest-a-source)). The protected stages are only
for a wiki whose `wiki.config.yaml` has a `context_access` block with the read lists;
elsewhere they refuse.

For approved folder-policy work, where `context_access` gives the read lists,
use the host-bound source stages or the
trusted-local-operator `--source-stage` interface of
`wiki coordination`; select the context,
source, index, approval and any explicitly authorized integrator. Separately
authorized working-tree preparation uses `wiki ingest`
with `--folder FOLDER` or a nested working directory; it is not an approved
packet and cannot be combined with those approval flags. The older approved-v1
`wiki ingest` flags are refused for new operations; historical artifacts
remain separate. Failures do not fall back between routes. See
[bounded ingestion](../../docs/references/guides/bounded-ingestion.md) for the
recording, consolidation, format and coverage limits.
Inspect the generated context request, perform the deep read, persist the
cache result through the repo's LLM-context skill, then consolidate. Never
invent provenance or store access credentials.

### Compile and review

Regenerate operational, input-stage, semantic and snapshot read models with the
repo commands, except a page that the wiki keeps as a
[short text](../../docs/references/guides/generated-pages.md). Review the conceptual
Markdown and UI diff. A green low-level test does not replace rendered-cockpit readback
for visual work.

For technical documentation edits, follow [scoped freshness](../../docs/references/freshness-impact.md).
Read the complete diff and current rules. Preserve source dates, factual
support, authority and exclusions. Use only a reasoned per-proposal documentary
classification; another factual seed still reaches its dependencies. Do not
create H2/hash/binding dossiers or iterate exemptions to make a gate pass.

## Update the kit

See first which kind of wiki it is. Each one has its own way, and the two never mix.

**A wiki without a copy of the kit** has `wiki.lock` and no `wiki_core/__init__.py`. On a new
branch:

```sh
wiki use      # writes the newest version in wiki.lock; `wiki use <version>` writes another
wiki check
```

Read "Upgrading" in the [notes of each version](https://github.com/kimlage/wiki-viva-kit/tree/main/docs/references/releases)
between the two, correct what the check finds, and make one pull request with `wiki.lock` and
the corrections. Never copy a file of the kit into this wiki, and never run the sync on it:
where there is a copy, the command runs the copy. The skills, the guides and the code of the
version in use are in the folder that `wiki path` shows, and nobody changes them there.

**A wiki with a copy of the kit** has `wiki_core/__init__.py`, and follows the sync below. It can
[take the copy out](../../docs/references/guides/drop-the-copy.md) and become one of the others.

### The sync, only for a wiki with a copy

The certification state machine is retired. Do not create release subjects,
lanes, capsules, attestations, receipts or exact matrices. Do not edit frozen
`upgrade-package.yaml` to satisfy retired tests.

Run B0 from the kit checkout:

```sh
python3 scripts/wiki_sync_from_kit.py \
  --kit . --consumer /path/to/consumer --dry-run
```

Review the add/change/remove list and the C2/C3 commands. Then create a focused
consumer branch and apply:

```sh
python3 scripts/wiki_sync_from_kit.py \
  --kit . --consumer /path/to/consumer \
  --c3-command "python3 scripts/consumer_migration.py"
```

- C1 copies only Git-tracked paths allowed by `sync-manifest.yaml`, byte-for-byte
  with executable mode. It prunes only paths previously managed by `kit.lock`.
- C2 runs deterministic kit-owned generators.
- C3 is explicit and consumer-owned. Omit it when no adapter/config/domain
  migration is required; never guess.
- `kit.lock` is portable and contains no host path, private route or evidence.
- Re-run B0: a stable consumer should show no C1 delta.
- Run the consumer's audit, pytest, Vitest/TypeScript/build and local operator.
- Use the PR for review, rollback and promotion under the consumer's own review policy.

Privacy/secret failures remain fail-closed. Personal data is valid in a private
wiki but not in a public export; access secrets are blocked everywhere.

## Release the kit

A release is a tag plus release notes and an **Upgrading** section. Run the
normal project CI and use an independently reviewed PR under the
[AGENTS.md of the kit](https://github.com/kimlage/wiki-viva-kit/blob/main/AGENTS.md).
Never push or publish when the
operator has not authorized publication.

## Core gates

In the kit, run all of these. A consumer runs the `wiki_*` gates, without
`--public-export`, and its own tests. That option is for what is about to be
published, and it refuses the personal data that a private page may keep. A
password or an access key is refused with it and without it. The kit suites
(`pytest tests/` here, cockpit `test` and `test:gates`) are not synced and run in
the kit CI at the revision pinned in `kit.lock` or `wiki.lock`. See the
[minimum consumer-owned tests](reference/setup.md#minimum-consumer-owned-tests).
The [guide of the check](../../docs/references/guides/wiki-check.md) says what each
name covers and which older command it took the place of.

```sh
wiki check                  # every check that check.run lists
wiki check --public-export  # the same, for what will be published, as the kit always is
wiki web-snapshot --check-contract
wiki pack validate --all
python3 -m pytest tests/
npm --prefix apps/wiki-cockpit test
npm --prefix apps/wiki-cockpit exec -- tsc -p apps/wiki-cockpit/tsconfig.json --noEmit
npm --prefix apps/wiki-cockpit run build
```

Focused playbooks remain in the [index of the skills](https://github.com/kimlage/wiki-viva-kit/blob/main/.skills/README.md); use only the ones required by
the current operation.
