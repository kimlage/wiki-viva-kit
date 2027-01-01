# Wiki Viva Kit

Existing Personal Finance EN/PT-BR installations can explicitly adopt
[version 0.1.1](docs/references/guides/personal-finance-locale-upgrade.md)
through a content-preserving C3 upgrade to the current EN/ES/PT-BR contract.

Wiki Viva keeps a wiki in Markdown and Git. The [Desk](docs/references/guides/desk.md)
shows what needs a decision and what the agents are working on. Pages keep
the sources, changes and reasons behind each decision. The tools check structure,
links and privacy. An agent can read the sources and prepare a proposal without
an embedded model client.

Choose English, Spanish or Portuguese on the live Desk. Answer a question to record it in
the wiki, or [delegate the task](docs/references/guides/desk.md#delegate) to an agent in a draft
that already has its context. The [local reader](docs/references/guides/work.md#limit-the-local-reader)
can be limited to selected host projects.

Release and migration notes: [Wiki Viva v12.0.1](docs/references/releases/wiki-viva-v12.0.1.md).
Previous releases include [v12.0.0](docs/references/releases/wiki-viva-v12.0.0.md),
[v11.3.2](docs/references/releases/wiki-viva-v11.3.2.md),
[v11.3.1](docs/references/releases/wiki-viva-v11.3.1.md),
[v11.3.0](docs/references/releases/wiki-viva-v11.3.0.md),
[v11.2.0](docs/references/releases/wiki-viva-v11.2.0.md),
[v11.1.0](docs/references/releases/wiki-viva-v11.1.0.md),
[v11.0.0](docs/references/releases/wiki-viva-v11.0.0.md),
[v10.0.0](docs/references/releases/wiki-viva-v10.0.0.md),
[v9.6.0](docs/references/releases/wiki-viva-v9.6.0.md),
[v9.5.0](docs/references/releases/wiki-viva-v9.5.0.md),
[v9.4.0](docs/references/releases/wiki-viva-v9.4.0.md),
[v9.3.0](docs/references/releases/wiki-viva-v9.3.0.md) and
[v9.2.4](docs/references/releases/wiki-viva-v9.2.4.md). For new adoption, use the
reviewed v12.0.1 tag after publication and follow its migration notes. The
preserved v9.0.0 tag predates the reader/catalog secret-output correction.

```mermaid
flowchart LR
    Content["Markdown + authorized sources"] --> Reader["Local folder and source selection"]
    Reader --> Agent["Agent reads the request and records results"]
    Agent --> Proposal["Proposal + independent review"]
    Content --> Desk["Decisions and work by project"]
```

## Try the Desk

From a clone with the [Python dependencies](#quickstart) installed:

```sh
python3 scripts/wiki_desk.py --data apps/wiki-desk/example/today.json \
  --work apps/wiki-desk/example/work.json --refresh apps/wiki-desk/example/refresh.json
```

Open `http://127.0.0.1:8766/`. This example uses invented data and needs no account.
The former [city and demo](https://github.com/kimlage/wiki-viva-kit/blob/e7a86074a9b6b7ad7adac775fa3b3ec4add6da57/apps/wiki-cockpit/README.md)
remain in the project history.

## What the kit provides

- deterministic source manifests, extraction, chunking and local search;
- secret detection everywhere and PII checks at public boundaries;
- delegated LLM context packages with auditable consolidation;
- local Git reads with explicit paths and independent review of proposals;
- source recipes, inventory, refresh status and evidence of each read;
- typed relations, temporal events and multiple timeline projections;
- a local Desk and an optional operator API for other clients;
- declarative experience packs with synthetic conformance fixtures;
- per-PR gates, operational compilation and Git-native review history.

## Install

`wiki` is one command for all the wikis of a computer. In each one it runs the version of
the kit that this wiki names in its `wiki.lock`. In a repository with a copy of the kit,
such as this one, it runs the code of that repository, even when there is a `wiki.lock`.
So use it only in a repository that you trust.

[uv](https://docs.astral.sh/uv/) installs it, with a Python and the libraries that the kit
needs. It also needs Git, and `pdftotext` of poppler to read a PDF:

```sh
uv tool install --managed-python --compile-bytecode \
  "wiki-viva @ https://github.com/kimlage/wiki-viva-kit/archive/refs/tags/v12.0.1.tar.gz"
```

The command is the same since v9.3.0, the first version that has it, so nobody has to install
it again. If the [published versions](https://github.com/kimlage/wiki-viva-kit/tags) do not
have v12.0.1 yet, put v12.0.0 in its place. Always write the whole address: the kit is not in
PyPI, where anybody can take the name `wiki-viva`.

```sh
wiki use     # in a wiki without a copy of the kit: write the newest version in wiki.lock
wiki check   # check the wiki; the copies up to v9.2.4 do not have this command
wiki help    # all the commands
```

A wiki that has a copy of the kit can
[take it out](docs/references/guides/drop-the-copy.md) and run the installed one.

`wiki-viva` is a second name of the same command. The first use of a version on a computer
downloads it, so it needs the network. To publish files to Drive, install
`wiki-viva[drive] @ …`. When a library of the kit is missing, repeat the installation with
`--reinstall`; without this option uv answers that the command is already installed. A
library that only your wiki uses does not come with `wiki`.

`uv tool uninstall wiki-viva` takes the command out, and `python3 scripts/wiki_check.py`
goes on working in a repository with a copy. The page of the commands says
[what the command does](scripts/README.md#the-installed-command), and with which exit codes.

### Another program called `wiki`

Other programs have this name too.

- **It is in the folder where uv installs**, which is `~/.local/bin` if nobody changed it.
  The installation stops with `Executable already exists: wiki`, and leaves neither of the
  two names. Take the other program out and install again, or add `--force`, which writes
  over it. To keep both, put `UV_TOOL_BIN_DIR=<another folder>` before the command, with a
  folder that is in your `PATH`.
- **It is in another folder**, as the ones of npm and Homebrew. uv installs without a
  warning, and `wiki` is the program of the folder that comes first in your `PATH`. To know
  which one it is, run `wiki version` in a wiki. The one of this kit answers with three
  lines, `wiki`, `version` and `kit`, or with one that starts with `wiki:` and says what is
  missing. If it is another program, use `wiki-viva`, or put `~/.local/bin` first in your
  `PATH`. From v9.3.0, the first line of `wiki check` also ends with the program that
  answered, as in `answered by ~/.local/bin/wiki`.

## Quickstart

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 scripts/wiki_check.py
python3 scripts/wiki_web_snapshot.py --check-contract
```

Edit `wiki.config.yaml` to define the repository id, owner label, root entity,
memory root, contexts and privacy boundary. See [docs/README.md](docs/README.md)
and the [Wiki Viva skill](.skills/wiki-viva/SKILL.md).

Code, comments and official documentation stay in English. Generated pages,
experience-pack presentation and the Desk are selectable with
`language: en`, `language: es` or `language: pt`, so downstream projects can
localize output without forking the core.

## Operating data sources

Use `wiki refresh status` to see when each source was last read, or open
the Sources view in the [Desk](docs/references/guides/refresh.md). To inspect
or configure a source with your own client, see the
[local operator](docs/references/guides/local-operator.md).

Every source declares both its update scope (`item`, `collection`, `account`,
`endpoint` or `repository`) and lifecycle (`one_shot`, `on_demand`,
`event_driven` or `recurring`). Only recurring sources can become overdue merely
because time passed. Updating a collection means checking its complete declared
scope for new, changed, enriched, removed or inaccessible records; selecting a
record never silently narrows that scope to one file.

The operator never stores credentials in Git. It accepts only reviewed source
fields, checks local authorization and connector capabilities, previews the
exact deterministic change, and fails closed if the recipe changed before
confirmation. Registration, deterministic collection, ingestion evidence and
sync receipts remain distinct, so an existing ingested source is not falsely
shown as “never synchronized”.

Detailed operating and configuration contract:
[source refresh and recipe guide](docs/references/guides/source-refresh-cadence.md).

## Downstream upgrading

The previous subject/lane/capsule/attestation machine is retired. Its final
`upgrade-package.yaml` is frozen as historical documentation; it is not a
current gate.

For the major-version change, first read the [v9 migration and rollback notes](docs/references/releases/wiki-viva-v9.0.0.md). Use an isolated consumer checkout and review removals before applying C1; a running loader must be retired or repointed before a served root is changed.

The supported flow is a single consumer PR:

```sh
# B0: readable and mutation-free
python3 /path/to/wiki-viva-kit/scripts/wiki_sync_from_kit.py \
  --kit /path/to/wiki-viva-kit --consumer /path/to/consumer --dry-run

# C1 + C2; add one or more explicit consumer-owned C3 commands when required
python3 /path/to/wiki-viva-kit/scripts/wiki_sync_from_kit.py \
  --kit /path/to/wiki-viva-kit --consumer /path/to/consumer \
  --c3-command "python3 scripts/consumer_migration.py"
```

The command is idempotent, copies only Git-tracked kit-owned paths, regenerates
declared derived artifacts and writes `kit.lock`. It never copies consumer
memory or configuration and never invents C3 domain changes. The PR itself is
the reversible boundary. Run the kit's normal CI, the consumer's own gates and
follow the consumer's own PR review policy before promotion.

Full instructions: [downstream upgrade runbook](docs/references/guides/wiki-viva-v8-downstream-upgrade.md).

### Retired Hermes integration

The Hermes plugin and connection-control project has been withdrawn. The wiki
continues to provide its source catalogue, configuration, ingestion, canonical
actions and local operator API. No native account, executor or
conversation binding is required by these wiki features.

See the [withdrawal and upgrade note](docs/references/releases/hermes-integration-withdrawal-2026-10-22.md)
for the preserved source cut, selective removal and separate installed-plugin boundary.

## Release policy

A kit release consists of:

1. a Git tag;
2. release notes describing product and contract changes;
3. an **Upgrading** section with required consumer migrations;
4. green normal CI covering the audits, Python suite, Desk browser tests, local operator, installed command and Windows checks;
5. a PR independently reviewed under [AGENTS.md](AGENTS.md).

During release preparation, set `wiki_core.__version__` to the release version
and update the primary release-notes link and the address in [Install](#install) in the
same reviewed change.
Between releases it identifies the latest declared release, not the exact
source revision or a promise that the checkout is identical to that tag. Use
the full Git SHA for adoption and verification. Published tags are historical;
this policy does not rewrite their contents. Pack versions and consumer locks
have their own contracts and are not changed merely by a kit release.

No capsule, receipt or exact-matrix rite is required.

From the approved commit, run `python3 tools/release.py vX.Y.Z`. It checks the
latest `wiki.yml` push run for that exact commit on `main`. With publication
authorized, repeat with `--publish` to check again and create the tag and
GitHub release together. The command refuses an existing tag and checks the
published tag against the commit. If publication is interrupted, inspect the
remote tag and release before retrying.

## Privacy

Personal data belongs in private consumer wikis and needs no warning there.
Public pages/exports must remain public-safe. Access secrets—tokens, passwords,
private keys, cookies and equivalent credentials—are blocked everywhere.

## Repository layout

| Path | Purpose |
| --- | --- |
| `wiki_core/` | Deterministic core and contracts |
| `scripts/` | `wiki_*` command-line operations |
| `wiki_launcher.py` | The installed command `wiki`; `wiki.program-files.txt` lists what it takes of a version |
| `tools/drop_copy.py` | Takes the copy of the kit out of a wiki; it is not a part of the version that a wiki runs |
| `tests/browser/` | Desk browser tests with synthetic examples |
| `apps/wiki-desk/` | Local page for the list of the day, read-only by default |
| `memories/` | Public synthetic canonical wiki |
| `docs/` | Guides, templates and references |
| `packs/` | Declarative experience packs |
| `.skills/` | Portable agent playbooks |

## Normal gates

```sh
python3 scripts/wiki_check.py --public-export
python3 -m pytest tests/
npm --prefix tests/browser ci
(cd tests/browser && npx playwright install chromium firefox webkit)
npm --prefix tests/browser test
```

Core changes should use public synthetic fixtures first. Private repositories
are downstream QA, never the source of public examples.

## License

See [LICENSE](LICENSE) and [CONTRIBUTING.md](CONTRIBUTING.md).
