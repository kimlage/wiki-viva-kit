# Optional local operator

The wiki's Git reader, context packages and finite ingestion commands work
without a web server, frontend, scheduler or external agent process. Start the
local operator, `wiki web-server`, only when an HTTP client
needs it. The [board](native-action-board.md) projects canonical Markdown actions;
its presence does not prove that an executor or schedule is running.

## Read and effect boundaries

Page, source, coordination and version observations are read routes. The
operator observation reports separate code-at-boot, current code, content commit
and served frontend bytes; an unknown frontend source commit stays unknown.
This read does not reconcile jobs, contact an external agent or rebuild a global
snapshot.

Action writers, briefs, job submission, gates, snapshot publication and source
copy/apply/refresh operations require a current
administrative session and the capabilities for that effect. The same checks
apply on execution after a plan was reviewed. Origin checks, expected revisions,
attempt keys, locks and atomic writers remain necessary; a local address or a
configuration declaration grants none of those capabilities.

The existing `wiki.proposal.prepare`, `publish`, `promote` and `adopt` commands
retain separate effects. Preparation returns the observed proposal branch,
base and head in `output.proposal`; it does not claim publication, merge or
served installation. Promotion requires independent review and gates on the
exact head. Adoption verifies the approved remote state and preserves the
proposal branch. A lost response requires observation before retry; revocation
can leave a recoverable intermediate checkout instead of authorizing rollback
or another effect automatically.

## Explicit execution extensions

External agent adapters default to disabled. An installation can explicitly
choose its available adapter through `codex.enabled` or `claude.enabled` in
the `wiki.config.yaml` of your wiki. This controls availability;
account authentication, target permission and task authorization still require
the adapter's actual checks.

Deterministic source-review execution is a separate opt-in:

```yaml
admin:
  source_review_enabled: false
```

Without it, `sources.review_pending` is absent from the administrative catalog
and cannot be planned through the bus. Its finite
[source-review planner](../../../wiki_core/web/source_review_jobs.py) remains
available to trusted Python callers. Enabling the extension retains source
allowlists, explicit budgets, proposal branches and current session admission;
collection alone does not verify facts. The operator starts no job worker when
all execution extensions are disabled. No setting installs or resumes a schedule.

## Applying changes

A new content commit is a new read revision. Loaded operator code and process
configuration require a controlled restart; a frontend change requires a new
build and installation of that bundle. The UI cannot perform a universal
reload/rebuild/restart. Preserve prior artifacts, pending evidence and the
paused state of schedules before an installation change; apply the normal
review and consumer adoption policy.

## Installed operator code and separate content

An operator can opt into a separate, versioned code release with an explicit
content checkout and frontend bundle:

```sh
/path/to/qualified-python /path/to/release/scripts/wiki_web_server.py \
  --installed-code --root /path/to/content --frontend /path/to/bundle
```

Use a fixed, reviewed release and a Python environment whose dependencies work
under `-I`; `PYTHONPATH` is intentionally ignored in dispatched subprocesses.
The root must be an existing, canonical, nonsymlink directory distinct from the
code root. It needs a `wiki.config.yaml`: without it a dispatched command stops with
the exit code 125, as [every command does](../../../scripts/README.md#which-wiki-a-command-works-on)
when it does not know its wiki. An optional frontend directory must also be canonical and distinct
from both roots. The `dist` folder that `npm run build` makes inside a clone of the kit is
refused when that clone is the code release: copy it to a folder outside both roots and name
that copy. The binding is fixed for the process lifetime; replacing the content
root or changing tracked code or resources under the checked release paths causes
subsequent dispatch to fail.
Keep the code release immutable while the operator is running: checks before
launch cannot remove every filesystem race and are not a sandbox. Identify the
served bundle and its provenance separately; a matching local file alone does
not prove its build origin.

In this mode, the fixed shared Python command, gate and ingestion entrypoints
run from the code release, with the content root explicitly bound and isolated
imports. The isolated child checks the parent binding before importing release
code and restores that binding before invoking the entrypoint. Consumer-configured source adapters, source-review jobs, answer
observers, contribution gates requiring scratch or arbitrary commands, and
external frontend builds, and Codex/Claude job execution are unavailable until
separately qualified; they do
not fall back to running code from the content checkout. The `pytest` gate is
unavailable in installed-code mode: the cockpit disables its action and does
not treat an older receipt as a current pass. The old receipt remains intact.
A separately authorized and qualified operator must perform any required test
validation; this unavailable gate does not establish a pass. This does not change
permissions, enable jobs or make untrusted content safe. A wiki without a copy of the kit
(no `wiki_core/` of its own) has no `scripts/` for the buttons to run, so `wiki web-server`
starts it in this mode without `--installed-code`, and says so. A wiki with its copy keeps
the legacy coupled behavior. Read and review the actual code/content/frontend
state before claiming an installed process is serving the intended versions.
