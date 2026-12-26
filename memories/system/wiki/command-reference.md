---
page_id: system-wiki-command-reference
page_type: source_catalog
title: "Command reference"
tags: [wiki/meta, status/active]
status: active
context: system
visibility: private_self
updated_at: 2026-10-06
stale_after_days: 90
sources_policy: documentacao_do_proprio_sistema
gate: github_pr
sensitive_data_policy: private_sensitive_allowed
purpose: "Reference of all wiki_* deterministic CLIs."
moc_parent: memories/system/wiki/index.md
related_pages: [memories/system/wiki/index.md]
---

# Command reference

Commands provide deterministic orchestration with different effect scopes.
Local lookup and inspection do not imply permission to refresh a source or
publish an artifact externally. Run `wiki <name> --help` for
exact options; only use preview/apply modes actually exposed by that command.

The installed command `wiki`, or `wiki-viva`, runs each of them in the version of the kit
that the wiki names: `wiki check` is `wiki_check.py`. See
[the installed command](../../../scripts/README.md#the-installed-command).

| Command | Purpose |
| --- | --- |
| [wiki_launcher.py](../../../wiki_launcher.py) | The installed command itself, with the forms `wiki use`, `wiki path`, `wiki version` and `wiki help` |
| [wiki_action.py](../../../scripts/wiki_action.py) | List the actions in any state, and change the state or the text of one |
| [wiki_action_adopt.py](../../../scripts/wiki_action_adopt.py) | Adopt a downstream action baseline |
| [wiki_action_queue.py](../../../scripts/wiki_action_queue.py) | Read and validate the derived action queue |
| [wiki_archive.py](../../../scripts/wiki_archive.py) | Archive resolved proposals/events |
| [wiki_audit.py](../../../scripts/wiki_audit.py) | Audit contracts, links, secrets and public PII |
| [wiki_audit_proposal.py](../../../scripts/wiki_audit_proposal.py) | Check authorized changed Git text for secrets without claiming global audit |
| [wiki_build_demo.py](../../../scripts/wiki_build_demo.py) | Regenerate the public synthetic demo |
| [wiki_build_index.py](../../../scripts/wiki_build_index.py) | Build the local source/chunk index |
| [wiki_cache_inspect.py](../../../scripts/wiki_cache_inspect.py) | Inspect derived cache |
| [wiki_check.py](../../../scripts/wiki_check.py) | Check the whole wiki in one run and name the page, the line, the reason and the way out. See the [guide](../../../docs/references/guides/wiki-check.md) |
| [wiki_check_methodology_coverage.py](../../../scripts/wiki_check_methodology_coverage.py) | Check methodology coverage |
| [wiki_consolidate.py](../../../scripts/wiki_consolidate.py) | Compile a deep read into an integration packet |
| [wiki_context.py](../../../scripts/wiki_context.py) | Resolve the approved folder context or build an explicit or anchored-query task packet |
| [wiki_context_flow.py](../../../scripts/wiki_context_flow.py) | Assess selective context impact, revalidate dynamic sets, derive canonical requirements and preflight proposals without approving or merging |
| [wiki_context_schedule.py](../../../scripts/wiki_context_schedule.py) | Read-only schedule advice; folder requests currently block before opening pending host binding and requalification |
| [wiki_desk.py](../../../scripts/wiki_desk.py) | Open the list of the day as a local page, with what the agents are doing when the wiki says which program has them and a button that asks for a reading of the sources when one says who reads it, or export it to one HTML file; it writes only the answers of the owner, when the wiki has them on |
| [wiki_drive_publish.py](../../../scripts/wiki_drive_publish.py) | Publish authorized artifacts to the authorized Drive destination with privacy and secret safeguards; dry-run stays local. See [publisher limits](../../../scripts/README.md#task-entry-points). |
| [wiki_export_batch.py](../../../scripts/wiki_export_batch.py) | Export context requests in batch format |
| [wiki_extract_source_manifest.py](../../../scripts/wiki_extract_source_manifest.py) | Build a deterministic source manifest |
| [wiki_extract_text.py](../../../scripts/wiki_extract_text.py) | Extract and chunk a source |
| [wiki_find.py](../../../scripts/wiki_find.py) | Read-only lexical lookup with provenance and explicit index/context gaps |
| [wiki_gate.py](../../../scripts/wiki_gate.py) | Inspect/transition proposal gates |
| [wiki_gc.py](../../../scripts/wiki_gc.py) | Remove orphan derived artifacts |
| [wiki_ingest.py](../../../scripts/wiki_ingest.py) | Prepare working-tree compatibility ingestion; new approved-v1 flags are refused |
| [wiki_ingestion_closure_report.py](../../../scripts/wiki_ingestion_closure_report.py) | Report ingestion closure |
| [wiki_input_stage.py](../../../scripts/wiki_input_stage.py) | Compile the input stage |
| [wiki_insight_job.py](../../../scripts/wiki_insight_job.py) | Gather signals for an insight |
| [wiki_llm_context_pass.py](../../../scripts/wiki_llm_context_pass.py) | Assemble/check delegated LLM context |
| [wiki_migrate_templates.py](../../../scripts/wiki_migrate_templates.py) | Migrate page templates |
| [wiki_migration_inventory.py](../../../scripts/wiki_migration_inventory.py) | Inventory template migration needs |
| [wiki_new.py](../../../scripts/wiki_new.py) | Scaffold a canonical page |
| [wiki_new_ingest.py](../../../scripts/wiki_new_ingest.py) | Scaffold an ingestion proposal |
| [wiki_okf_check.py](../../../scripts/wiki_okf_check.py) | Validate an OKF bundle |
| [wiki_okf_export.py](../../../scripts/wiki_okf_export.py) | Export an OKF bundle |
| [wiki_okf_import.py](../../../scripts/wiki_okf_import.py) | Preview an OKF import |
| [wiki_okf_visualize.py](../../../scripts/wiki_okf_visualize.py) | Build an OKF viewer |
| [wiki_operation_compile.py](../../../scripts/wiki_operation_compile.py) | Compile the daily cockpit |
| [wiki_operational_pass.py](../../../scripts/wiki_operational_pass.py) | Compile sources/actions/contexts |
| [wiki_pack.py](../../../scripts/wiki_pack.py) | Validate/operate experience packs |
| [wiki_pack_adopt.py](../../../scripts/wiki_pack_adopt.py) | Explicit repeat-safe C3 adoption of an installed pack version |
| [wiki_page_graph.py](../../../scripts/wiki_page_graph.py) | Check graph reachability and impact |
| [wiki_performance.py](../../../scripts/wiki_performance.py) | Plan, run and verify fail-closed performance evidence |
| [wiki_pr_summary.py](../../../scripts/wiki_pr_summary.py) | Summarize a PR |
| [wiki_quadrant_contract.py](../../../scripts/wiki_quadrant_contract.py) | Print the AQAL quadrant contract |
| [wiki_integral_map.py](../../../scripts/wiki_integral_map.py) | Generate or check one anchor integral map |
| [wiki_quadrant_projection_report.py](../../../scripts/wiki_quadrant_projection_report.py) | Review quadrant projections |
| [wiki_quality_report.py](../../../scripts/wiki_quality_report.py) | Report quality/cost telemetry |
| [wiki_read.py](../../../scripts/wiki_read.py) | Read explicitly scoped Git content by revision, stable section or frontmatter field |
| [wiki_refresh.py](../../../scripts/wiki_refresh.py) | Say when each source was last read and who reads it, and keep the state of a round that reads them again; it reads no source and writes nothing in the wiki |
| [wiki_repo_read.py](../../../scripts/wiki_repo_read.py) | Read an explicitly selected file in an independent local Git repository with origin identity and revision |
| [wiki_score.py](../../../scripts/wiki_score.py) | Record/view karma events |
| [wiki_semantic_inventory.py](../../../scripts/wiki_semantic_inventory.py) | Verify authored semantics/read models |
| [wiki_source_registry.py](../../../scripts/wiki_source_registry.py) | Compile the source registry |
| [wiki_sync_from_kit.py](../../../scripts/wiki_sync_from_kit.py) | Dry-run/apply B0/C1/C2/C3 kit adoption |
| [wiki_sync_guarded.py](../../../scripts/wiki_sync_guarded.py) | Prepare and apply an externally admitted, plan-bound C1 sync |
| [wiki_template_sections.py](../../../scripts/wiki_template_sections.py) | Preview modular section structure or filling on a trusted working tree |
| [wiki_today.py](../../../scripts/wiki_today.py) | List what waits for the owner today and which answers wait for an agent, from actions and request lists, without writes |
| [wiki_vercel_preview.py](../../../scripts/wiki_vercel_preview.py) | Prepare a synthetic-only Vercel function preview without deploying |
| [wiki_web_deploy_bundle.py](../../../scripts/wiki_web_deploy_bundle.py) | Prepare deployment inputs |
| [wiki_integration_check.py](../../../scripts/wiki_integration_check.py) | Observe integration readiness and Git lifecycle hygiene without writes |
| [wiki_session_hook.py](../../../scripts/wiki_session_hook.py) | Adapt optional session hooks to integration observations |
| [wiki_pre_push.py](../../../scripts/wiki_pre_push.py) | Install and run optional local pre-push checks |
| [wiki_contribution.py](../../../scripts/wiki_contribution.py) | Prepare, review and reconcile provider-neutral action-body contributions under consumer Git policy |
| [wiki_coordination.py](../../../scripts/wiki_coordination.py) | Prepare an approved folder task packet or protected source stage, read the caller-trust index or record exact-path dialogue; profile reads return migration; no model call |
| [wiki_web_server.py](../../../scripts/wiki_web_server.py) | Run the localhost operator API |
| [wiki_web_snapshot.py](../../../scripts/wiki_web_snapshot.py) | Generate/check atomic cockpit snapshot |
| [wiki_work.py](../../../scripts/wiki_work.py) | Say what is happening now, from the list of the day, the proposals on GitHub and the conversations of the agents, without writes |

The cancelled host integration is retained in the [withdrawal record](../../../docs/references/releases/hermes-integration-withdrawal-2026-10-22.md) and Git history, outside this active CLI catalogue.

## Common flows

Use the portable [task entry points](../../../scripts/README.md#task-entry-points)
for find, context, source and action. They describe existing methods, effect
scopes, coverage and the distinction between a receipt and integration.

The [phase 1 context guide](../../../docs/references/guides/context-reader.md)
separates the raw reader, approved-manifest packets and legacy caller-trust
coordinator context. The [finite operation runbook](../../../docs/references/guides/context-operation.md)
connects explicit protected coordination to independent preflight, review and readback. Content revision and current policy authority are separate; a digest
does not prove factual freshness or service access.

Use [wiki_find.py](../../../scripts/wiki_find.py) for direct lookup before
preparing a reading request. `--context` filters observed local metadata before
the hit limit; `--source` selects an exact indexed identity. Missing/invalid
index and no matches are distinct states. A zero-result query does not prove
absence from unindexed sources, unresolved metadata or current external facts.
No index, cache or request is created. Index revision and factual freshness are
not verified by this lookup. In contrast, `--context` on
[wiki_llm_context_pass.py](../../../scripts/wiki_llm_context_pass.py) labels the
delegated request and does not filter its retrieved hits.

```sh
python3 scripts/wiki_find.py "pending decisions" --context system
# Approved source stage payloads and limits: see bounded ingestion guide.
python3 scripts/wiki_coordination.py --root REPO --context-id CONTEXT --approved-revision APPROVED_SHA --source-stage prepare < STAGE.json
python3 scripts/wiki_sync_from_kit.py --kit . --consumer /path/to/consumer --dry-run
python3 scripts/wiki_performance.py plan --profile cycle1 --out /tmp/wiki-performance-plan.json
python3 scripts/wiki_check.py
```

For protected source stages, the [bounded ingestion guide](../../../docs/references/guides/bounded-ingestion.md)
defines the payload, host binding, supported formats and coverage limits. A
stage result is not independent review or incorporation.

`wiki_sync_from_kit.py` apply performs byte/mode-equal C1, deterministic C2,
explicit C3 and writes portable `kit.lock`. The consumer PR is the review and
rollback boundary. The retired lane/capsule/receipt runner is not part of the
catalog.

`wiki_pack_adopt.py` selects an explicit published version of an already
installed pack. It delegates changes to the bounded declarative upgrade and
validates the bundle and receipts before an unchanged replay; it never installs
a missing pack or transforms user-authored content. See the
[Personal Finance upgrade guide](../../../docs/references/guides/personal-finance-locale-upgrade.md).

`wiki_performance.py` uses only deterministic public-synthetic fixtures. The
`standard`, `stress` and `soak` profiles remain inert unless the exact plan SHA
and explicit heavy-run authorization are both supplied; evidence is written
outside the Git subject.
