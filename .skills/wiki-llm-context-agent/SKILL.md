---
name: wiki-llm-context-agent
description: Run the deep contextual reading (LLM pass) over the chunks selected by wiki_core, write the result to the cache, and then consolidate and INTEGRATE what was read into the target wiki pages (ingesting = integrating). The intelligence lives in the agent that runs the repo (Claude/Codex/Gemini), not in a Python LLM client.
---

# Wiki LLM Context Agent

Where the command `wiki` is not installed, see
[Start every session](../wiki-viva/SKILL.md#start-every-session).

## Architecture model

`wiki_core` does the deterministic work (root/input-stage compilation,
download/gather sources, extract text, chunking, index, excerpt selection) and
assembles a **context package**. YOU, the
agent that runs this repo, perform the deep reading, write the result, and then
consolidate and INTEGRATE what you read into the target wiki pages — the work
does not end at the cache. There is no embedded Python LLM client — by design.

The shared-cache checks report missing deep reads and unconsolidated events
within their actual coverage. Protected source artifacts use a separate cache
and remain outside generic checks.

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

## Flow

1. Read the authorized instructions, context index, source request and prompt.
   Identify any missing context before drawing conclusions.
2. Read every pending chunk and produce one result with its exact identities.
   Preserve omissions, perspectives and source references.
3. Use `wiki llm-context-pass` with the original source, context, folder and limits.
   If an input changed, prepare and read a new request. Inspect partial writes
   before retrying.
4. Review the event and proposed targets. Integrate the evidence into the
   affected pages, record `consolidated_into`, check the proposal and follow
   the repository's review policy. Verify the result after integration.

## Rules

- The authorized integrator may update target memory pages in the proposal;
  applying them to the approved version follows the PR policy and the
  `AGENTS.md` of your wiki.
- Fill in the four quadrants or declare explicit absence (the validator
  fails an empty quadrant).
- Every claim declares `status_epistemologico` and references the `chunk_id`.
- Mark `sensitivity.has_pii: true` when there is personal data (PII -- allowed
  on a private page) and `sensitivity.has_secret: true` when there is an access
  secret (always blocked). Never repeat the raw value in either case.
- Reuse the cache: do not reprocess a chunk whose `cache_key` already has a result, unless
  the source, the chunk, the prompt_version, the schema_version, or the profile changes.
- When the excerpt is insufficient, record in `uncertainties` that it is necessary to
  expand the local search — do not invent context.
- `source_refs` proves provenance; `moc_parent`/parent hub proves navigation.
  Do not leave generated relation pages parallel to the context hierarchy.


## Missing input and approval interfaces

- Use the executing harness's actual native question interface for missing
  information, and its actual approval interface for a concrete effect still
  requiring authorization. Honor existing grants; do not ask again merely
  because a generic procedure mentions approval.
- Return the structured blocker to the coordinator through the existing task
  response: exact action, target, sanitized reason, owner, required action,
  supported interface and resume condition. Preserve its identity on retry.
  Do not send notifications to external channels without existing authorization.
- Never invent a login diagnosis, deep link, tool capability or approval button.
  Do not request passwords, tokens or MFA values in the task text. If no native
  question/approval interface is available, report that concrete limitation,
  keep dependent work pending and continue independent authorized work.
- A timeout, silence or an operator saying “done” does not prove a grant or a
  completed effect. Verify the supported resume condition. A denied action
  remains denied until materially new, relevant evidence permits one bounded
  retry; observe an uncertain outcome before attempting its effect again.
