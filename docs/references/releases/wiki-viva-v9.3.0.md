# Wiki Viva v9.3.0

A wiki no longer needs a copy of the kit. The command `wiki` is installed once on a
computer, and in each wiki it runs the version that this wiki names. One command checks the
whole wiki, and two show what waits for its owner. A wiki that keeps its copy goes on as
before, and takes this version with the sync.

This page has the main changes, the ones that have no line in the
[changelog](../../../CHANGELOG.md#930), and the [steps for a wiki](#upgrading).

## One command, installed once

- `wiki check` runs `wiki_check.py`, and every other command has a name in the same way.
  `wiki help` lists them. See [Install](../../../README.md#install).
- `wiki.lock` has the version and its commit, and `wiki use` writes it. A new version is then
  a change of two lines. The first use of a version on a computer downloads it.
- In a repository with a copy of the kit, `wiki` runs the copy. The file
  `scripts/wiki_check.py` and the others still work there.
- A command that does not know which wiki it is for stops with the exit code 125. It used to
  answer about the wiki that its file is in. See
  [Which wiki a command works on](../../../scripts/README.md#which-wiki-a-command-works-on).
- The skills, the guides and the generated pages call the commands by their names.

## One check for the whole wiki

- `wiki check` runs in one go what took a dozen commands. For each problem it says the page,
  the line, what is wrong and how to correct it, in the language of the wiki. The older
  commands still work. See the [guide](../guides/wiki-check.md).
- An old entry of the log, or of an ingestion event, may cite a file that is gone. Nobody has
  to rewrite the entry or keep the file.
- A check that compares the change with the main branch stops when it cannot, and says what is
  missing. It used to find nothing.

## What waits for the owner

- `wiki today` lists it, with what is due first, from the actions and from the pages of
  requests. See [Today](../guides/today.md).
- `wiki desk` shows the same list on a page of this computer. The page only copies an answer,
  until the wiki turns on `today.answers`. See [Desk](../guides/desk.md).

## Fewer files to keep

- One page may hold [a source and its rules](../guides/default-open-source-process.md#rules-of-a-source).
- Each of the four generated pages may be a [short text](../guides/generated-pages.md), with
  the command that shows the contents now.
- The types of page and the templates come
  [from the kit that runs](../guides/template-authoring.md#where-a-type-and-its-template-are-read-from)
  when the wiki does not have them.

## Other changes since v9.2.4

These have no line of their own in the changelog.

- **The list of the pending actions** comes from the pages of the actions, with
  `wiki action-queue`. Nobody writes it in a page any more, so two changes of different
  actions do not conflict there. See the [action queue](../guides/derived-action-queue.md).
- **The audit refuses more.** A header that is not valid, or that does not start and end with
  a line that has only `---`, except in a file of the copy of the kit that the wiki did not
  change. A date in `updated_at` more than one day ahead. A paragraph that the change leaves
  in three pages or more. When one check stops, it says which one and why, and the others
  still run.
- **The search for secrets finds more.** Codes of invitation, of verification, of one use and
  of pairing, and the links that have them. The keys of a password hash configuration. A
  password that is the answer to the question before it in a transcript. It does not find
  every secret.
- **A finished action may leave the wiki** when the main branch already has it as `done` or
  `cancelled`. An action cannot be cancelled and deleted in the same change.
- **Two keys of the configuration.** With `approval.require_log_update: false` the audit does
  not ask for the log. `audit.legacy_docs_prefixes` lists the old folders of documents that
  the audit refuses, for a wiki that has pages of today in one of them.
- **Three optional helps for a team of agents.** `wiki pre-push` checks what is about to be
  pushed; the hook that it installs is, for now, only for a wiki with the copy.
  `wiki session-hook` tells an agent what is pending in the repository.
  `wiki integration-check` says what each pull request waits for, and only reads. See
  [Pre-push](../guides/pre-push.md) and [Coordinators](../guides/context-coordinators.md).
- **Rules for that team**, in the same guide of the coordinators: who integrates, one writer
  for each action, when a review still counts after a rebase, and what is deleted after the
  merge.
- **Contexts.** `file[docs/item.md]` in a `read` list is that file, and never what is in a
  folder with its name. An older kit refuses this form.
- **Ingestion.** A local file that changes before it is recorded is refused, and so is a
  request that does not match its source. A pending request for a folder is closed when a
  newer reading of the same folder and source is integrated.
- **`wiki new --moc-parent`** says the parent page when the page is created.
- **The sync** lists, with `--inspect-drift`, the files of the kit that the wiki changed. It
  does not write over a file that appears while it works.
- **The cockpit** filters the sources by what needs attention, and no longer says that a
  source was read in full when it only listed the records.
- **A new wiki** does not copy the tests of the kit. There is
  [one test to start with](../../../.skills/wiki-viva/reference/setup.md#minimum-consumer-owned-tests),
  which compares the copy with `kit.lock`.

## Upgrading

Use the reviewed `v9.3.0` tag after publication. A wiki with a copy of the kit has two ways.
Both start on a new branch of the wiki, with every change in a commit.

### Keep the copy, and take this version with the sync

One pull request.

1. Look at the plan. It changes nothing:

   ```sh
   git -C ~/wiki-viva-kit fetch --tags
   git -C ~/wiki-viva-kit switch --detach v9.3.0
   python3 ~/wiki-viva-kit/scripts/wiki_sync_from_kit.py \
     --kit ~/wiki-viva-kit --consumer ~/wikis/garden --dry-run
   ```

2. Bring the files, and write the generated pages again. They had the commands by their paths,
   and the check refuses them until then. Leave out the command of a page that this wiki does
   not have, or that it keeps as a short text:

   ```sh
   python3 ~/wiki-viva-kit/scripts/wiki_sync_from_kit.py \
     --kit ~/wiki-viva-kit --consumer ~/wikis/garden \
     --c3-command "python3 scripts/wiki_input_stage.py --write" \
     --c3-command "python3 scripts/wiki_source_registry.py --write" \
     --c3-command "python3 scripts/wiki_operation_compile.py --write" \
     --c3-command "python3 scripts/wiki_operational_pass.py --write"
   ```

3. Put in the `AGENTS.md` of the wiki the line that the
   [changelog](../../../CHANGELOG.md#930) has for it. It says how to run `wiki check` where
   `wiki` is not installed.
4. Do what is [in both ways](#in-both-ways).

The [runbook of the sync](../guides/wiki-viva-v8-downstream-upgrade.md) has the rest, such as
what to do when the wiki changed a file of the kit.

### Take the copy out, and run the installed kit

Two pull requests: one for the pages, and one that only deletes. The copy may be of an older
version, so nobody has to sync first. The tool stops when the wiki changed a file of the kit.

1. [Install `wiki`](../../../README.md#install) on each computer that works on this wiki, and
   where its automated checks run. In the first of the two pull requests they also need a
   clone of the kit on v9.3.0 and `WIKI_KIT`, because the copy is still there and would run.
   The audit of a copy from before v9.3.0 refuses that pull request, and the guide says why.
2. In the second of the two pull requests, after the removal, write `context_deep_read: v6`
   in `llm.prompt_versions`, also when another version or none is there. With none,
   `wiki ingest` uses version 4. Versions 4 and 5 call the commands by the path that they
   have in a copy, and a copy from before v9.3.0 does not have version 6.
3. Follow [From a copy of the kit to the installed one](../guides/drop-the-copy.md). What is
   [in both ways](#in-both-ways) goes in the first of the two pull requests.

From then on `wiki use` changes the version, and there is no sync. The guide has the way back.

A wiki without a copy starts with `wiki use v9.3.0`, and with the same `context_deep_read: v6`.

### In both ways

Run `wiki check`, or `python3 scripts/wiki_check.py`, and correct what it names. What is most
likely to come up:

1. **The log of the wiki.** Pages of the memory changed, so write a line in it that says why.
2. **The page with the list of the pending actions**, which is `pending.md` in the folder of
   the actions if nobody changed its name. Put
   [the exact short text](../guides/derived-action-queue.md) in its place, with the few fields
   that the header may have. A page that still has the list is refused. If ingestion events
   name it in `consolidated_into`, keep what it said in another page, as the guide says.
3. **What the audit and the search for secrets did not see before**, in the list
   [above](#other-changes-since-v924). Take a secret out of the page and change it where it is
   used: it is in the history of Git too.
4. **A type of page without its template.** Name one that exists, or write `template: none`
   and the reason.
5. **Automated checks that copy only the last commit.** Ask for the whole history, such as
   `fetch-depth: 0` in `actions/checkout`.
6. **Wikis with the same `repo_id`.** Give each one its own: that is how a command knows that
   it was called from another wiki.
7. **Readings of a folder that `wiki coordination` prepared and that were not recorded.** Ask
   for them again when the configuration names no version of `context_deep_read`: for these
   it is now 6.
8. **A `config_ref` that names another source.** It was ignored, and is now followed.

To use the list of the day, add [its section and its fields](../guides/today.md#adopting-it).
Nothing else is on until the wiki asks for it: the answers on the desk, the hooks, the short
texts and one page for each source.

The changelog has more about the items 4 to 8. Merge under the rules of the wiki, after its
own gates. Until then the pull request can be closed, and after that `git revert` undoes it.
