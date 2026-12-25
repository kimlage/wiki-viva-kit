# From a copy of the kit to the installed one

A wiki may carry a copy of the kit, or name in `wiki.lock` the version that the
[installed command](../../../scripts/README.md#the-installed-command) runs. This page is
for a wiki that has the copy and wants the second way: a new version is then a change of
two lines, and the repository has only what is of the wiki.

[tools/drop_copy.py](https://github.com/kimlage/wiki-viva-kit/blob/main/tools/drop_copy.py)
does it in two changes, each one with its own pull request. It writes no commit, shows only
the plan until `--write`, and never touches a wiki on its main branch, with something that is
not in a commit, or with a file that Git was told not to look at.

## Before

Install [the command](https://github.com/kimlage/wiki-viva-kit#install), and clone the kit
with its whole history: that is how the tool knows which files are copies. Do not use
`--depth`.

```sh
git clone https://github.com/kimlage/wiki-viva-kit ~/wiki-viva-kit
git -C ~/wikis/garden switch -c without-the-copy
```

The tool needs a Python with the libraries in `requirements.txt` of the clone. The copy does
not have to be the newest one, but nobody may have changed it: the tool stops when a file of
the kit is different in the wiki, and says which one.

## 1. The pages

```sh
python3 ~/wiki-viva-kit/tools/drop_copy.py --wiki ~/wikis/garden --texts          # the plan
python3 ~/wiki-viva-kit/tools/drop_copy.py --wiki ~/wikis/garden --texts --write
```

It writes `wiki.lock`, with the newest version or the one in `--version`, and changes this in
the pages that stay:

| Before | After |
| --- | --- |
| A link to `scripts/wiki_check.py`, or to the file of another command | `wiki check` |
| A link to another file of the kit | Its address on GitHub, with the commit that has that same text |
| A link to `kit.lock` | The same words, with a link to `wiki.lock` |
| `python3 scripts/wiki_check.py --json` | `wiki check --json` |

The words of a link to `kit.lock` stay, because what the page says of it may not be true of
`wiki.lock`: where that reads strange, in a page of today, write it again by hand.

A call stays as it is after a change of folder, such as `cd`, in the same line or in the same
block of code between fences, or when the wiki has another file with that name, because the
page may mean another one. The tool does not see a `cd` in any other place: look at the calls
that come after one.

**Look in the plan for a page that tells what was done on a day**, such as the commands that
passed in a review of November: `wiki check` may not have existed on that day. Name each one
with `--as-written`, in the plan and with `--write`. In these pages the calls stay as they
are, and only the links that would lead nowhere change, with the same words. In the folder of
the wiki a pattern names many:

```sh
python3 ~/wiki-viva-kit/tools/drop_copy.py --wiki . --texts --as-written memories/reviews/2026-11-*.md
```

The log and the ingestion events need no name: the tool knows them.

Commit it alone, so that whoever reviews can run the tool on the same commit and compare the
Git tree. What the tool finds and does not change comes out in two lists, with the file and
the line, and the plan ends with how many lines they have.

**What holds the removal** would lead nowhere without the copy. Write it by hand, in another
commit:

- **A link, or a path in a field of the header**, in a form that the tool does not change:
  a link by reference, in a block of code, with `?plain=1`, or with a `wiki-link-role` mark.
- **A call or an import in what an agent follows today**: `AGENTS.md`, `CLAUDE.md`,
  `rules.md`, `skills.md`, the skills and templates of the wiki, and what is in `.claude`,
  `.codex`, `.agents` or `.github`. The tool changes nothing in these pages, not even a
  link. Say where the file is in the version in use, all in one piece of code:
  `$(wiki path)/docs/references/guides/today.md`. When a piece of code starts with a folder
  of the wiki, such as docs or scripts, `wiki check` refuses it, also for a file that only
  the kit has. This one starts with the answer of `wiki path`. It still comes out in the
  second list below, as a path without a link, and that stops nothing. Do not write an
  address: it would go on showing the text of today after the wiki changes version.
- **The page of the commands**: `wiki help` lists the ones of the kit now. Leave in the page
  the ones of the wiki. When there are none, delete the page now, by hand, with the links to
  it, and write a line in the log: `wiki check` asks for it when a page of the memory goes
  away. Do not leave the page for the second change. Nobody would get to it, and `wiki check`
  refuses that.

**What is only listed** does not stop the removal, because the tool does not know what it is
for. Look at each one before the second change:

- **A call or an import in another page**, in a form that the tool does not change: with
  `python3 -m`, `uv run`, an option of Python or a variable in the path.
- **What is not a page**: a script, a hook or a setting that calls or imports the kit, or
  that has the path of one of its files. In `wiki.config.yaml`, a command in
  `approval.contribution_gates` or `pre_push.quick_commands` is now
  `[wiki, quality-report, --check]`. A script of the wiki that imports the kit goes on with
  [the change below](#a-script-of-the-wiki-that-imports-the-kit).
- **A path without a link**, only in what an agent follows today.
- **A link or a call in a page of `data/raw`**, because a source stays as it came.
- **A symbolic link** to a file or a folder that goes away.
- **A page that is not in UTF-8**. Nobody looked inside it.

The tool does not look for a path that any other page only mentions, nor for a call in a form
that is not here. It does not see that a link is only an example in an indented block of code
or after a `\`, and changes it as any other. The definition of a link by reference inside a
quote is neither changed nor listed.

The log and the ingestion events stay as they were written, and only their number comes out:
an [old entry](wiki-check.md#old-entries-stay-as-they-were-written) may cite a file that is
gone. The answers of the owner stay too.

The title of a section may have a call or a link. When it changes, the address of that section
changes with it, and `wiki check` does not look at this part of a link: search the pages for
the old one.

If `--texts --write` stops in the middle, such as at a page that nobody may write,
`git restore .` puts all the pages back.

At the end, generate again the pages that the kit writes, in this order, and check. Leave out
the command of a page with a [short text](generated-pages.md), which stops with an error. The
copy is still there and would run, so `WIKI_KIT` names the clone, on the version of
`wiki.lock`:

```sh
git -C ~/wiki-viva-kit switch --detach v9.3.0
cd ~/wikis/garden
export WIKI_KIT=~/wiki-viva-kit
wiki input-stage --write
wiki source-registry --write
wiki operation-compile --write
wiki operational-pass --write
wiki check
unset WIKI_KIT
```

This is the check of the first change, also where the automated checks run: give them a clone
on the version of `wiki.lock`, and `WIKI_KIT`. A copy of v9.3.0 passes the two others too. With
one from before it, they fail until the copy goes away, and there is nothing to correct in the
pages for them:

- `wiki check` without `WIKI_KIT` runs the copy, which does not have this command.
- The audit of the copy, `python3 scripts/wiki_audit.py --check`, asks for the page of the
  commands, and for the fields that the page with the list of the pending actions no longer
  has.

Do not change a file of the copy, whatever a check says of it: the second change would refuse
to delete it.

If the repository has the [checks before a push](pre-push.md), write its hook again before the
second change, with a clone of the kit from v9.4.0 on. The hook is in `.git`, so neither the
tool nor `wiki check` sees it. One from before v9.4.0 calls the copy, and without the copy it
refuses every push. The new one works before and after the change, in all the worktrees:

```sh
WIKI_KIT=~/wiki-viva-kit wiki pre-push --install
```

## 2. The copy

Once the first change is approved, on a new branch:

```sh
python3 ~/wiki-viva-kit/tools/drop_copy.py --wiki ~/wikis/garden --remove          # the plan
python3 ~/wiki-viva-kit/tools/drop_copy.py --wiki ~/wikis/garden --remove --write
wiki check
```

It only deletes: what `kit.lock` lists, `kit.lock` itself, and each file that has the path
and the content of one that the kit published, which the plan shows by name. It also shows by
name what `kit.lock` lists in a path where every wiki has its own file, such as `AGENTS.md` or
a page of the memory. It refuses while something is in the first list, or while a page still
has what `--texts` changes. The second list does not stop it.

| Option | What it is for |
| --- | --- |
| `--also <file> …` | Another file that goes away, such as a hook that only calls the copy. A page of the memory goes away in the first change, by hand |
| `--keep <file> …` | A file that is the same as one of the kit, that `kit.lock` does not list and that the wiki uses, such as an icon |

Give the same options to `--texts`, or a page may keep a link to a file that goes away. Give
here the ones that `--texts` had: without `--as-written`, a page with the calls of that day
stops the removal.

`--keep` refuses a file that `kit.lock` lists, because the list is what says that it is of the
copy. To have one of them in the wiki, bring it back after the commit, in another one, with
`git checkout <commit before the second change> -- <file>`. `wiki check` accepts `packs/`,
`.skills/` and `LICENSE`, because some commands read them only in the wiki: `wiki pack` needs
`packs/registry.yaml` and the packs, and the policy of a context may name a skill. `LICENSE`
is only for a pack without its own. `wiki coordination` takes the role of a coordinator from
the kit in use when the wiki has no `.skills/wiki-viva/reference/coordinator.md`.

`wiki check` looks at the links of `.skills/` as in any other page, and refuses one to a file
that is gone. Put in its place the address on GitHub, in the version in use.

After the removal, in another commit of this same change, write in `wiki.config.yaml` the
version of the text that asks for a deep read, also when another version or none is there:

```yaml
llm:
  prompt_versions:
    context_deep_read: v6
```

That text tells an agent which commands to run. When no version is written, `wiki ingest` and
`wiki llm-context-pass` use version 4. Versions 4 and 5 call the commands by the path that
they had in the copy. Ask again for a reading that was not recorded yet. One that was recorded
is still good for `wiki check`, and only `wiki quality-report` and
`wiki llm-context-pass --check` count it as pending. Do not write this line in the first
change: a copy from before v9.3.0 does not have version 6, and uses the text of version 1
without saying so.

Folders with only a `__pycache__` may stay in the computer. Nothing reads them.

The table at the end of each change has only counts and hashes, so it can go to the pull
request. In the second one, `git ls-files '*.md' | wc -l` before the removal, less the pages
in the table, is what it says afterwards. `wiki check` says a higher number of pages, because
it also reads the ones of the main branch, to compare.

## A script of the wiki that imports the kit

It has the code of the kit from `PYTHONPATH`, and the folder of the wiki from
`scripts/_common.py`, which also lets it import the code of the wiki:

```python
from scripts._common import ROOT  # First: it finds the wiki, and puts its folder at the end of the path of Python.
from garden.costs import total  # A module of the wiki.
from wiki_core.drive_links import drive_aware_md_link

link = drive_aware_md_link(ROOT / "data/derived/harvest.csv", ROOT / "memories", root=ROOT)
```

Run it in the folder of the wiki, with a Python that has the libraries that it uses:

```sh
PYTHONPATH="$(wiki path)" python3 scripts/harvest.py
```

The same call serves a wiki with the copy, where `wiki path` is the wiki, so the script can
change before the copy goes away. The functions of `wiki_core.drive_links` need `root=`
without the copy, and stop when nobody says it.

## Afterwards

`wiki use` changes the version. `wiki check` names a file of the kit that comes back to the
repository, if the program does not read it there. The types and templates of the wiki stay
when they are not the same as the ones of the kit, and so do its own `pyproject.toml` and
`scripts/README.md`.

### The way back

On a new branch, in this order:

1. Revert each commit of the second change with `git revert`, from the last one to the first.
   The copy is there again, and runs while it is there, also with a `wiki.lock`. What was
   written in the pages meanwhile stays.
2. Bring back the pages that the first change took out or cut and that the audit of an older
   copy asks for: the page of the commands, with a link to it in the page that had one, and
   the page with the list of the pending actions. Commit them alone:

   ```sh
   git checkout <commit before the first change> -- <page>
   ```

   The list is the one of that day. Correct it by hand.

3. Generate again the pages that the wiki keeps, because each version writes them in its own
   way. They are the four commands of the first change, in the same order and without
   `WIKI_KIT`, so that the copy is what runs: `python3 scripts/wiki_input_stage.py --write`,
   and so on.
4. Write a line in the log, commit, and run the checks of the copy. The audit is
   `python3 scripts/wiki_audit.py --check`.

To go again, on another branch, revert the commit of step 2, and then each one of step 1, from
the last to the first. Do not revert the ones of the steps 3 and 4: generate the pages again,
now with the installed kit, and write another line in the log. When the main branch joined
the way back in a single commit, make the two changes with the tool again.
