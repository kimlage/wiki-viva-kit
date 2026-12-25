---
name: wiki-ingestion-agent
description: Convert a new source into deterministic manifest, extracted text/chunks, normalized event, contextual LLM plan, and PR-ready ingestion proposal; update target memory pages in the authorized proposal and follow the repository policy for applying it.
---

# Wiki Ingestion Agent

Where the command `wiki` is not installed, see
[Start every session](../wiki-viva/SKILL.md#start-every-session).

## Start with the local commands

These work in any wiki. From the wiki root, with the folder of the context:

```sh
wiki ingest --folder FOLDER --source path/to/source.md --context CONTEXT
wiki llm-context-pass --record-result result.json --folder FOLDER --source path/to/source.md --context CONTEXT
wiki consolidate --source SOURCE_ID --request REQUEST_PATH --emit-event --source-ref SOURCE_PAGE_ID --candidate PAGE
wiki llm-context-pass --folder FOLDER --source path/to/source.md --context CONTEXT --check
```

The first prepares the request, the agent reads it and the second records one result
per chunk, the third writes the event and the last says what is still pending. The
[bounded ingestion guide](../../docs/references/guides/bounded-ingestion.md#working-tree-folder-entry)
has the details.

The protected stages of `wiki coordination --source-stage` are only for a wiki whose
`wiki.config.yaml` has a `context_access` block with the read lists; elsewhere they refuse.

## Workflow

1. Follow the [memory router](../wiki-memory-router/SKILL.md) for your role.
   An authorized coordinator selects applicable root, channel, source config,
   template and perspective inputs. A packet-bound executor uses those bodies
   and exact slices; it does not read the global index/input-stage catalog or
   other fronts automatically. Missing required context is a structured blocker.
2. Where `context_access` gives the read lists, for an approved folder-policy source, use
   `wiki coordination --source-stage prepare` with the source, context selection,
   approved revision and any authorized integrator. Folder and index may be selected explicitly or
   resolved from cwd within the wiki; the approved `index.md` takes precedence
   over `README.md`. Without an explicit context ID, an existing host binding
   must authorize the discovered context. Cwd grants no access and must not cross
   an independent Git repository. Use the same folder and index for each stage.
   Read the
   [bounded ingestion guide](../../docs/references/guides/bounded-ingestion.md)
   for stage payloads, byte limits, formats and coverage. Host-pinned independent
   Git selections require their own grants and remain supporting evidence.
3. Read the complete returned request and selected context. The agent performs
   the contextual deep read; `wiki_core` does not call a model. Retain omissions
   and produce results bound to the request's chunk identities.
4. Record results through `--source-stage record` with the same selections,
   policy, limits and integrator. Use `--source-stage inspect` for authorized
   readback of explicitly selected results or a retained integration proposal.
   Recording and inspection do not prove comprehension or incorporation.
5. Prepare the event and integration packet through `--source-stage consolidate`
   with the same bound request, authorized source page, canonical event target
   and explicitly selected candidates. Git-derived events need a separate
   host publication grant. A failed write can leave partial effects to inspect.
6. The standalone manifest/text/index tools and the local commands above work
   in the working tree for authorized callers; they do not apply folder policy. The old approved-v1 ingestion and recording flags
   are refused for new operations. Generic shared-cache checks do not inspect
   protected artifacts.
7. INTEGRATE — ingesting = integrating, the work does not end at the recorded
   result: the authorized integrator, guided by the packet, must update target
   hubs/concepts in the authorized proposal incrementally
   before creating parallel relation pages;
   create/update load-bearing claim pages (conflict fields `supersedes`/
   `superseded_by`/`conflicts_with`/`conflict_resolution` when claims collide);
   resolve or record every conflict and ambiguity; fill the event's
   `consolidated_into` (each non-source target page references the source in
   `source_refs`; source identity targets use the event/lifecycle closure and
   never self-reference); every new action/claim/decision/meeting/person/project/source
   page declares the hub it belongs under in `moc_parent`; keep its
   quadrant placement relative to the page's active center (`subject_ref`,
   `subject_role`, `parent_projection` for nested roots/templates, and
   `projection_overrides` for exceptions) instead of flattening everything
   against the wiki root; run `wiki check`
   green within its coverage, and separately inspect the bound
   protected request, results and event. This check does not prove that the
   agent read or incorporated content. Apply the proposal to the approved
   version only through the repository's approval and PR policy.
8. When the project requires a separate flat ingestion proposal, use its
   existing process and `wiki new-ingest`
   within the authorized scope. A protected event is not itself a flat gate
   proposal, and neither a proposal nor an event proves integration.

## Output

- Manifest path.
- Text/chunk paths.
- LLM context status.
- Input-stage status and inherited target pages.
- Event path.
- Integration status: packet path, targets updated, `consolidated_into` closed.
- Proposal path.
- Pages impacted.
- Privacy and gate risks.
