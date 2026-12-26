# One check for the whole wiki

```sh
wiki check            # the whole wiki
wiki check --changed  # what changed since the main branch
```

`wiki check` runs in one go what used to take
a dozen commands. It opens each page once, writes nothing and prints one line for
each problem, together by file, in the `language` of `wiki.config.yaml`. Only the words
of the YAML reader and of the operating system stay in English, and the whole answer
does when that file cannot be read:

```text
Wiki: ~/wikis/garden, branch wiki/new-beds, kit 9.5.0.

memories/garden/beds.md:24 · the link leads to a file that does not exist: `seeds.md` · correct the path, or take the link out
```

The first line says which folder was read, on which branch and with which version of
the kit, because two worktrees of one wiki give answers that look the same. Outside a
branch it has the short name of the commit, and without Git a `-`. When the code of the
kit is in another folder, a second line says where. `~` is the folder of the person, so
that an answer copied to a pull request does not have a name in it. When the answer comes from
the [installed command](../../../scripts/README.md#the-installed-command), the line ends with
the program, as in `answered by ~/.local/bin/wiki`, because other programs are called `wiki`
too. `--json` has the same in `root`, `branch`, `kit`, `kit_version` and `command`, with the
folders written in full.

The end says how many pages are past their review date, if there are any, with the
command that lists them. That refuses nothing. It also says how many pages were read, how
long it took and what was not checked. The command fails when there is a problem, and
also when a check stopped before the end: then there may be more problems than the ones
listed.

Called from inside another wiki, the command answers about neither of the two: it stops
with the exit code 125. The page of the commands says
[which wiki a command works on](../../../scripts/README.md#which-wiki-a-command-works-on).

`actions`, `sources`, `repetition`, `mentions`, `log` and `impact` compare the change
with the commit where it left the main branch, which has to be called `main`, here or
in `origin`. A copy may not have that commit: `git clone --depth` leaves the history
out, and `--single-branch` leaves the main branch out. Nobody can then say what
changed, so these checks stop, every page is judged, the command fails and the answer
has the `git fetch` that brings what is missing. In an automated check, ask for the
whole history from the start, such as `fetch-depth: 0` in `actions/checkout`. `links`,
`references` and `events` need that commit only when an
[old entry](#old-entries-stay-as-they-were-written) cites what is gone.

A wiki that was just created with `git init` has nothing before it. Until there is a
commit in a branch called `main`, the same checks have nothing to compare, and that
alone does not make the command fail: the end of the answer names them, and all the
others run. `git branch -m main` gives the name to a first branch that has another one.

In a wiki below the top of a larger repository, `actions` and `sources` cannot read the
older pages. They stop, and the command fails; the others work.

| Option | What it does |
| --- | --- |
| `--changed` | The checks that judge a page by itself look only at what the change touches. The ones that need the whole wiki, such as links, references and repeated text, still see every page. After a change of the configuration or of the page types, or when nothing says what changed, every page is judged. |
| `--public-export` | For what is about to be published: personal data is a problem in any page. An ordinary change of a private wiki does not need it. |
| `--json` | The same answer for another tool. `detail` has the exact message of the command that found the problem, and `code` does not change with the language. `old_entries` lists the [old entries](#old-entries-stay-as-they-were-written) that cite what is gone, and `past_review` has the number of pages past their review date, or `null` when it was not possible to count them, and then «Not checked» says so. |

In a wiki with 500 pages or more, the checks that take longest run in one or two copies
of the process while the others go on, if the computer has processors for that. The
answer is the same. The copies take memory while they run: in a wiki of some thousands
of pages, 500 to 600 MB for the two, beside about 200 MB of the first process. If only
that one is killed, they finish their part, find nobody to answer and end. Where a
process cannot be copied, as on Windows, one check runs after the other and the command
takes longer.

## What it checks

`check.run` in `wiki.config.yaml` is the list of what runs. It takes the names of
this table or a whole group:

```yaml
check:
  run: [wiki]
```

Some keys of the audit still decide if a check of the list has something to do. The
end of the answer names the ones that leave something off:

| Key | What it leaves off |
| --- | --- |
| `audit.forbid_access_secrets: false` | All of `secrets` |
| `audit.page_type_registry_check` | In `fields`, what each type of page requires. A type without its template is a problem with the key off too. |
| `audit.perspective_coverage_check` | In `sources` and `events`, the perspectives that a reading has to cover |
| `audit.impact_closure_check` | In `events`, if the pages that an event has to change were changed |
| `llm.required_context_pass: false` | In `events`, a source with a part that nobody read |
| `audit.mention_links_on_changed`, unless it is `error` | All of `mentions` |
| `audit.wiki_text_storage` | All of `storage` |
| `approval.require_log_update: false` | All of `log` |
| `audit.freshness_budget` | All of `freshness` |
| `audit.impact_check` | All of `impact`, unless `audit.information_impact` is `use_scoped` |

`orphans` needs no other key: it runs when it is in the list, also with
`audit.orphan_check` and `audit.reachability_check` off, as `wiki page-graph
--check` does.

| Group | Name | What it looks for |
| --- | --- | --- |
| `wiki` | `secrets` | A password or an access key in a text file. Runs whatever the list says. |
| `wiki` | `personal_data` | Personal data in a page that others can see, and a page opened to others without what that requires. Runs whatever the list says. |
| `wiki` | `fields` | A header that cannot be read, a missing field, a wrong type or date, and a type of page with no template in the wiki or in the kit |
| `wiki` | `links` | A link that leads nowhere, a link to a section that its page does not have, or a path that nobody can click |
| `wiki` | `references` | A field that names a page that does not exist or is of the wrong kind, and two pages with one identity |
| `wiki` | `orphans` | A page that no other page leads to |
| `wiki` | `actions` | A state that does not match its fields, and a change without its receipt |
| `wiki` | `sources` | A source whose state changed by hand |
| `wiki` | `events` | What was read from a source and did not reach a page of the wiki |
| `wiki` | `repetition` | A paragraph that the change leaves in three pages or more |
| `wiki` | `quality` | The counters that `audit.quality_max_*` limits, by page |
| `wiki` | `mentions` | The name of an entity without a link, in the pages that changed. One link to its page, anywhere in the text, is enough |
| `wiki` | `storage` | A file that is not text inside a wiki that only keeps text |
| `wiki` | `kit_copy` | In a wiki that runs the [installed kit](drop-the-copy.md): a file in the path of a file of the kit. A type, a template, `pyproject.toml` or `scripts/README.md` is a problem only when it is the same as the one of the kit. What the program reads only in the wiki is not one: `packs/`, `.skills/` and `LICENSE`. |
| `wiki` | `log` | A change that the log of the wiki does not tell |
| `wiki` | `freshness` | More old pages than `audit.freshness_budget` accepts. With `freshness_scope: impact` the age of a page is part of `impact`. |
| `wiki` | `input_stage`, `operation_page`, `operational_pass`, `source_registry` | A generated page that is not the current one |
| `kit` | `commands` | A command of the wiki itself that its command reference does not list, or one listed there that does not exist |
| `kit` | `prompts` | An instruction for the model that changed without its checksum |
| `kit` | `methodology` | A page that the method requires, or a template that neither the wiki nor the kit has |
| none | `impact` | Who uses what changed and was not reviewed. Only runs when its name is in the list. |

`secrets` reads the files that end in `.md`, `.py`, `.yaml`, `.yml`, `.json`, `.txt`,
`.csv`, `.toml`, `.ini`, `.cfg` or `.sh`. A new file is read before `git add`, unless
`.gitignore` leaves it out. No other file is read: not `.env`, not `.pem`, not the code
of a page in `.js`, `.ts` or `.html`. It also leaves out the folders `tests/` and
`wiki_core/detectors/`, which have invented keys as examples.

`references` does not read every field in the same way:

- `related_pages`, `source_refs`, `moc_parent`, `consolidated_into`, `collection_refs`,
  `participants`, `previous_refs`, `proposal_ids`, and in an action also `blocked_by`,
  `owner_ref` and the evidence, always have to name a page of the memory.
  `wiki audit` accepts more in a wiki without impact freshness: also a file or
  folder of the repository, an address and a local cache.
- In the folders of the ontology, such as `claims`, `sources` or `decisions`, the
  fields `owner`, `roles`, `responsibilities`, `related_holons`, `claims`, `decisions`,
  `actions`, `supersedes`, `superseded_by` and `conflicts_with` have to name the
  identity of a page of the right kind, and `evidence_refs` a path that exists.
- In every other page those fields, and everywhere `config_ref`, `assignments` and
  `backlinks_expected`, also take a person, a code, an address or a sentence. Only a
  value written as the path of a page of the memory, such as
  `memories/projects/greenhouse.md`, is a problem when the page does not exist. A name
  such as `decision-greenhouse` is not looked up there.

`links` names a section as GitHub does: the words of the heading in small letters, without
punctuation, with a dash for each space, and `-1`, `-2` after a heading that came before. An
`id` or `name` in a tag is a section too. A heading with more than words, such as a code, a tag,
a link, an image or an emoji, is compared only by its letters and numbers. A link to a line, such
as `#L12`, and a link written in a code or in a comment are not looked up.
The answer names the section of that page with the most similar name. The log, the ingestion
events and the pages of a day, of type `journal_entry` or `meeting`, keep the sections they
named, as they keep the rest of what they say.

All checks read the files as they are in the folder. What `git add` took from an
older version of a file is not read.

## Old entries stay as they were written

The log of the wiki and the ingestion events only grow: each entry says what was true
on its day. When a change deletes or moves a file, an old entry that cites it is not a
problem, and nobody has to rewrite the entry or keep a dead file. The end of the answer
counts these citations, and `--json` lists them in `old_entries`, with the page, the
line, or the field of the header, and what is cited:

```text
No problem found.
3 citation(s) in old entries of the log or of the ingestion events no longer match the files. They are not problems: an old entry stays as it was written. `wiki check --json` lists them in `old_entries`.
```

- An old entry is a line that the page already had, word for word, in the commit where
  the change left the main branch. It may have another number now, or the line end of
  another system. In the header of an event, it is a value that the field already had.
- The header of the log is not an entry. It says today's parent and related pages, so a
  page that it names and is gone is a problem, as in any other page.
- What the change writes is judged as in any other page: a new entry, an old line with
  one word changed, an old line repeated, a new value in the header.
- The pages that only grow are the log of the wiki and the pages of the type
  `system_log` or `ingestion_event` in the memory. The list of the events in their folder
  is not one of them, and neither is a template or a page that this change turned into
  one by its type. An entry that moves to another page, as when an event is archived, is
  new in that page.
- It is about what other files do to the entry: a link or a field of the header that
  names a file that is gone, and a path in plain text, which asks for a link once the
  file exists. In `impact`, a link of an old entry does not ask for a review of what it
  cites, as if it had the label `review_record`. Everything else, such as a password or
  a header that cannot be read, is a problem in any entry. So are, in the header of an
  event, a case in `relation_cases` and a member of a `collection` that are gone.

When nobody can say which entries are old, because the copy does not have the commit to
compare with, the check that found the citation stops and the command fails. It does
not ask to rewrite an entry, and it does not take a new mistake for an old one either.
In a wiki that was just created, every entry is new, and the end of the answer names
the check.

A partial clone, such as one made with `--filter=blob:none`, may have that commit and not
the text that the page had there. When Git cannot bring that text, the check stops too,
and says which page it could not read. The next checks would need the same, so they do not
run, and the end of the answer names them. Use a complete clone.

An ingestion event has no date of review either, and neither has a page of the type
`system_log`, unless it is the log where the wiki writes now. Nobody could review what may
not be edited. Whatever the number in their `stale_after_days`, they are not in the number of
pages past their review date, in the warnings of old pages of `wiki audit` or in
`audit.freshness_budget`. A date or a number that cannot be read is still reported, as in any
page.

`wiki audit` counts the old entries in a warning, and `--list-stale-gaps` lists them.
In a copy without the common commit, and in such a partial clone, it stops in the same
way; without any main branch it takes every entry for a new one and says so.

## What it does not check

- If what is written is true. No page is compared with its source, and no address
  outside the wiki is opened.
- What only deserves a warning. `wiki audit` lists it. Of the pages past their review date,
  the end of the answer has the number.
- If the contents of a generated page are the ones of now, where the wiki keeps a
  [short text](generated-pages.md) in it.
- Who uses what changed, and the record of those reviews, unless `impact` is in
  the list. It asked for a review of what did not change.
- If the lists of what waits for the owner can be read, and if an answer of the owner
  is gone. `wiki today --check` says it, and which line is wrong.
  The [Today guide](today.md) has the format.
- What works on one item at a time or on the kit itself: `wiki pack validate`,
  `wiki okf-check`, `wiki_build_demo.py --check`, `wiki integral-map --check`,
  `wiki web-snapshot --check-contract` and the results of a deep read that are
  kept in a protected cache.

## The older commands

They still work. For each row, a [test](https://github.com/kimlage/wiki-viva-kit/blob/main/tests/test_wiki_check.py) plants
the mistake in a synthetic wiki, and both have to refuse it.

| Older command | Name here |
| --- | --- |
| `wiki audit --check` | Every name except `input_stage`, `operational_pass`, `source_registry`, `quality`, `methodology` and `kit_copy`, which no older command has |
| `wiki audit --public-export --check` | The same, with `--public-export` |
| `wiki action-queue --check` | `actions` |
| `wiki consolidate --check`, `wiki ingestion-closure-report --check` | `events` |
| `wiki page-graph --check` | `orphans` and `references` |
| `wiki semantic-inventory --check` | `references`, and `events` for an event that does not cite the page of its source |
| `wiki quality-report --check` | `quality` |
| `wiki input-stage --check` | `input_stage` |
| `wiki operation-compile --check` | `operation_page` |
| `wiki operational-pass --check` | `operational_pass` |
| `wiki source-registry --check` | `source_registry` |
| `wiki check-methodology-coverage --check` | `methodology` |

Three differences are on purpose:

- `wiki page-graph` also calls orphans the instruction files of a folder
  (`AGENTS.md`, `CLAUDE.md`). They are not pages, and here they are not a problem.
- `wiki semantic-inventory` also compares the wiki with the snapshot of the
  cockpit. That is a test of the kit, and it stays there. So only that command says
  when the cockpit does not show a declaration as the page has it, such as an event
  outside the folder of the events; a date of the event that is not a date, as in
  `occurred_at`; a list in `owner_ref` or `moc_parent`; a page in its own collection; one
  page in `previous_ref` and only others in `previous_refs`; and a relation that a
  collection and its member both declare. Where `wiki.page-types.yaml` gives the folder of
  the page or the type of the field, `fields` may find the first three too.
- `wiki semantic-inventory` has nothing to compare the wiki with, so it also refuses the
  header of an old event that names a page that is gone. Here it is an
  [old entry](#old-entries-stay-as-they-were-written).
