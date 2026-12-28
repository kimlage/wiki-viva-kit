# Native action board

The cockpit's `/board` route groups canonical `page_type: action` pages by their
existing action state. It does not create a task database. A card opens the page,
its source references and evidence alongside the editable next step, priority,
blocker or result. Context and search filters share the same snapshot.

Action state is distinct from executor activity. This first board does not
claim that an agent is running, refresh external sources, dispatch agents or
copy Hermes tasks. Existing executor ownership and STOP records remain in their
own operational system until an explicit adapter connects them by canonical
page ID. Terminal actions remain terminal and can be shown with the history
filter. Missing or invalid states are visible for review.

## Run locally

```sh
npm --prefix apps/wiki-cockpit ci
npm --prefix apps/wiki-cockpit run build
wiki web-server --root . \
  --frontend apps/wiki-cockpit/dist --port 8765
```

Open `http://127.0.0.1:8765/board`. The operator serves the built frontend and API
from one loopback origin. It serves only UI assets from the given dist directory;
repository files are read through the existing page API. If the real wiki cannot
be loaded, the board shows an error instead of substituting the demo.
`/demo/board` is an explicit read-only synthetic demo.

Writes require a current effect-authorized administrative session and use the
existing action transition API, operator nonce, attempt key,
expected page hash, transition constraints, atomic persistence and receipt
chain. A stale write is rejected. The board rereads after success; it never
pretends an optimistic movement has been persisted. Saving edits the current
workspace, not approved `main`: the consumer's normal review/promotion policy
still applies.

## From the command line

`wiki action` uses the same writer, for a person or an agent that works on the files:

```sh
wiki action list --state open --state blocked
wiki action transition action-prune in_progress --reason "The saw came back"
wiki action transition action-prune blocked --reason "It rained" \
  --blocker-reason "The ground is wet" --next-action "Prune when it is dry"
```

The action is named by its `page_id` or by the path of its page. Name the state that it
already has to change only the next step or the text. `--body-file` takes a file with the
new text of the page: all that comes after the header, with the title. A change of state appends a v8 receipt. For other edits,
put the reason in the commit or in the page. The command checks the supplied reason for secrets
but does not keep it on the page. A change
that the state does not allow is refused with exit code 1, and the page stays as it was.
`wiki action list` shows the actions in any state; `wiki action-queue` has only the active
ones, and `--check` compares them with the approved branch.

## Standalone browser

Serve the built cockpit using the local operator:

```sh
wiki web-server --root . \
  --frontend apps/wiki-cockpit/dist --port 8765
```

Open `http://127.0.0.1:8765/board`. The operator nonce, revision checks and
canonical Markdown persistence apply unchanged. The cancelled Hermes extension
is no longer distributed; its removal does not remove the action board.
See the [withdrawal record](https://github.com/kimlage/wiki-viva-kit/blob/main/docs/references/releases/hermes-integration-withdrawal-2026-10-22.md).

## Reading completed work

The card distinguishes its recorded state from the current executor connection
and general automation. The latter two are **not verified in this interface**:
no live heartbeat is available. Neither a terminal action nor static coordinator
flags establish live execution. The complete original receipt remains expandable.

Related `artifact` pages that link back to the action appear with their canonical
title and short summary. They open in the existing confined page reader, with a
return-to-card button. This is a relation, not proof that the executor produced
or approved that artifact. Local paths and hashes in messages stay inert text;
there is no arbitrary file endpoint. A consumer may version a readable artifact
copy with provenance, assisted execution and retained failures stated explicitly.

Conversation display resolves known page IDs to human titles, while expandable
original records preserve literal questions, answers, identities and hashes.
Reply submission and revision checks continue to use the original protocol.

## Creating and editing a task page

In local operator mode, **New task** asks for title, text, context, responsible
and next step. Contexts come from the repository configuration. Creation uses
the registered action template and its configured output directory, through the
same safe creation writer as `wiki new`. It validates the final
page and creates it without overwriting an existing destination. A repeated
operator attempt returns its original result. A title collision is shown to the
operator; it never silently produces a differently named task. If the response
is lost, refresh and inspect the board before submitting a different title.

Open a card to edit the page. **Move to column** selects the canonical action
state in the same save. Blocking requires a reason, completion requires result
evidence, and cancellation requires its reason. Completed and cancelled tasks
retain the existing read-only rule. Assignment records responsibility only;
it does not grant accounts, permissions or tools, select an executor profile,
or start a bot.

The operator uses the page's exact content SHA for optimistic concurrency.
A stale save is rejected without overwriting the file. The draft remains in
the form; copy it before refreshing and reconcile against the current page.
Body edits preserve the submitted text, including trailing blank lines. Exact
body hashes decide whether a write is needed; the newline-normalized Git audit
projection does not decide whether text was saved. Existing v5 receipts remain
readable alongside the optional exact-byte witness in new body edits.
When a captured preimage or submitted body contains CR line endings, a v7
receipt records a logical `before_revision` and body revisions with CRLF and
CR mapped to LF;
`before_sha256` still binds the actual captured bytes and is the only accepted
CAS value. This logical match supports a Git LF blob with a CRLF checkout; it
is not a witness of the checkout's physical bytes. An operational comment is
qualified as an exact append only when its actual preimage is available. The
audit can classify a single legacy v4 or v7 comment logically without treating
it as an exact physical witness or allowing it to discharge factual impact.
Earlier receipt versions retain their existing revision rules; an older normalized
comment preimage may no longer qualify as an exact physical append. Unchanged
body bytes are preserved, while rewritten frontmatter uses LF; a document may therefore have
mixed line endings. A v7 editorial consolidation is checked as an exact
replacement in the logical line-ending representation; it does not prove the
checkout's original physical bytes from a converted Git blob. Legacy mixed
receipt chains may still fail closed if their intermediate bytes are not
available. A second routed comment also remains blocked when its prior physical
preimage cannot be proved. Contribution gates still apply the repository's Git
whitespace policy to submitted text. Contribution readback reports checkout
adoption when the action is equal after line-ending normalization; its readback
hash identifies the canonical Git blob, not physical checkout bytes. Arbitrary
Git filters and noncooperating concurrent writers are not covered by this
contract.
The API accepts a small `page_edit` allowlist, never a frontmatter patch. Other
frontmatter values, prior history and dialogue are preserved structurally;
YAML comments and formatting can change during the existing serialization.
Demo and static readers do not offer writes.

## API and compatibility

- `GET /api/actions/create`: configured creation contexts and default context.
- `POST /api/actions/create`: title, context, next_action, body, owner_kind and
  owner_ref. It returns the created page identity and file SHA.
- `POST /api/actions/transition`: existing state/support/dialogue operation,
  optionally with `page_edit` containing title, body, and a responsible pair
  (`owner_kind`, `owner_ref`). Unassigned responsibility has an empty reference;
  the canonical file omits that optional reference.

Both writes use the existing loopback/origin, nonce, bounded JSON and attempt
key protections. Edits use the same action lock, CAS, atomic replacement and
append-only receipt chain. New factual writes and reviewed contributions emit
v6, binding the operator's local UTC offset at the recorded instant. The instant
is unchanged; `updated_at` uses that local calendar, matching freshness checks.
Replay uses the captured offset, independently of the auditor's host timezone.
Comments and editorial consolidations remain v4 and preserve factual dates.
Historical v1–v5 receipts retain their UTC calendar. A new factual receipt may
normalize a legacy UTC-generated future day only when the previous date exactly
matches its last factual receipt, the new instant is strictly later, and the new
local day is no earlier than that prior instant in the captured calendar. A v6
date or an unreceipted date cannot use this exception. Only the explicit [upgrade](lean-core-upgrade.md) compacts history.
Audit accepts v1–v8 and verifies interleaved edits, dialogue and contributions
without treating an operator edit as an independently reviewed contribution.
The operator advertises `wiki_web_server.v9` and `action_page_authoring_v1`;
the browser handshake detects an old running process before a mutation.

## Upgrading

Use the existing kit sync; do not copy private pages into the public kit or
introduce another task store. From a clean consumer proposal branch, first run
B0 (`wiki_sync_from_kit.py --dry-run`) against the approved kit commit. Review
C1 managed code changes and C2 generated artifacts; run the consumer's explicit
C3 migration only if its own policy requires one. This increment needs no
rewriting of existing task pages and no automatic model or bot activation.

Apply the sync in that proposal, validate the consumer's own gates and review
policy, and merge it normally. The serving owner then builds the frontend,
updates the served checkout and restarts the existing operator. Read back its
v9 capability and verify a synthetic create/edit/move flow on the same page.
A public-kit merge does not establish personal-wiki adoption or served state.
