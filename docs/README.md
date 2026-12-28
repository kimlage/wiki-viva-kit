# Wiki Viva documentation

The documentation is organized around the current operating contract, not the
retired release-certification machinery.

## Start here

- [Upgrading to the next major version](references/guides/lean-core-upgrade.md) covers action history and retired commands.

- [Today](references/guides/today.md): what waits for the owner, from actions and one-line requests.
- [Refresh](references/guides/refresh.md): reading the sources again in one round, and when each one was last read.
- [Work](references/guides/work.md): what is happening, from the wiki, the proposals and the conversations of the agents.
- [Context operation](references/guides/context-operation.md): selection, packet, result and independent integration.
- [Desk](references/guides/desk.md): the list of the day as a local page, read-only by default.
- [Protected coordination](references/guides/context-coordination-protected.md): explicit host binding, current approved policy and local operator API.
- [Check of the whole wiki](references/guides/wiki-check.md): one command, what it covers and what it leaves out.
- [From a copy of the kit to the installed one](references/guides/drop-the-copy.md): two changes, what is left to write by hand and the way back.
- [The four generated pages](references/guides/generated-pages.md): kept in Git, or a short text with the command that shows them.
- [Bounded ingestion](references/guides/bounded-ingestion.md): approved source admission, local folder entry, independent Git selections and byte budgets.
- [Authorized dynamic collections](references/guides/context-dynamic-selection.md): bounded owner queries, canonical predicates and set invalidation.
- [Context impact and integration](references/guides/context-impact-integration.md): canonical requirements, selective review and read-only preflight.
- [Optional modular sections](references/guides/modular-template-sections.md).

- [Wiki Viva v8 downstream upgrade](references/guides/wiki-viva-v8-downstream-upgrade.md):
  B0 dry-run, C1 sync, C2 regeneration, explicit C3 and `kit.lock`.
- [Wiki templates](references/templates/wiki/README.md): canonical page types.
- [Source registry consumer policy](references/guides/source-registry-consumer-policy.md):
  exact source collections, nested selection and shared demo fixture ownership.
- [Experience packs](references/guides/experience-pack-authoring.md): complete visual and operational
  packages for use cases such as study, finance and team work.
- [Command reference](../memories/system/wiki/command-reference.md): deterministic
  CLI catalog.

## Upgrade artifacts

`references/upgrades/sync-manifest.yaml` is the canonical active portable sync
contract. The nested `wiki-viva-v8/sync-manifest.yaml` remains a compatibility
copy for explicit older commands; the CLI default always selects the canonical
contract. `upgrade-package.yaml` is frozen historical evidence from the
retired subject/lane/capsule design and must not be edited or used as a gate.

Downstream repositories keep their own `kit.lock`; private migration output,
screenshots, routes and data stay in the private consumer or ignored local
storage.

## Release documentation

- [Wiki Viva v9.6.0](references/releases/wiki-viva-v9.6.0.md): the desk as an app on the Mac, and the same projects in the list of the day and in the work.
- [Wiki Viva v9.5.0](references/releases/wiki-viva-v9.5.0.md): what waits for the person and what the agents are doing, and a button to read the sources again.
- [Wiki Viva v9.4.0](references/releases/wiki-viva-v9.4.0.md): what still needed the copy of the kit, and a command to list and change the actions.
- [Wiki Viva v9.3.0](references/releases/wiki-viva-v9.3.0.md): the installed command, one check for the whole wiki, the list of the day, and how to update or take the copy out.
- [Wiki Viva v9.2.4](references/releases/wiki-viva-v9.2.4.md): folders of documents left out of the contexts, and the changes since v9.2.3.
- [Wiki Viva v9.2.3](references/releases/wiki-viva-v9.2.3.md), [v9.2.2](references/releases/wiki-viva-v9.2.2.md) and [v9.2.1](references/releases/wiki-viva-v9.2.1.md): corrections of v9.2.0.
- [Wiki Viva v9.2.0](references/releases/wiki-viva-v9.2.0.md): contexts by folder and protected ingestion.
- [Wiki Viva v9.1.0](references/releases/wiki-viva-v9.1.0.md): the correction of the secrets in the output of the reader, and what came with it.
- [Wiki Viva v9.0.0](references/releases/wiki-viva-v9.0.0.md): major-version changes, isolated adoption and operational rollback.

- [Hermes integration withdrawal](references/releases/hermes-integration-withdrawal-2026-10-22.md): cancelled integration, preserved wiki features and selective downstream removal.

- [Wiki Viva v8.2.1](references/releases/wiki-viva-v8.2.1.md): valid source creation and append-only discovery/record freshness separation
- [Wiki Viva v8.2.0](references/releases/wiki-viva-v8.2.0.md): selectable English, Spanish and Portuguese output across the core, cockpit and experience packs
- [Wiki Viva v8.1.5](references/releases/wiki-viva-v8.1.5.md): strict generated-warning links and safe TODO-recipe promotion
- [Wiki Viva v8.1.4](references/releases/wiki-viva-v8.1.4.md): portable downstream sync and registry-authority corrections
- [Wiki Viva v8.1.3](references/releases/wiki-viva-v8.1.3.md): downstream-safe source-workspace documentation gate
- [Wiki Viva v8.1.2](references/releases/wiki-viva-v8.1.2.md): canonical standalone source-workspace routes and regression coverage
- [Wiki Viva v8.1.1](references/releases/wiki-viva-v8.1.1.md): source operations documentation and additive source-config migration fix
- [Wiki Viva v8.1.0](references/releases/wiki-viva-v8.1.md): consolidated v8
  runtime with the self-contained source operations workspace and portable
  downstream migration.
- [Wiki Viva v8 history](references/releases/wiki-viva-v8.md): historical v8
  release investigation and retired certification evidence.
- [Wiki Viva v6.10.1](references/releases/wiki-viva-v6.10.1.md),
  [v6.10.0](references/releases/wiki-viva-v6.10.0.md) and
  [v6.9.3](references/releases/wiki-viva-v6.9.3.md): preserved release notes
  from the source-operations work that preceded the consolidated v8.1 line.

Every release should have a tag, release notes and an **Upgrading** section that
states:

- the source tag/SHA;
- portable contract changes;
- required C2 generators;
- explicit consumer-owned C3 migrations;
- normal kit and consumer gates;
- compatibility or rollback notes.

The consumer PR is the reversible promotion boundary.

## Reading rule

Canonical knowledge lives in Markdown pages under the configured memory root.
Generated snapshots and indexes are read models, not replacement truth. All
public examples must be synthetic; access secrets are blocked everywhere.

## Per-PR gate

Run the commands in [AGENTS.md](../AGENTS.md), inspect the conceptual diff and
use an independently reviewed PR under that policy. Shared-core defects are reproduced here with synthetic
fixtures before downstream adoption.
