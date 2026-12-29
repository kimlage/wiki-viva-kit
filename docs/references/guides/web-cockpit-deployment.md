---
page_id: guide-web-cockpit-deployment
page_type: reference
title: "Web snapshot deployment adapters"
context: system
visibility: public_candidate
updated_at: 2026-12-29
stale_after_days: 90
source_refs:
  - plan-threejs-operational-dashboard-2026-07-01
---

# Web snapshot deployment adapters

The first supported path is local operation from a real checkout. Hosted
deployment is an adapter choice owned by each implementation.

## Runtime Contract

A consumer-supplied client can read `/wiki-cockpit.config.json` at runtime:

| Key | Meaning | Local default |
| --- | --- | --- |
| `api_base` | Operator API base URL. | `/api` |
| `snapshot_base` | Static snapshot base URL. Empty means try `${api_base}/snapshot`. | empty |
| `repo_label` | Display label for the deployed surface. | empty |
| `mode` | Runtime label shown in the UI. | `local_operator` |

The static build never needs repository write credentials. Any hosted writer
must still operate through proposal branches and Pull Requests.

For local operation, start `wiki web-server` and read
`http://127.0.0.1:8765/api/snapshot/manifest.json` to check the repository ID,
revision and versions before showing data. Use `--frontend /path/to/client`
to serve an independently built client. The [Desk](desk.md) has its own
service and needs neither an operator nor a separate build.

Static snapshots include operational JSON files such as `manifest.json`,
`operations.json`, `git.json`, `timeline.json`, `temporal_graph.json`,
`experience_packs.json` and `diff.json`. The experience-pack composition is a
mandatory integrity-covered payload, including when its pack and slot lists are
empty; invalid active pack state blocks the build instead of degrading to an
empty composition. Treat
`diff.json` as review evidence: public deployments should use synthetic/open
snapshots, while private implementations should keep real branch diffs behind
their private deployment boundary.

## Implementation Deploy Bundle

Each implementation should generate its own deploy inputs and review proof:

```sh
wiki web-deploy-bundle \
  --out data/derived/wiki/web-cockpit-deploy \
  --target vercel_static \
  --mode static \
  --snapshot-base /snapshot \
  --data-boundary synthetic_or_public \
  --clean
```

The command writes:

- `wiki-cockpit.config.json` with the runtime API/snapshot contract;
- `snapshot/*.json` from the deterministic web snapshot;
- `DEPLOYMENT.md` with the declared target, mode, data boundary and review
  checklist.

The output stays under `data/derived/` by default. Copy it into a host-specific
build only after reviewing the data boundary for that implementation.
The snapshot inside this deploy bundle is intentionally flat and offline. Do
not regenerate the directory while a web server is reading it; build a new
bundle elsewhere and let the host atomically switch releases. The live
Darwin/Linux revision-pointer protocol is for filesystem publication, while
Windows static builds use this flat host-owned activation path.

## Static review

A read-only client needs only a reviewed snapshot and its runtime configuration.
Keep private data behind its approved access boundary. Do not give a static
host repository credentials.

## Historical Cloud Run templates

The current operator accepts only loopback addresses. The old container
command asks for `0.0.0.0` and will be refused. These templates are design
references, not a working deployment. Any future adapter must define:

| Concern | Required decision |
| --- | --- |
| Repository checkout | Which repo/branch is mounted or cloned. |
| Identity | GitHub App or narrowly scoped token, never personal broad tokens. |
| Writes | Proposal branches only; no direct writes to the approved branch. |
| Secrets | Stored in Secret Manager, not in repo snapshots or static assets. |
| Data boundary | Private snapshots stay private; public deploys use synthetic/open data. |
| Audit | PR body records build command, runtime mode and data boundary. |

Recommended runtime config for a trusted operator adapter:

```json
{
  "api_base": "https://<cloud-run-service>/api",
  "snapshot_base": "",
  "repo_label": "<repo label>",
  "mode": "controlled_operator"
}
```

The historical example files are
[cloud-run.operator.Dockerfile](../templates/deploy/web-cockpit/cloud-run.operator.Dockerfile)
and
[cloud-run-service.template.yaml](../templates/deploy/web-cockpit/cloud-run-service.template.yaml).
They intentionally omit credentials; each implementation must supply identity
and access control outside the public kit.

The kit provides a local server. Each downstream deployment must provide
its own proof, credentials design and rollback plan.
