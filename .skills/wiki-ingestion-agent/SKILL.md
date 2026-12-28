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

## Workflow

1. Follow the [memory router](../wiki-memory-router/SKILL.md) for your role.
   An authorized coordinator selects applicable root, channel, source config,
   template and perspective inputs. Report any missing evidence.
2. Prepare the source using the local commands above. The caller needs access
   to each selected file. The folder and index do not grant permission.
3. Read the complete returned request and selected context. The agent performs
   the contextual deep read; `wiki_core` does not call a model. Retain omissions
   and produce results bound to the request's chunk identities.
4. Record one result per chunk with the same source, context and folder.
5. Prepare the event and integration packet with `wiki consolidate`. Inspect
   partial writes before retrying. Historical protected caches remain separate.
6. Integrate the
   result. The authorized integrator uses the packet to update target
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
   and inspect the request, results and event. This check does not prove that the
   agent read or incorporated content. Apply the proposal to the approved
   version only through the repository's approval and PR policy.
7. When the project requires a separate flat ingestion proposal, use its
   existing process and `wiki new-ingest`
   within the authorized scope. Verify the actual integration separately.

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
