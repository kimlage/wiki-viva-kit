# Wiki command-line tools

`wiki pre-push` provides opt-in local pre-push checks, with one hook for all the worktrees;
see the [installation and consumer configuration guide](../docs/references/guides/pre-push.md).

The tools provide deterministic orchestration; contextual reading is delegated
to the operating agent. Effect scope is command-specific: local lookup and
inspection differ from source refresh and artifact publication, which can
contact external services. Use the [existing task entry points](#task-entry-points)
to choose a read or write route, and `--help` for exact flags. A command name
does not grant account access or permission to apply its effects.

## Task entry points

Choose the existing entry point by the intended task. The labels below are
not new commands or services. Read the checkout instructions and configured
memory index first; retain any stronger consumer context requirement.

**Drive artifacts:** `wiki drive-publish` uploads the
authorized files to the configured destination and saves their manifest links.
Account access and configuration do not grant authorization for a file, action
or destination; retain privacy and secret checks for that scope. `--dry-run`
reads only local files and the manifest, without authentication, network or
writes, and cannot verify remote state. Uploads use the existing local Google
Workspace helper; see [.env.example](https://github.com/kimlage/wiki-viva-kit/blob/main/.env.example) for configuration.

The selected batch is checked locally for access secrets before provider access,
including dry-run. Text is scanned directly; PDF, DOCX, XLSX and EML use the
existing local extractors too. Decoded XLSX and DOCX table values and key/value
associations are checked with the existing structured secret detector; scanning
only their escaped JSON serialization is insufficient. Adjacent cells and rows
also retain field/value and header/value associations in either orientation;
repeated fields do not overwrite earlier candidates. A nonempty extracted
body does not establish coverage of the container. DOCX headers, footers,
comments and notes, XLSX comments (including threaded comments), and PDF
annotations are refused because these parts are not covered by the body
extractors. Office part declarations are checked inside the captured ZIP.
XLSX formulas are also refused: cached results can be absent or stale, and the
publisher has no formula evaluator to validate their field/value associations.
This applies even when a cached result exists; literal-value tables remain
supported under the same secret checks.
The captured spreadsheet reader scans actual cells independently of the
declared worksheet dimensions and retains its row, column and content limits.
It requires one direct worksheet grid and refuses rows or cells outside that
validated structure, including duplicate or wrapped grids. It also rejects
inconsistent, repeated or out-of-order coordinates that a streaming reader
could omit or overwrite; it does not silently accept a partial grid.
`pypdf` parses the captured PDF page dictionaries, including compressed objects.
Missing parsers, encrypted PDFs and parsing failures also refuse validation.
A detected secret or unavailable/incomplete content validation stops that batch
without uploading it. Private information is not itself a secret and remains
governed by the authorized destination.
Unsupported binary formats require a supported validation path; an empty or
failed extraction is not evidence that their contents are safe to publish.
The uploader sends the captured, checked bytes, so changing the original file
after validation cannot replace the uploaded content. The existing captured
extractors retain their format and size limits; no parser failure grants a pass.
This is a bounded content check, not OCR or a general inspection of every
possible embedded object or format feature.

Updates use the manifest's exact ID after checking its name, folder and trash
state. An unmapped name collision, missing ID or destination mismatch requires
reconciliation; the publisher does not overwrite the first name match or create
a replacement after an update error. Successful uploads are saved individually
with complete local manifest replacement. Coordinate writers for the same
objects and manifest, and reconcile an uncertain effect before repeating it.
These checks do not provide remote CAS, name uniqueness, cross-host coordination
or durable upload intent. Those limits remain open in
[issue #234](https://github.com/kimlage/wiki-viva-kit/issues/234). C1 sync restores
this route without migrating existing objects or reconciling their manifests.

| Task | Existing entry | Scope and next step |
| --- | --- | --- |
| Today | `wiki today` | List what waits for the owner, with what is due first, from the action pages and the request lists of `today.lists`, in the files or, with `--ref`, in a Git revision. `--check` reports every line it could not read, `--answers` lists what the owner answered and waits for an agent, and `--only-answers A..B` tells whether a range has nothing but answers. It writes nothing; the format is in the [Today guide](../docs/references/guides/today.md). |
| Refresh | `wiki refresh` | `status` says when each source was last read, who reads it and what is missing. `start`, `mark`, `proposal` and `finish` are for the agent that reads the sources again when the owner asks for it: one conversation at a time, with what happened with each source. It reads no source and writes nothing in the wiki. See the [Refresh guide](../docs/references/guides/refresh.md). |
| Work | `wiki work` | Say what is happening: what waits for the person, what the agents are doing in each project, what stopped, what is ready today and what comes next. It reads the list of the day, the proposals on GitHub and, when `work.agents` is on, the conversations of the agents on this computer. A part that could not be read is said, with the reason. It writes nothing. See the [Work guide](../docs/references/guides/work.md). |
| Find | `wiki find` | Search the existing lexical index, or use `--path` for explicit local selections. Read origin and coverage gaps before treating results as evidence. No index or model is started. |
| Context | Use `wiki read` for a scoped Git read, `wiki context` or the approved mode of `wiki coordination` for an explicit task packet. | Choose explicit paths and revisions; follow original evidence. Local folder preparation is a separate route described in [bounded ingestion](../docs/references/guides/bounded-ingestion.md), not an approved packet. The profile packet path is retired; the operator index remains `caller_trust`. See [context operation](../docs/references/guides/context-operation.md). |
| Source | Use the existing source workspace, `GET /api/sources` for identity/location and `GET /api/sources/{source_id}/operations` for receipts, described in [source access](../docs/references/guides/source-access-and-ingestion.md). | Inspect retained identity, location and receipts first. [Refresh preview/run](../docs/references/guides/source-refresh-cadence.md) may contact external systems and requires the existing account and authorized scope; an unavailable original is an explicit gap. |
| Action | `wiki action list` shows the actions in any state, and `wiki action transition` changes one. Or open the same [board card](../docs/references/guides/native-action-board.md), and use its existing transition/dialogue writer for allowed local changes; reconcile retained agent results through [contributions](../docs/references/guides/agent-contributions.md). | Keep the same action and origin run/effect references; revalidate its current revision before writing. A received-result comment has its own event identity, does not consume the contribution effect, and does not incorporate its factual proposal. Other documents, rules or required generators use the existing normal multipage proposal with review and gates. |
| Desk | `wiki desk` | Open the list of the day as a local page on `127.0.0.1`, from the files or from a Git revision, or write it to one HTML file. It writes nothing, and a tapped answer is copied to the clipboard. With `today.answers` on in the approved branch, the service also takes answers of the owner and puts them there: `--open` starts a session in the browser and `--forget` ends them all. An agent never uses it to answer. With `work.agents` on, a second page shows what the agents are doing. See the [Desk guide](../docs/references/guides/desk.md). |

A lookup reports candidates, not current truth or absence. Claims about current
state need relevant source verification; absence and totals need explicit
coverage. Local writers retain authorization, live admission where applicable,
revision checks, STOP/terminal rules, idempotency and review. A local change is
not an integrated or served result. See [coordination](../docs/references/guides/context-coordinators.md)
for handoff and recovery; inspecting a result does not require redispatch.

## The installed command

[`wiki`](https://github.com/kimlage/wiki-viva-kit#install), or `wiki-viva`, is installed once
on a computer and runs these commands in any wiki. What this section says does not change
from one version to another without a notice.

| Form | What it does |
| --- | --- |
| `wiki <name> …` | Runs `scripts/wiki_<name>.py` of the version of this wiki: `wiki operation-compile` is `wiki_operation_compile.py`. |
| `wiki use [version]` | Writes the version in `wiki.lock`. Without one, it is the newest that is published. It refuses a repository with a copy of the kit. |
| `wiki path` | Shows the folder of the kit in use, with its guides, skills and code, and downloads it if it is not there. |
| `wiki version` | Shows the wiki, the version and the folder of the kit. |
| `wiki help` | Shows these forms and the commands of the version of this wiki. |
| `wiki --root <folder> …` | Works on the wiki in that folder, for a hook or a service. `--root=<folder>` is the same. |
| `WIKI_KIT=<folder> wiki …` | Tries a change of the kit in a wiki, with the kit in that folder. It says so each time. |

**Which wiki:** the one in `--root`, or the nearest folder with a `wiki.config.yaml`, the
current one or above it, inside the same Git repository. A variable that a command of
another wiki left in the environment does not count. The commands with a `--repo` of their
own, such as `wiki context`, take the repository of that wiki when `--repo` is not written.

**Which code:** the kit in `WIKI_KIT`; or the copy in the repository of the wiki, when it has
`wiki_core/__init__.py`; or the version in `wiki.lock`.

`wiki.lock` stands beside `wiki.config.yaml` and has two lines, a published version and its
commit. Empty lines and comments do not count, and with anything else, such as a conflict of
a merge, the command stops:

```text
# The Wiki Viva Kit this wiki runs. Install: https://github.com/kimlage/wiki-viva-kit#install
version: v9.4.0
commit: 0123456789abcdef0123456789abcdef01234567
```

The first use of a version on a computer downloads it from the public repository of the kit
and compares the commit. It stays in `~/.local/share/wiki-viva/<version>-<commit>`, or in the
folder that `WIKI_VIVA_HOME` names. Nobody can write there, so that a correction made by
mistake does not change every wiki of the computer; `chmod -R u+w` before you delete one.
A download that was stopped leaves a folder `.new-…` beside the versions; the next download
takes away the ones that are older than a day.
[wiki.program-files.txt](https://github.com/kimlage/wiki-viva-kit/blob/main/wiki.program-files.txt)
lists what a version takes from the repository.

The [exit codes](#exit-codes) are the ones of the command that runs. Everything that fails
before it starts is 125. In a hook, an agent takes 2 for an order to go on, so
`wiki session-hook` ends with 125 where the command would end with 2.

## Which wiki a command works on

This is for a command that is called by the path of its file, and not by its name.

A command never chooses between two wikis. It works on the first of these:

1. The folder of `--root`, in the commands that have this option. The command itself says
   what is wrong with it.
2. The folder in `WIKI_INSTALLED_CONTENT_ROOT`. Whoever starts an installed copy of this
   code, as the command `wiki` does, puts it in the environment. It needs a
   `wiki.config.yaml`, also when `--root` is written: without one, no command that follows
   this list starts. `wiki` says it only to the command that it runs. A program that this
   command starts does not have it and follows this list from the start. Only
   `wiki contribution` says a folder again, the one of the proposal, to the checks of the kit
   that it starts for a proposal without a copy.
3. The wiki that the file of the command is in.
4. When that file is not in a wiki, the wiki of the current folder: the nearest folder
   with a `wiki.config.yaml`, there or above it, inside the same Git repository.

In the third case, a current folder that is in another wiki stops the command, and the
message names both folders. Run the command of the wiki you want from its folder, or use
`--root` if the command has it. Two folders are one wiki when `repo_id` is the same in
their `wiki.config.yaml`, as in two worktrees; then the folder of the command is the one
that is read, and `wiki check` says it in its first line. So give each
wiki its own `repo_id`: without one, a wiki is only the same as itself.

The commands that take a repository in the call, such as `wiki repo-read` and
`wiki_sync_from_kit.py`, say so in `--help` and do not follow this list. `wiki context`,
`wiki context-flow`, `wiki context-schedule` and `wiki template-sections` take the wiki
that the command `wiki` gave, and the current folder only when they run by their file. The one that builds the demo of the kit always works on the kit.

## Exit codes

| Exit code | What it says |
| --- | --- |
| 0 | The command did what was asked, and a check found nothing wrong. |
| 1 | A check found a problem, or the command could not finish its work. |
| 2 | The call is wrong, such as an option that does not exist, or the command refused the work, such as a source with a secret in it. Its message says which. |
| 125 | The command could not start, and nothing was checked. It does not know which wiki it is for or, when it is called as `wiki`, it has no version of the kit to run. |

A hook or a script that calls a command must not take 125 for an answer about the wiki.

## Primary lifecycle

For direct local lookup, use `wiki find`:

```sh
wiki find "release review" --context system --limit 10
```

It reads the existing FTS index and reports provenance for each hit. It
distinguishes no matches from a missing or invalid index. Context is filtered
before the result limit, using current local metadata; unresolved identities
remain explicit gaps. Legacy index coverage/revision and factual freshness
remain unknown. This command creates no index, request, cache or model call.
Context selects retrieval results; account and session controls govern access.
An index configured for WAL is reported as unsupported instead of creating
SQLite sidecars or silently ignoring uncheckpointed data. Its journal mode is
never changed by lookup.

For a task with explicit local selections, repeat `--path` for each folder or
file, for example `wiki find "release review" --path memories/project`.
This reads selected UTF-8 Markdown/text files directly, using case-insensitive
substring AND matching; it does not open the global catalog or SQLite index.
Nested Git repositories and symbolic links are excluded; an explicitly selected
path across either boundary is refused. Results report partial coverage and do
not establish freshness, authorization or that any agent read a source. A path
selection is subject to the host process's actual permissions. Up to 16 paths,
1,000 files, 1 MB per file and 8 MB in total are accepted; traversal is also
bounded. The full selected set and sizes are checked before reading bodies;
reading stops at the hit limit and reports the number of unread files. Errors
in their contents cannot be detected without reading them. Select an independent
repository through its own explicit read flow.
Use `wiki build-index` explicitly when a rebuild is
needed. The `--context` option on `wiki llm-context-pass`
describes a delegated reading request; it does not filter that command's query.

```text
wiki ingest -> wiki llm-context-pass -> wiki consolidate
  -> wiki operation-compile / wiki input-stage
  -> wiki semantic-inventory / wiki web-snapshot -> wiki audit
```

## Revision-bound context

`wiki read` requires `--revision`, `--mode` and exact
`--allow-path` values; reads require `--section`, `--field` or explicit
`--whole-body`. `wiki context` resolves a physical context
or builds a bounded packet under the approved `wiki.config.yaml` access policy
with `--approved-revision` and a separate `--content-revision`. A `resolve`
result does not qualify the context. The caller supplies the trust boundary; selecting a
revision does not grant access. `wiki coordination`
has separate approved packet flags (`--context-id`, `--approved-revision`,
`--revision`, `--packet-request`) while profile reads return a migration response without content.
The protected local API additionally requires a host binding and an authenticated
operator session. See [protected coordination](../docs/references/guides/context-coordination-protected.md).
The [context reader guide](../docs/references/guides/context-reader.md)
explains historical evidence, current policy bodies, ingestion flags and
unsupported selections. Optional owner-only `queries` bind dynamic sets to an
existing collection contract, with explicit read/enumeration/match limits; see
[dynamic selection](../docs/references/guides/context-dynamic-selection.md).

## Bounded canonical ingestion

`wiki ingest` and `wiki llm-context-pass`
retain the working-tree compatibility route. Their approved-v1 flags are refused
for new operations, including recording and checks; existing artifacts are
preserved. For an approved folder-policy source use the existing
`wiki coordination --source-stage` interface or the
in-process host-bound stages. Those stages use v6 of the prompt, or v5 where the
configuration names it, include context with the source chunks and check the full
canonical request budget before persistence.
Approved failures do not fall back to compatibility. See [bounded ingestion](../docs/references/guides/bounded-ingestion.md)
for payloads, trusted caller boundary, formats and coverage.

For a separately authorized local entry, `--folder` selects the physical
instructions and index instead of an approved-policy packet. The guide documents
the distinct recording and consolidation selectors, explicit independent Git
reads and partial coverage. The two routes cannot be combined; an approved-route
failure never silently falls back to local preparation.

`wiki context-flow` reads canonical requirements for
impact by selected content/revision and independently preflights proposals.
Its `revalidate --context OWNER --consumer PATH` reports current dynamic-set and
selected-byte equivalence under approved authority, separately from fact freshness.
See [context impact and integration](../docs/references/guides/context-impact-integration.md):
requirements stay on the canonical page; no additional graph/queue, approval or
merge is performed automatically.

`wiki template-sections` previews an opt-in modular
section contract on a trusted working tree; it does not prove approval or access.
`wiki context-schedule` currently blocks folder-policy
requests before opening them because trusted binding and requalification are not
yet connected. It installs nothing and never admits an effect. See
[modular sections](../docs/references/guides/modular-template-sections.md) and
[context schedule advice](../docs/references/context-schedules.md).

## Source identity and index reconciliation

`wiki ingest` identifies new captures by normalized origin and
content digest. Repository-relative locations survive a checkout move;
external file locations and exact URLs remain distinct. A URL is a locator,
not proof of account identity. Legacy captures keep their original identifiers.
Explicit-source checks and `wiki cache-inspect` discover
them only when the retained manifest proves the same location and digest.

Incremental indexing and its rebuild, `wiki build-index`, select the latest
complete, timestamped observation of each proven origin. Ties and observations
without ordering evidence remain ambiguous. Observation time is neither a
provider revision nor factual freshness. Incomplete retries cannot overwrite a
complete capture of the same bytes. The ingestion result exposes index gaps;
missing prior artifacts are preserved in the incremental index and reported,
while an explicit rebuild retains its existing orphan-removal policy.

`wiki gc` lists orphaned derived artifacts by default; `--apply`
removes the selected files and then prunes the index. It refuses deletion when
no live source is found and retains sources referenced by recognized local
folder requests. An unreadable retained request stops apply before removal and
pruning. Boundary checks occur at selected stages and before each removal; they
are not an atomic cleanup transaction or filesystem confinement. For handled
boundary or removal errors after earlier removals, the command reports how many
occurred; the index may not have been pruned. An index-prune failure after
removals leaves its state unconfirmed. Inspect files and index before retrying.

## Downstream kit sync

`wiki_sync_from_kit.py` is the supported orchestrator. It runs by its path, from a clone of
the kit: a version that `wiki` installs does not have it.

```sh
python3 /path/to/wiki-viva-kit/scripts/wiki_sync_from_kit.py \
  --kit /path/to/wiki-viva-kit --consumer /path/to/consumer --dry-run
python3 /path/to/wiki-viva-kit/scripts/wiki_sync_from_kit.py \
  --kit /path/to/wiki-viva-kit --consumer /path/to/consumer \
  --c3-command "python3 scripts/consumer_migration.py"
```

`--dry-run` is B0 and never mutates. Apply performs C1 kit-owned sync, C2
generators, explicit C3 and writes `kit.lock`. It is idempotent and does not
copy consumer memory/configuration or private evidence.
`--inspect-drift --json` separately inventories managed-file drift without
writing; see the [downstream upgrade guide](../docs/references/guides/wiki-viva-v8-downstream-upgrade.md#inspect-managed-drift)
for preservation and recovery limits.

The old lane/capsule/attestation runner and migration receipts are retired and
removed. Frozen `upgrade-package.yaml` is historical documentation only.

## Synthetic hosting preview

`wiki vercel-preview` prepares an opt-in, read-only
Vercel function bundle from the committed public demo. It accepts no consumer
memory or private-data override and never deploys or changes authentication.
Build the cockpit first, then run `--demo --out tmp/vercel-preview` with a new
directory. See the [deployment template guide](../docs/references/templates/deploy/web-cockpit/README.md)
for the routing contract and separate provider-protection checks.

## Check the whole wiki

`wiki check` asks the checks of the audit and of the other
`--check` commands in one run, with each page opened once, and prints one line for
each problem: the page, the line, what is wrong and how to fix it. `--changed`
judges page by page only what changed, and `--json` answers another tool. What runs
is `check.run` of `wiki.config.yaml`; the
[guide](../docs/references/guides/wiki-check.md) says which older command each name
covers and what stays out.

## Audit messages

`wiki audit` names the page and, when it can, the line. An
invalid YAML header is an error in every Markdown file of the repository, except
source captures and tests: until it is fixed the page has no identity and no
relations. The message gives the line and the reason of the YAML reader without
repeating the text of the page. A closing `---` with a space or any other text
after it is an error too, because one reader of the kit ends the header there and
the other does not. In a page of the memory, so is an opening `---` with a space, a
blank line or a byte order mark around it, because no reader finds the header
after it. `updated_at` may be at most one day ahead, for pages written in another
time zone.

A check that cannot run is an error of its own, `check NAME stopped: REASON`. The
other checks still run and the audit fails, with or without `--check`. The one
exception is a partial clone whose approved version could not be read: the next
checks would download it, so they do not run and are named.

What an old entry of the log or of an ingestion event cites and is gone is no error,
because nobody rewrites that entry. One warning counts these citations and
`--list-stale-gaps` lists them; what the proposal writes there is judged as in any
other page. The [guide of the check](../docs/references/guides/wiki-check.md#old-entries-stay-as-they-were-written)
says what counts as old and what happens in a copy without the approved version.

A proposal may not leave one paragraph in three or more pages. Only a copy that
the proposal adds counts, compared with the commit where it left the main branch.
What the registered template of a page type gives to each page is not a copy.
Comments, tables and blocks of code are not compared. Correcting, shortening or
splitting a paragraph that the pages already had adds none; putting a mostly
different text in its place, in three or more pages, does. A page that must repeat
a paragraph lists `repetition` in `quality_exempt` and says why in
`quality_exempt_reason`:

```yaml
quality_exempt:
  - repetition
quality_exempt_reason: "Both forms must carry the legal notice in full."
```

## Privacy

Private consumer PII is valid. Use `wiki audit --public-export --check` at
public boundaries. Access secrets are blocked everywhere.

The [standalone action board](../docs/references/guides/native-action-board.md)
is served by `wiki web-server --frontend`; it does not require a native host.
The retired Hermes installer is retained in Git history only.

`wiki coordination` reads the caller-trust operator index, records exact-path dialogue and prepares explicit approved context packets without dispatching agents. See [context coordinators](../docs/references/guides/context-coordinators.md).

`wiki contribution` prepares and reconciles independently
reviewed action-body proposals with optional local agents. See the
[provider-neutral contribution contract](../docs/references/guides/agent-contributions.md)
for Git policy gates, conflict handling and adoption coverage.

`wiki page-graph` reports authored dependencies and
exact-base impact. See [scoped freshness](../docs/references/freshness-impact.md)
for reasoned documentary-only edits and conservative source review.


## Context-bound reading and directory captures

Contextual reading reuses a recorded result only when the chunk bytes, prompt,
model/schema, supplied semantic context and source origin match. The same
validation is used by request generation, checks, recording, audits and
consolidation. A cache file's existence alone is not evidence of reading.
New result packets echo each row's `context_sha256` and `chunk_hash_sha256`;
batch export includes the same contextual envelope. Legacy results stay on disk
as history and do not satisfy a newly bound request. No cache migration, source
refresh or model call happens implicitly. The binding covers the supplied
packet, not source freshness or independently verified account permissions.

Directory source identities hash visible regular-file paths and content, not
file sizes or checkout timestamps. Dotfiles remain excluded; unreadable entries
and symbolic links fail explicitly. New captures can receive a different ID;
existing manifests and references are preserved.

## Optional local operator

The [local operator guide](../docs/references/guides/local-operator.md) describes
read-only discovery, effect-specific sessions, finite proposals and opt-in
execution. External agent adapters and source-review jobs default to disabled;
reader/context/ingestion CLIs do not require a resident process or scheduler.

### Integration observation

`wiki integration-check` observes proposal
readiness and Git lifecycle hygiene without mutation:
`wiki integration-check --root /path/to/repo [--pr N] [--json]`.
See [integration observation](../docs/references/guides/agent-contributions.md#read-only-integration-observation)
for the supported GitHub adapter, exact-head handoff and local-gate limitations.

### Rebase equivalence

[patch_equivalence](../wiki_core/patch_equivalence.py) proves, commit by
commit, whether a rebased head kept every reviewed commit: a conflict-free
replay onto the new base with no new commit, and whitespace-sensitive patch
identity, from local Git objects only:
`python3 -m wiki_core.patch_equivalence --reviewed <sha> --rebased <sha> [--onto <ref>]`.
It prints the `Equivalence:` line and the per-commit pairs for the proposal and
exits 0 only when every commit is unchanged; see the
[integration contract](../docs/references/guides/context-coordinators.md#integration-by-destination).

### Optional session hook

`wiki session-hook` adapts provider lifecycle JSON to
integration observations and bounded executor handoffs. It is opt-in; see the
[session hook guide](../docs/references/guides/context-coordinators.md#optional-session-hooks)
for arguments, STOP authority, limitations and provider configuration.
