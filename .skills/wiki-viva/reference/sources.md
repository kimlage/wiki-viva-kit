# Sources — configure, register, and model external tools

Sources are first-class. Onboarding one is a small, repeatable process; external
tools (meetings, Jira cards, calendar events) become linked entity pages during
ingestion. Repo-path examples below use the kit's English defaults; in a
localized repo the paths differ — the `AGENTS.md` of your wiki routes to them.

## Configure a source (the process)

1. **Create the source page** (page_type `source`) under the sources dir, with
   `source_type`, `ingestion_state` (`unread | partial | ingested | stale`) and
   `last_ingested_at`. This page is the hierarchical node that holds the source,
   its rules and its ingestion log.
2. **Write its rules in the same page** and point its `config_ref:` at the page
   itself. Without this reference the kit does not read them.
   - **How to read:** how to fetch and extract, formats, frequency, how to find the
     relevant chunks, and the domain logic (e.g. ledger append-only, readback
     required, dedup key).
   - **What not to do:** what never to copy or change, and the privacy boundaries.
   - **Recipe:** the `recipe:` block that the cockpit and the agents execute. The
     `source-config` template explains each field.

   Add `input_channel_ref`, `process_refs`, `target_pages`, `quadrants` and
   perspective fields when the source should inherit the root/input-stage model.
   Sources that follow the same rules point their `config_ref:` at the one that has
   them. A source with a separate `source_config` page is still accepted.
3. **Attach it to an input channel.** The input-channel page declares the source
   system or document stream, its quadrants, refresh policy and target pages.
4. **Register it.** Run `wiki source-registry --write` so the source appears in
   the registry with its state, last update and a link to its config.
5. **Compile the input stage.** Run `wiki input-stage --write` so the generated
   stage lists the root entity, channel, inherited perspectives and target pages.
   Where one of these two pages is a [short text](../../../docs/references/guides/generated-pages.md),
   run its command without `--write`, only to see that the source is there.
6. **Ingest.** Run the pipeline (see [operating.md](operating.md)). The deep-read
   **reads the source's config rules** and applies them — the rules live in the
   page (agent-consumed), not hardcoded in the toolkit.

An agent that opens the page of a source finds in it what the source is, how to
read it and what not to do.

## Model external tools as linked entities

When a source is a meeting, a Jira/board card, or a calendar event, create the
matching entity page so the wiki stays connected:

| Tool | page_type | Lives in (en / pt) | Links |
| --- | --- | --- | --- |
| Meeting | `meeting` | `meetings/` · `reunioes/` | participants (people), decisions, actions, source |
| Jira / ticket / board card | `external_card` | `cards/` · `cartoes/` | owner (person), decision/action, source |
| Calendar event | `calendar_event` | `calendar/` · `calendario/` | attendees (people), the meeting, source |

Templates for all of these ship under the templates dir (`meeting`,
`external-card`, `calendar-event`, `source-config`). Every participant/attendee/
owner named in the body becomes a **link to that person's page** — a name with no
link is a defect (the auditor warns).

**Connectors stay yours.** Pulling cards from Jira or events from a calendar is
the agent/skill's job (there is no external client in the Python toolkit). The
toolkit only models, links and audits the resulting entity pages.
