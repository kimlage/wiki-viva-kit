# Template - page contract

```yaml
---
page_id: example
page_type: context_hub
title: "Human title"
aliases:
  - Short page name
  - Alternative name for wikilink
tags:
  - wiki/context
  - context/system
  - status/active
status: active
context: system
context_id: holon-system
parent_context_id:
audience:
  - private_self
visibility: private_self
purpose: "Why this page exists."
updated_at: YYYY-MM-DD
stale_after_days: 30
sources_policy: fontes_vivas_primeiro
allowed_sources:
  - markdown_memory
  - source_manifest
  - human_note
quadrants_required:
  - exterior_individual
  - exterior_collective
claims_policy:
  require_source: true
  allow_uncertain_claims: true
  uncertainty_label_required: true
compilation_policy:
  update_mode: diff_proposal
  merge_pending_updates: true
  supersede_old_proposals: true
gate: github_pr
gates:
  - gate_id: page_steward_approval
    required_for:
      - canonical_change
      - visibility_change
    approvers:
      - role: wiki_steward
    quorum: one
    sla_hours: 72
agents_allowed:
  - wiki-memory-router
  - wiki-ingestion-agent
  - wiki-operation-compiler
outputs_allowed:
  - markdown_page
  - timeline_entry
  - insight_candidate
  - action_candidate
sensitive_data_policy: private_sensitive_allowed
owner: {{owner_id}}
related_holons: []
source_refs: []
source_counts:
  live_sources: 0
  references: 0
  derived_artifacts: 0
claims: []
decisions: []
actions: []
evidence_refs: []
moc_parent: memories/index.md
related_pages: []
backlinks_expected: []
attachment_policy: "Attachments live in data/raw, data/derived or docs/references with a Markdown link."
---
```

A page has only the relation fields that it uses. One that is not in the header, such as
`claims` or `evidence_refs`, is accepted as an empty list is. `roles` and `responsibilities`
belong in the pages of a role, of a responsibility and of an assignment, and their templates
have them. To say which responsibility an action serves, write the action in `actions` of the
page of the responsibility.

`related_pages` refers to indexed wiki pages, by page ID or repository-relative
path within the configured memory root. An existing document outside that root
is not a page-graph node. Move such a reference from `related_pages` to a
clickable Markdown link in the body, preserving its meaning and destination;
do not create a page or assert a relationship that has not been verified.
After migrating legacy metadata, rerun the semantic inventory and the consumer's
normal audit and review gates.
The body link preserves the documentary reference, but does not create a typed
`related_page` graph edge. If that edge is needed, refer to an existing verified
wiki page representing the document, and link that page to the document.
To locate candidates locally, search the configured memory root with
`rg -n -A 12 '^related_pages:' <memory-root>` and inspect each field, including
longer lists and inline values, for targets outside that root. This search is a
review aid, not a complete parser; do not publish its potentially private output.
Run `wiki check` from the consumer root
after the reviewed edits.

# Title

Updated at: YYYY-MM-DD

## Contract

- Purpose:
- Audience:
- Accepted sources:
- Required quadrants:
- Claims policy:
- Compilation policy:
- Gate:
- Parent MOC:
- Related pages:
- Expected backlinks:
- Attachment policy:
- Include freely (private personal repo): personal data/PII -- CPF, CNPJ,
  names, values, dates, counterparties, addresses, documents, decisions and
  financial/professional details. On a private page they raise no warning; redact only
  before exporting/publishing.
- Never include (anywhere): tokens, cookies, passwords, access codes,
  credentials, individualized secure links or full dumps without criteria.
- Links: every local path cited must be a clickable Markdown link.
- Obsidian: follow [obsidian-conventions.md](obsidian-conventions.md); aliases and
  tags help the graph/Dataview, but do not replace real Markdown links.

## Optional factual-unit declaration

For a scoped fact represented by a consumer-specific page type, declare the
exact scalar `information_role: factual_unit` in frontmatter. Keep the concrete
`page_type`, confirmed confidence, verified_at and evidence_refs; follow the
[full factual-use contract](../../guides/information-impact.md#explicit-current-or-historical-consumption).
Legacy claims need no marker. A present invalid marker blocks qualification,
even on a claim. Do not add the marker to hubs, catalogues or sources merely to
make them ready: it is eligibility only, and grants no truth or access.

## Consolidated content

-

## Related

- MOC:
- Related pages:
- Expected backlinks:

## Pending items

-
