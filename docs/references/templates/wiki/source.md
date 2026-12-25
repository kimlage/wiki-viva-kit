# Template - source or artifact

```yaml
---
page_id: source-example
page_type: source
title: "Source - example"
aliases:
  - Source example
tags:
  - wiki/source
  - status/active
status: active
context: system
visibility: private_self
updated_at: YYYY-MM-DD
stale_after_days: 45
sources_policy: metadados_sem_dump
gate: github_pr
sensitive_data_policy: private_sensitive_allowed
owner: {{owner_id}}
# --- Source identity read by the cockpit's source read model (wiki_core/web/sources.py) ---
# slack | gmail | whatsapp | web | repo | manual … (feeds the recipe too)
platform: ""
# The stable address on that platform (workspace/channel, label, url, repo).
source_locator: ""
# The path of this page, which holds the rules and the `recipe:` block below.
config_ref: ""
# What the rules of this page add to the ones of the root and of the channel.
# Write each item of a list on its own line, as `  - item`: the kit takes `[a, b]` for one name.
input_channel_ref: ""
process_refs: []
target_pages: []
quadrants: []
perspectives_required: []
perspectives_optional: []
perspectives_skip_with_reason: []
# Optional local brand asset. Keep the file below apps/wiki-cockpit/public/source-icons/;
# remote URLs and traversal paths are rejected. Known platforms such as Google
# Drive already have a bundled identity, so declare this only for custom brands.
# visual_identity:
#   key: organization-name
#   label: "Organization name"
#   asset_path: /source-icons/organization-name.webp
#   # transparent | light | dark
#   background: light
# Versioned SYNC telemetry -- a successful receipt + closed event is canonical
# evidence and survives clean clones. Per-stream derived cursors are preferred;
# for exactly one selected stream, this receipt is the safe clean-clone fallback.
sync:
  # ISO datetime of the last sync attempt (empty until the first run).
  last_run_at: ""
  # never | ok | partial | failed | needs_auth | parser_error | secret_blocked | running | queued
  last_status: never
  # Link to the ingestion_event that recorded the last run.
  last_event_ref: ""
# Canonical v8 projection used by the cockpit. The audit rejects unknown values
# here before snapshot publication; flattened source_<field> inputs remain
# readable only for compatibility with early v8 pages.
source_lifecycle:
  state: configured
  freshness_state: never_synced
  # never | ok | failed | needs_auth | parser_error | secret_blocked
  last_attempt_state: never
  # configured | manifested | extracted | indexed | deep_read | proposal_ready | integrating | gate_pending | complete
  pipeline_stage: configured
  pipeline_stage_timestamps: {}
  # pending | accepted | reviewed_no_change
  adoption_state: pending
  # Required and secret-safe when state=blocked.
  blocked_reason: ""
  # Required non-empty closure when adoption_state=accepted.
  emitted_page_ids: []
  emitted_action_ids: []
  proposal_ids: []
  # Required for accepted/reviewed_no_change.
  accepted_ref: ""
  # Required for reviewed_no_change.
  reviewed_no_change_receipt: ""
  secret_safe_log_refs: []
# [{id: person-..., role: owner|curator}] -- who owns/curates this source.
stewards: []
# Legacy ingestion hints, still read by `wiki source-registry` and the audit gate.
# source_type feeds the registry's Type column; the recipe's schedule supersedes refresh_policy.
source_type: reference
# unread | partial | ingested | stale
ingestion_state: unread
last_ingested_at: ""
# recurring | event_driven | on_demand | archival
refresh_policy: event_driven
# Used with last_ingested_at/updated_at to suggest next refresh.
refresh_cadence_days: 45
# Optional explicit override when a known event drives the next read:
# next_refresh_at: YYYY-MM-DD
# refresh_trigger: "what should cause the next read"
# Who reads it again in a round of `wiki refresh`: agent, or login when a person has to enter an account.
# Without it, no round reads this source.
# refresh_by: agent
# In the place of refresh_by, for a source that is read together with another one.
# refresh_with: source-other
related_holons: []
source_refs: []
source_counts:
  original_sources: 1
  derivative_markdown: 0
  derived_artifacts: 0
claims: []
decisions: []
actions: []
evidence_refs: []
moc_parent: memories/sources/index.md
related_pages: []
backlinks_expected: []
attachment_policy: "Keep the original traceable; attachments and derivatives must be Markdown links."
---
```

# Source - example

> Illustrate by default: record the source's attributes as a table, not loose
> prose. See the representation conventions in
> [obsidian-conventions.md](obsidian-conventions.md).

## Attributes

| Attribute | Value |
| --- | --- |
| Type | `memory` / `reference` / `artifact` / `raw` / `no_ingest` |
| Origin | where it comes from |
| Captured at | YYYY-MM-DD |
| Format | pdf / email / sheet / chat / repo / image / audio / note |
| Original location | Markdown link to the traceable original |
| Reliability | `low` / `medium` / `high` |

## Type

`memory` | `reference` | `artifact` | `raw` | `no_ingest`

## Policy

- This repo is personal and private: the source may be read and have personal data
  (PII -- names, values, dates, CPF, CNPJ, counterparties, address) extracted into
  Markdown whenever it improves operational memory, classification, CRM,
  reconciliation, decision, or context. On a private page it does not raise a warning.
- Keep a link to the original.
- Never copy a token, cookie, password, access code, credential, individualized
  secure link, or full dump without judgment -- anywhere.

## How to read

- How to fetch and extract it: format, frequency, scope.
- How to find what is relevant: filters, windows, tabs, labels.
- Domain logic: append-only ledger, mandatory readback, deduplication key.

## What not to do

- What never to copy, change or send, and what stays private.

## Recipe

The cockpit and the agents execute this block when `config_ref` names this page.
The [source config template](source-config.md) explains each field and has the
optional ones.

```yaml
recipe:
  schema_version: wiki_source_recipe.v1
  platform: ""            # the same as above
  locator: ""             # the same as `source_locator` above
  source_kind: collection # item | collection | account | endpoint | repository
  pipelines:
    - { kind: content, cadence_days: 30 }
  streams:
    - id: ""              # the concrete channel, label or tab inside the source
      label: ""
      selected: true
      privacy: private_sensitive_allowed
      target_pages: []    # the memory pages that this stream keeps fresh
  auth:
    method: none          # none | env | mcp | keychain | onepassword | oauth_file
    ref: ""               # a POINTER to the credential, never the secret
  schedule:
    mode: on_demand       # one_shot | on_demand | recurring | event_driven
    cadence_days: 0       # >0 only when mode is recurring
  how_to_export: |
    Describe how a human exports the authorized RAW of this source.
```

## Ingestion log

This page is the hierarchical node holding this source's ingestion log: each
ingestion becomes a row linking the normalized event. The source registry
([system/source-registry.md](../../../../memories/system/source-registry.md))
indexes these pages with state and date.

Freshness comes from the **recipe** of the page in `config_ref`: each
stream declares its own `cadence_days`, and the cockpit compares it to the stream's
cursor. The `sync:` block above only records the last *run* (status + timestamp);
"Sincronizar com Codex" advances the cursors and writes the receipt it points to.
(`refresh_policy`/`refresh_cadence_days` remain for the legacy registry only.)

Use the nested `source_lifecycle` block for authored v8 telemetry. Legacy
`source_last_attempt_state` values `partial`, `running` and `queued` are still
accepted and normalized to `failed`, `ok` and `ok`, respectively, with an audit
warning. Unknown or translated values are never guessed: the audit names the
field and allowed alternatives, and the final snapshot contract remains
fail-closed. If a flattened compatibility field and its nested equivalent are
both present, their normalized values must agree.

Acceptance is evidence-bound: `accepted` requires `accepted_ref` plus at least
one `emitted_page_ids` closure; `reviewed_no_change` requires `accepted_ref` plus
`reviewed_no_change_receipt`; and `state: ingested` requires one of those two
adoption states. A blocked source requires a secret-safe `blocked_reason`, a
failure-shaped last attempt and pending adoption.

Lifecycle, pipeline and adoption edges follow the explicit transition tables
in `wiki_core/source_lifecycle.py`. The pipeline advances one proven stage at a
time, permits only the declared integration/gate retry edges and starts a new
cycle through `complete -> configured`. This release intentionally has no
Markdown writer for those transitions yet. Changes to an existing source's
lifecycle, pipeline, adoption or last-attempt state therefore fail closed at
the Git-base audit with a receipt-required diagnostic. New sources have no
prior transition and remain valid when their complete initial declaration
passes this contract. The next wave must add an atomic writer with append-only,
content-bound attempt/history receipts before those existing-page edits can be
accepted.

| Date | Event | State |
| --- | --- | --- |
|  |  |  |

## Related

- MOC:
- Manifest:
- Derivatives:
- Impacted pages:
