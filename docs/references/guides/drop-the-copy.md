# From a copy of the kit to the installed one

A wiki may carry a copy of the kit, or name in `wiki.lock` the version that the
[installed command](../../../scripts/README.md#the-installed-command) runs. This page is
for a wiki that has the copy and wants the second way: a new version is then a change of
two lines, and the repository has only what is of the wiki.

[tools/drop_copy.py](https://github.com/kimlage/wiki-viva-kit/blob/main/tools/drop_copy.py)
does it in two changes, each one with its own pull request. It writes no commit, shows only
the plan until `--write`, and never touches a wiki on its main branch or with something that
is not in a commit.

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

Commit it alone, so that whoever reviews can run the tool on the same commit and compare the
Git tree. Then write by hand, in another commit, what it lists with the file and the line:

- **What an agent follows today**: `AGENTS.md`, `CLAUDE.md`, `rules.md`, `skills.md`, the
  skills and templates of the wiki, and what is in `.claude`, `.codex`, `.agents` or
  `.github`. Say the version in use, and not an address: “the folder that `wiki path` shows, in
  `docs/references/guides/today.md`”. An address would go on showing the text of today after
  the wiki changes version.
- **The page of the commands**: `wiki help` lists the ones of the kit now. Leave in the page
  the ones of the wiki. When there are none, the page may go away in the second change, with
  `--also`.
- **Other pages**: a call or a link in a form that the tool does not change, such as
  `python3 -m`, a variable in the path, or a link with a `wiki-link-role` mark.
- **What is not a page**: a script, a hook or a setting that calls or imports the kit. In
  `wiki.config.yaml`, a command in `approval.contribution_gates` or `pre_push.quick_commands`
  is now `[wiki, quality-report, --check]`. A script of the wiki that imports `wiki_core`
  needs another way to do its work before the copy goes away.

The log and the ingestion events stay as they were written: an
[old entry](wiki-check.md#old-entries-stay-as-they-were-written) may cite a file that is gone.
So do the answers of the owner.

At the end, generate again the pages that the kit writes, in this order, and check. The copy
is still there and would run, so `WIKI_KIT` names the clone, on the version of `wiki.lock`:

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

## 2. The copy

Once the first change is approved, on a new branch:

```sh
python3 ~/wiki-viva-kit/tools/drop_copy.py --wiki ~/wikis/garden --remove          # the plan
python3 ~/wiki-viva-kit/tools/drop_copy.py --wiki ~/wikis/garden --remove --write
wiki check
```

It only deletes: what `kit.lock` lists, `kit.lock` itself, and each file that has the path
and the content of one that the kit published, which the plan shows by name. It stops while a
page still needs one of them. A list of code to look at does not stop it, because the tool
does not know what that code is for: read it first.

| Option | What it is for |
| --- | --- |
| `--also <file> …` | Another file that goes away, such as the page of the commands |
| `--keep <file> …` | A file that is the same as one of the kit and that the wiki uses, such as an icon |

Give the same options to `--texts`, or a page may keep a link to a file that goes away.

Folders with only a `__pycache__` may stay in the computer. Nothing reads them.

The table at the end of each change has only counts and hashes, so it can go to the pull
request. In the second one, the pages that `wiki check` read before, less the ones that went
away, have to be the ones that it reads now.

## Afterwards

`wiki use` changes the version. `wiki check` names a file of the kit that comes back to the
repository. The types and templates of the wiki stay when they are not the same as the ones
of the kit, and so do its own `LICENSE`, `pyproject.toml` and `scripts/README.md`.

**The way back** is `git revert <commit of the second change>`. The copy runs while it is
there, also with a `wiki.lock`, and what was written in the pages meanwhile stays. To go
again, revert that commit.
