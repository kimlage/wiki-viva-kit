# Action pages and the local operator

Each task is a canonical `page_type: action` page. The [Desk](desk.md) shows
what needs the owner's attention. Use the CLI to list or change the recorded
state, or supply a client for the [local operator](local-operator.md).
The former [board](https://github.com/kimlage/wiki-viva-kit/blob/e7a86074a9b6b7ad7adac775fa3b3ec4add6da57/apps/wiki-cockpit/README.md)
is preserved separately. A page records responsibility and evidence. The
executor's connection, permissions and current activity are separate facts.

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

## Creating and editing a task page

The local API uses the same writer as `wiki new`, with the registered template
and configured directory. A title collision cannot overwrite an existing file.
Retrying the same attempt returns its original result. Verify the current page
before submitting a different attempt if the original response was lost.

Blocking requires a reason, completion requires result evidence and cancellation
requires a reason. Completed and cancelled tasks stay read-only. These operations
change the local working tree and still require the consumer's review process.

The operator uses the page's exact content SHA for optimistic concurrency.
A stale save is rejected without overwriting the file. Keep any draft until
you have reconciled it against the current page.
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
a number, a date, a yes or a no keeps the text it had, such as the phone number
`02071234567`. YAML comments and formatting can change during the existing serialization.
Static readers do not offer writes.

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
clients should check the handshake before attempting a mutation.

## Upgrading

Use the existing kit sync; do not copy private pages into the public kit or
introduce another task store. From a clean consumer proposal branch, first run
B0 (`wiki_sync_from_kit.py --dry-run`) against the approved kit commit. Review
C1 managed code changes and C2 generated artifacts; run the consumer's explicit
C3 migration only if its own policy requires one. This increment needs no
rewriting of existing task pages and no automatic model or bot activation.

Apply the sync in that proposal, validate the consumer's own gates and review
policy, and merge it normally. The serving owner then updates the served checkout and restarts the existing operator. Read back its
v9 capability and verify a synthetic create/edit/move flow on the same page.
A public-kit merge does not establish personal-wiki adoption or served state.
