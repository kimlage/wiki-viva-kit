---
page_id: system-wiki-perceptual-layer-insight
page_type: source_catalog
title: "Perceptive layer and Information -> Insight cycle"
tags:
  - wiki/meta
  - status/active
status: active
context: system
visibility: private_self
updated_at: 2026-10-06
stale_after_days: 90
sources_policy: documentacao_do_proprio_sistema
gate: github_pr
sensitive_data_policy: private_sensitive_allowed
purpose: "Document the perceptive layer (journal, map, infographic) and the review of proposed insights."
moc_parent: memories/system/wiki/index.md
related_pages:
  - memories/system/wiki/index.md
---

# Perceptive layer and Information -> Insight cycle

Updated on: 2026-06-09.

The living wiki separates two natures of content. On one side, the **canonical
memory**: pages with declared sources, gate by PR and auditing, which the wiki treats as
shareable truth. On the other, the **perceptive layer**: subjective, provisional
and private records that exist **before** anything becomes truth. The
perceptive layer is where the owner's perception is admitted without disguising itself as fact;
the Information -> Insight cycle is the controlled path by which a slice of that
perception (or a signal gathered by the system) can, with consent and review,
be promoted to canonical knowledge.

This page documents the method and the tool. For the deterministic part that
gate, auditing and ingestion impose, cross-reference the sibling pages listed at the end.

## Why a separate layer

Mixing perception with fact corrupts both. If perception enters as truth,
the wiki begins to assert things no one validated; if perception is forbidden, the
owner loses the place to think out loud and the system goes blind to tensions,
mood and context readings that only exist in the head of whoever operates. The solution is to
give perception its own space, marked, private and non-canonical, with an
explicit promotion boundary.

This boundary is encoded in the frontmatter of the perceptive pages, in the
[perception_policy](#perception_policy-the-mark-of-the-layer), and does not depend on
isolated human discipline: the gate by PR and the auditing guarantee that nothing
crosses the boundary by accident. See
[operational-wiki-contract.md](../operational-wiki-contract.md) and
[git-approvals.md](../git-approvals.md).

## The three perceptive artifacts

The perceptive layer has three forms of record, each with its own
template in [docs/references/templates/wiki](../../../docs/references/templates/wiki/journal.md).

### Journal (private perceptive entry)

The journal is the rawest form: a dated entry with context, state/mood, what
became clear, where there was tension and learning about one's own role. The template
is [journal.md](../../../docs/references/templates/wiki/journal.md). Three structural
points deserve highlighting:

- `page_type: journal_entry` and `status_epistemologico: percepcao` — declare that
  the page is perception, not truth.
- `visibility: private_self` and `stale_after_days: 30` — private by default and with a
  short validity window, because perception ages fast.
- The `## Promote? (consent)` section — the controlled exit point: the author
  decides whether some **slice** (never the entire entry) may become insight, claim
  or context note, with anonymization applied and target visibility
  `private_reference`, always via PR.

### Relations map (tensions and stakeholders)

The relations map is a perceptive read of a situation: stakeholders, roles,
perceived tensions and context. The template is
[relationship-map.md](../../../docs/references/templates/wiki/relationship-map.md). It
carries `status_epistemologico: hipotese` — it is how the author **interprets** the
relations today, subject to review, and not the truth of those involved. Tables separate
what is evidence from what is mere perception, and the page requires a confidence level and explicit
review triggers.

### Infographic / visual artifact

When the read becomes a diagram (tension map, stakeholder diagram,
infographic), the visual artifact is treated as a derived output, never as a source
of truth. The map template itself points the diagram to a derived area
via a Markdown link and does not embed the binary in the page.

## Accessibility as a requirement of the layer

The `perception_policy` of the templates makes accessibility mandatory, not
optional. Every visual artifact of the perceptive layer needs:

- `alt_text_required: true` — a short textual description of the diagram.
- `color_only_encoding_forbidden: true` — information can never depend only on
  color; it needs a label, thickness or redundant shape.
- `plain_language_summary_required: true` — a plain-language summary that
  conveys the main relations without the visual.

The templates already reserve the `## Accessible text alternative` section for this.
The rule exists because an insight that can only be read in the colored diagram is not
promotable: no one besides the author can audit the read.

## perception_policy: the mark of the layer

The `perception_policy` block in the frontmatter is what distinguishes a
perceptive page from a canonical page. The fields that matter:

- `layer: perceptiva` — declares the layer.
- `is_canonical_truth: false` — the page is never a source of truth, by construction.
- `subjective_inputs_allowed: true` (in the journal) — subjective inputs are
  legitimate here.
- `preferred_outputs` — expected formats (free text, tension list, relations
  map, etc.).
- `accessibility` — the three requirements above.
- `promotion` — the exit contract: `requires_consent: true`,
  `requires_anonymization: true`, `target_visibility: private_reference`,
  `gate: github_pr`.

The real hub of the layer is [index.md](../perception/index.md), in
[memories/system/perception](../perception/index.md), which lists the living perceptive
pages and reaffirms: nothing there is a source of truth and every promotion requires
consent + PR.

## The Information -> Insight cycle

Use the [journal and relationship map](../perception/index.md) to find an
observation worth testing. Search for the underlying pages with `wiki find`.
Cite the evidence and any disagreement in the proposal. Keep the interpretation
separate from the observed facts until the proposal passes review.

## Related

- Operational cockpit: [operations.md](../../operations.md).
- Root MOC of the memories: [index.md](../../index.md).
- Hub of the perceptive layer: [index.md](../perception/index.md).
- Journal template: [journal.md](../../../docs/references/templates/wiki/journal.md).
- Relations map template: [relationship-map.md](../../../docs/references/templates/wiki/relationship-map.md).
- Same architecture in the ingestion (LLM pass): [ingestion-process.md](../ingestion-process.md).
- Gates, auditing and secret detection: [gates-and-audit.md](gates-and-audit.md).
- Karma and scoring: [karma-gamification.md](karma-gamification.md).
- Page and promotion contract: [operational-wiki-contract.md](../operational-wiki-contract.md).
- PR approval flow: [git-approvals.md](../git-approvals.md).
- Method coverage matrix: [methodology-coverage-v5.md](../methodology-coverage-v5.md).
- Conventions and the AGENT contract: [AGENTS.md](../../../AGENTS.md).
- Wiki auditor: [wiki_audit.py](../../../scripts/wiki_audit.py).
