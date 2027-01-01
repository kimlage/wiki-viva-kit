# Bounded ingestion requests

Use authorized local sources. Do not persist credentials or individualized
links prohibited by the source policy, including in local caches. `wiki ingest` and
`wiki new-ingest` stop with exit code 2 when the source or its address has an access
secret. They cannot recognize every individualized link. If a safe
capture cannot preserve the required evidence, stop and report the gap.
## Working-tree folder entry

The caller must have permission to read all selected inputs.

For example, from the wiki root, choose the context folder and prepare a source
(replace the example paths and context):

```sh
wiki ingest --folder path/to/context \
  --source path/to/source.md --context SOURCE_CONTEXT
```

The source must exist and be authorized, and the context must have the required
instructions and index. This command prepares a local request; it does not prove
native session instruction loading or grant access.

This is local context preparation, not proof of native instruction discovery,
an ACL or a sandbox. The selected entry reads its instructions and index without
opening the global source catalog or block world. Source configuration, linked
sources and other context remain unresolved; links do not grant access. The
source must be an explicitly selected regular file inside the wiki or a URL;
access-bearing URLs are refused. Folder ingestion does not
update the global search index or score event. Filesystem checks do not prevent
concurrent replacement. Multiple folders may retain distinct requests for the
same source. A complete, matching source capture is reused; a partial or
different capture blocks with `source_capture_differs` and is preserved: to take the new reading,
move the files of that source id out of the derived manifests, text and chunks. When the source cannot be
read whole this time, the earlier capture stays: a complete one with the warning `source_capture_incomplete`, and
one that was not whole either with the blocker `source_reading_incomplete`. Re-emitting an identical request
preserves its original bytes. Local requests have a 2,000,000-byte retention
limit even when a larger request budget is supplied; an oversized request is
blocked before capture or request files are written, without truncation.
If local persistence fails, `written: false`
means persistence did not complete; `partial_effects: unknown` warns that
partial effects may exist and require inspection before retrying. Folder entry
does not provide scoped query search.

To include an independently authorized Git file with this source, append
`--repo ROOT IDENTITY REVISION PATH` to both ingestion and result recording;
repeat it for each selected file. `ROOT` is its local Git root, `IDENTITY` is
the credential-free host/path of its configured origin, `REVISION` is a full
commit SHA, and `PATH` is an exact tracked file. The request retains the root,
origin, commit, path, blob and hashes with the selected text. The caller must
provide the same authorized selections again when recording; each is checked
again before the result is written. When recording, also pass `--request`
with the exact retained request; repeat `--repo` for local consolidation. For
`--check`, repeat the same source, context, folder, index, limits, profile and
every repository selection used for the result, as applicable. The check uses
the recomposed request; it does not select a retained `--request`.
The configured origin and the receipt are
not authorization or proof of remote identity. Reads use the chosen Git commit,
without fetching or including working-tree edits; reading an old commit does
not establish that it is current.

An integrator can compare a previously recorded independent Git selection with
an explicitly chosen newer revision without editing the wiki:

```sh
wiki consolidate --source SOURCE_ID --request REQUEST_PATH \
  --source-file SOURCE_FILE --folder CONTEXT_FOLDER --source-page SOURCE_PAGE --candidate CANDIDATE_PAGE \
  --repo-compare REPOSITORY_ROOT IDENTITY NEW_REVISION FILE_PATH
```

Repeat `--candidate` for the pages the integrator explicitly selects; use
`--index` when the folder used a non-default index. The retained request,
recorded result, local instructions, selected source file, source locator and the
selected file's Git receipt are revalidated. Other repository selections in the
request are not revalidated by this comparison. A changed file and a candidate's current requirement on the
selected source page can produce `review_pending`. Whether that interpretation
actually consumed the Git file remains `unknown`; unselected pages are not
inspected, coverage is partial, and no review or fact verification is claimed.
These are nonblocking suggestions for manual triage; they do not change a gate
or assert that a factual update is necessary.
The caller supplies the repository selection under the host's actual permissions;
the configured origin is not an access grant. Source files exceeding 16 MB
cannot be revalidated by this diagnostic.

Local-folder results use the existing cache under a `local-folder` subdirectory;
recording them requires the current source and folder to be revalidated. Results
written through the legacy unrequested bypass stay in the legacy cache and do
not satisfy a local-folder request. Earlier results in the shared legacy cache
remain intact but are not evidence for the new local entry; re-record after the
selected inputs are checked. Existing legacy and approved v1 caches retain their
previous paths. This separation is not an ACL against a process with filesystem
access. The existing cache-summary command reports the legacy root only; its
file count does not include `local-folder` results.

The ingestion response names the retained request. Record each result with the
same explicit source, folder, index and limits; the CLI selects the matching
request and revalidates the inputs. Git-bound recording additionally requires
the exact `--request`. For consolidation, select that request with
`wiki consolidate --source SOURCE_ID --request REQUEST_PATH --emit-event
--source-ref SOURCE_PAGE_ID` (add `--packet` when needed). Each interpretation
has its own event and gate state. For local requests, pass `--candidate PATH`
for each candidate page to inspect; an empty list is allowed. The packet marks
that its coverage includes only those candidates and performs no global catalog
or FTS search. Legacy consolidation keeps its global catalog and search, and
requires corresponding host access. Neither a folder selection nor a request
identifier grants access. GC
preserves contextual requests, their packets and matching source captures for
explicit review. The request and result formats used by approved v1 remain
unchanged. Earlier prototype local requests and results remain on disk; their
folder binding is not silently upgraded to the new identity, so consolidation
reports them as requiring re-emission. Re-prepare and re-read a new request
when adopting the new binding.

Local events and packets retain each selected Git file's configured identity,
commit, path, blob and content hashes. The configured identity is not remote
authentication. They also retain the complete source SHA-256 from the request;
the source capture manifest link is a local, potentially gitignored reference for
authorized consultation. Local events omit capture and verification dates when
those dates are not bound to the selected request; the event update date is not
evidence that the source was captured or verified on that date. The local gate
checks canonical event names for a request and rejects duplicates among those
names; it does not scan other owners for renamed copies. The separately
authorized global audit checks for duplicate page IDs.

When the local-folder route reuses a shared source capture, its manifest retains
the context recorded for that capture; a later compatibility ingestion without
a folder can replace the shared manifest.
A global catalog filtered by that field can therefore omit another interpretation
of the same source; it does not establish complete coverage for that context.
Quality telemetry reports physical chunks once and interpretation calls separately.

## Recoverable blockers

A blocked preparation in `wiki ingest` returns exit code 2. A blocker names
the action, target, reason, owner, required action and resume condition.
Inspect partial local writes before retrying.

The operating agent follows the [context-reading skill](../../../.skills/wiki-llm-context-agent/SKILL.md):
use the harness's real native question or approval interface when available,
return the same blocker to the coordinator, and resume only after the stated
condition is supported. A headless caller without an approval interface leaves
the dependent step pending and continues only independent authorized work.
No response, timeout or configuration declaration fabricates consent.
