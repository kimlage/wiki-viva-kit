# Changelog

## 12.0.1

- Correct about fifty defects that a review of the whole kit found, in the Desk, the Mac app, the
  list of the day, the check, the sources and the actions.
- `wiki desk --install --shortcut` also renews the shortcut, so it shows the current icon.
- `wiki check` may report a few things that it missed before. See
  [Upgrading](docs/references/releases/wiki-viva-v12.0.1.md#upgrading).

## 12.0.0

- **Delegate** opens any task as a draft in T3 Code, in the right project, with its context
  and what you wrote. You send it there. The conversations of each task are listed with it.
- An answer is recorded with one tap, and **Undo** takes it back. What you only typed is a draft, and
  the card says so. The draft of a list item stays in the browser, unless the item is private.
- **Resolve** and **Context and access** are removed, with their settings on each computer.
- See [Upgrading](docs/references/releases/wiki-viva-v12.0.0.md#upgrading).

## 11.3.2

- Load answer styles without modifying a stylesheet during startup.
- Offer **Try again** and unlock **Reload** if the Mac window opens without a list or controls.
- See [Upgrading](docs/references/releases/wiki-viva-v11.3.2.md#upgrading) for the Mac update.

## 11.3.1

- Keep conversations and reply controls stable while refreshing the Desk.
- Review the workspace before starting **Resolve**. Git projects use separate worktrees.
- Retire a confirmed agent request from pending counts and show the delivery time.
- Keep source refresh on the project home and Sources, and keep Work usable with the agent reader off.
- Warn about unread rows on configured request pages.
- See [Upgrading](docs/references/releases/wiki-viva-v11.3.1.md#upgrading) for the workspace requirements.

## 11.3.0

- Follow wiki changes and agent activity across views, including while editing.
- Inspect project guides, choose permitted destinations and review a request with **Resolve**.
- Limit the T3 reader by host project and change the interface language locally.
- See [Upgrading](docs/references/releases/wiki-viva-v11.3.0.md#upgrading) for the new opt-in settings.

## 11.0.0

- Open the Desk by project. See current deadlines, requests, activity, changes and
  connections together. Review a list answer before saving it from a project.
- Set an optional local PNG as the Desk mark. The installed Mac icon remains separate.
- The legacy cockpit, its demo builder and Vercel preview are retired. The Desk and
  operator API remain available. See [Upgrading](docs/references/releases/wiki-viva-v11.0.0.md#upgrading)
  before replacing a client or syncing a kit copy.
- The page graph and audit report legacy access settings and inaccessible folders
  consistently with the full check.

## 10.0.0

The kit is smaller. Before switching, check who can read the entire wiki and which
commands your scripts use. Follow the [upgrade steps](docs/references/releases/wiki-viva-v10.0.0.md#upgrading).

### Changes

- Editing the next step of an action no longer adds a receipt. The CLI records changes
  of state and terminal evidence. Older receipts still work. Removing old edit receipts
  with `wiki action compact-receipts` is optional and can change receipt IDs.
- Use local source ingestion in a checkout the reader may read in full. Retire protected
  packets and restricted jobs. Isolate restricted data outside the wiki before removing
  any old denial. A denial stops `wiki check` and ingestion.
- Keep the configured reading prompt to reuse ordinary folder requests. The default is
  still v4. Choose v7 explicitly after finishing any pending readings.
- Review dependencies directly. The impact ledger and its audit are retired, along with
  the [other removed commands](docs/references/guides/lean-core-upgrade.md#commands-to-retire).
- On a Mac, install the app again in the same place without reading the Desktop folder, and
  repeat an installation that stopped halfway ([#597](https://github.com/kimlage/wiki-viva-kit/issues/597)).

## 9.6.0

The desk is an app on the Mac, with a window and an icon of its own. The data of the list of the
day and of the work name the same projects.

- **To do in a wiki without a copy:** `wiki use v9.6.0`, `wiki check`, and the commit. The check may
  now refuse the `page_id` of a source.
- **To do in a wiki with a copy:** the sync, as before.
- See [Upgrading](docs/references/releases/wiki-viva-v9.6.0.md#upgrading) for the ids, the desk that is
  running, the app and the projects.

### Changes

- Install [Wiki Viva for Mac](docs/references/guides/desk.md#the-mac-app) with
  `wiki desk --install --shortcut`. It opens the desk in its own window, remembers
  the session and can check the page off screen. It reuses a running desk or starts
  one for the life of the app. Remove it with `wiki desk --uninstall`. **To do in a wiki that
  wants its own name and icon:** `desk_app` in `wiki.config.yaml`, before the installation.
- On macOS, `wiki desk --open` respects `BROWSER` and avoids sending the sign-in
  page to a second, invisible browser process ([#591](https://github.com/kimlage/wiki-viva-kit/issues/591)).
- Keep an open page of the desk with the wiki that it read first. When it finds another wiki on the
  same port, the page says so, stops the answers and keeps what was written.
- Group conversations, pages, sources, repositories and items in one project, and projects in areas,
  with `work.projects` and `work.areas`. The data of the list of the day and of the work name the same
  project in `project_id`, or `null` when there is no clear evidence. A list of projects from before
  keeps working. The page of the desk does not group by project yet. See
  [Projects across the desk](docs/references/guides/work.md#projects-across-the-desk).
- With `work.agents` on, the data of the desk may flag a possible reply of the person, in
  `maybe_answered`, with a link to the conversation. It closes no item, and its absence does not mean
  that nobody replied. The page does not show it yet.
- Put the request of an agent and the item of the list together, when the request names the code of
  the item, also when several conversations ask about it. What was put aside stays outside the count.
- Read the agents in the background, so that the list of the day never waits for them, and do not
  build again the list of a revision when nothing changed.
- Hide a recognized command from the name of what an agent is doing, and open a long group of sources
  only on demand.
- Show the result of a round of the sources also when the copy of the request is slow, and look again
  for the button when the state of the sources could not be read.
- Refuse a source whose `page_id` is not safe in a command or a link, in `wiki check`, with the page
  and the line. The list of the day and the state of the sources leave it out and say so.

## 9.5.0

`wiki work` and the **Work** page of the desk say what waits for the person and what the agents are
doing. With the **Update** button of the desk, an agent reads the sources again.

- **To do in a wiki without a copy:** `wiki use v9.5.0`, `wiki check`, and the commit. The check may
  now name links to a section that changed its name.
- **To do in a wiki with a copy:** the sync, as before.
- See [Upgrading](docs/references/releases/wiki-viva-v9.5.0.md#upgrading) for what turns on the new parts.

### Changes

- Say when each source was last read, with `wiki refresh status`: who reads it, what is missing,
  and why a source is not read this way. The desk serves the same at `GET /refresh.json`, only for
  reading.
- Put an **Update** button on the desk, in a wiki where a source has `refresh_by`. It opens a
  conversation of the agents with the request written, and the person sends it. The page then tells
  how the round goes, what is new, changed or closed in its proposal, and in **Sources** when each
  one was last read and why some are left out. A wiki without `refresh_by` keeps the same page. See
  [The state of the sources](docs/references/guides/desk.md#the-state-of-the-sources).
- Keep one round at a time of an agent that reads the sources again when the owner asks:
  `wiki refresh start`, `mark`, `proposal` and `finish`. A second conversation is refused while
  the first gives a sign, and takes the round after 30 minutes without one. What happened with each
  source stays on this computer, also when the network or the conversation fails. The command reads
  no source, writes nothing in the wiki and runs nothing by the clock.
- Accept two optional fields on a page of `page_type: source`: `refresh_by`, which is `agent` or
  `login`, and `refresh_with`, the source that it is read together with. **To do in a wiki that wants
  a round:** write them on its sources. A page without them stays valid, and no round reads it. See
  the [Refresh guide](docs/references/guides/refresh.md).
- Add `wiki work`, which says what is happening: what waits for the person, what the agents are
  doing in each project, what stopped by itself, what is ready today and what comes next. It puts
  together the list of the day, the proposals on GitHub and the conversations of the agents on
  this computer, first the ones of T3 Code. A part that could not be read is said, with the reason
  and the hour, and never looks empty. What holds somebody's work comes first. An agent may end its
  answer with a line for the person, `For you: …` or `I need you to: …`, in the words that the wiki
  chooses, and the command shows it. `--json` gives the `work.v1` payload. It writes nothing and
  calls no model. **To do in a wiki that wants the agents in it:** `work: {agents: t3-code}` in
  `wiki.config.yaml`. See [Work](docs/references/guides/work.md).
- Show the same on the **Work** page of `wiki desk`, in a wiki with `work.agents` on: an island for
  each project, with who works, what was delivered, what stopped and what waits for the person. It
  reads again by itself while somebody looks, opens a conversation of the agents, also with a
  request already written that the person sends, and says so when it could not read. The list of
  the day stays the first page, as it was. **To do in a wiki that wants its own names, colors and
  figures:** `work.projects` in `wiki.config.yaml`. After the update, start the service of the desk
  again. See [What the agents are doing](docs/references/guides/desk.md#what-the-agents-are-doing).
- Say in the payload of `wiki today` what a blocked action waits for, in `depends_on`, and what an
  item holds up, in `blocks`.
- Take the control characters out of the text of `wiki today`. A page that has them, such as one
  that came from a message, could clean the terminal or hide a part of what is written.
- Never tell to clean the worktree or the branch of an owner that is active, and ask to compare heads before
  the one of an ended owner is removed (#531).
- Never tell to delete the branch an active site is served from, and wait when the site setting
  cannot be read (#508).
- The closure report counts candidates under Spanish headings, and no longer counts `- (none)`
  and its Portuguese and Spanish forms as a candidate (#299).
- On Python 3.10, instants with a fraction of one, two, four or five digits, or with a comma,
  are read instead of refused (#152).
- A copy of the kit in one wiki, run with `--root` for another wiki, no longer gives that wiki
  its own role file as the coordinator role of the kit.
- Code run with `python -c`, `python -` or on the input no longer finds the wiki's own code
  depending on the current folder.
- `wiki action transition --body-file` refuses a text that starts with a header also after a
  mark of the encoding (BOM).
- `wiki migrate-templates --operational-recipes` writes `wiki ingest` in the recipe of a source
  in a wiki without a copy of the kit, where `scripts/wiki_ingest.py` does not exist.
- The buttons of `wiki web-server` run the program's commands in a wiki without a copy of the kit,
  where they failed. Its own scripts, its tests and its agents run as before. The recipe of a
  source that calls `wiki ingest` is not run by the button yet: run it in the terminal.
- `wiki web-server` refuses a wrong `--frontend` or `--root` with one line that says what to do,
  without a Python traceback; the guide says that the `dist` folder of a clone is refused.
- `tools/drop_copy.py --texts` no longer repeats the name of a command when the link to its file
  follows its call in parentheses.
- `wiki pre-push` checks a branch that left an older `main` from where it left it, instead of the
  whole tree, and a whitespace block says which `git diff --check` shows it, also in the first
  push of a repository.
- `wiki check` names a link to a section that its page does not have, with the most similar
  section, except in the log, the ingestion events and the pages of a day. A link in a code or in
  a comment is an example, and is not looked up.
- Say the file, the line and the kind of a secret that stops a push, and let pass one that the server
  already has on the same line (#565).
- Stop reading code, settings and the names of guides as access codes (#532).
- Keep the old entries of the log and the ingestion events as they were written when
  `wiki archive` moves a page (#555).
- Leave the log alone in a wiki with `approval.require_log_update: false`, also in a contribution
  (#566).
- Start the ingestion skills with the commands that every wiki has (#578).
- Follow `wiki --root` in `wiki context`, `context-flow`, `context-schedule` and
  `template-sections` (#568).
- Take away what a stopped download of a version left, after a day (#567).
- Let Ctrl+C stop a command also while it cleans up (#549).
- Count no points for the operation page in a wiki with `karma` off (#513).

## 9.4.0

A wiki without a copy of the kit now does what still needed the copy: it takes contributions,
checks what is pushed, gives a coordinator its role and runs its own scripts. A new command
lists and changes the actions.

- **To do in a wiki without a copy:** `wiki use v9.4.0`, `wiki check`, and the commit.
- **To do in a wiki with a copy:** the sync, as before, and `wiki pre-push --install` once in
  each clone that has the hook.
- **In both**, take out a `scripts/wiki_action.py` that is of the wiki: the kit now has this
  file. See [Upgrading](docs/references/releases/wiki-viva-v9.4.0.md#upgrading).

### Changes

- Let one hook check the pushes of all the worktrees of a wiki, the ones with a copy of the
  kit and the ones without it. `wiki pre-push --install` writes it with the full path of
  `wiki`, so it also runs where the `PATH` does not have the command, as in a service. It
  needs the installed command now, and can run again. **To do in a wiki that has the hook of
  before:** run it once in each clone, before the copy of the kit goes away, because that hook
  calls the copy. It takes the place of the hook that it wrote before, also of one with a
  `PATH` or a comment that somebody added, and refuses any other without a change. See
  [Pre-push checks](docs/references/guides/pre-push.md).
- Refuse a push to a remote with the name of an option. The hook of before took one called
  `--help` for a question, showed the help and let the push go without a check.
- Read the names of the branches of a push as Git writes them. One made on purpose, with
  characters that Python takes for a space or for the end of a line, went without a check.
- Give the check before a push 30 seconds, and not 10. On a busy computer it refused a clean
  push of 400 pages, which took 16.
- Let `pre_push.quick_commands` have `[wiki, quality-report, --check]`. It calls the `wiki`
  that the hook runs, and not another program with this name in the `PATH`. `python3` there
  goes on being the one of the `.venv` of the worktree, and without it, it is the Python of
  the installed command. In a worktree with a copy of the kit from before v9.4.0, it is the
  Python of the installed command also when there is a `.venv`.
- Call `wiki session-hook` in the examples for Codex and Claude Code, so that they serve a
  wiki without a copy of the kit. See
  [Optional session hooks](docs/references/guides/context-coordinators.md#optional-session-hooks).
- Check a contribution in a wiki without a copy of the kit. `wiki contribution` looked for
  its checks in the wiki, and refused every proposal there. Now the kit that runs checks the
  proposal. In a wiki with a copy, the copy goes on doing it
  ([issue 574](https://github.com/kimlage/wiki-viva-kit/issues/574)).
- Add `wiki action`. `list` shows the actions in any state, and `transition` changes the
  state of one, its next step or, with `--body-file`, its text, by the writer of the action
  board. `wiki action-queue` is still the list of the active ones. **To do in a wiki that has
  its own `scripts/wiki_action.py`:** take it out. The sync stops at it, and in a wiki without
  a copy `wiki check` names it. See
  [From the command line](docs/references/guides/native-action-board.md#from-the-command-line).
- Let a script say the wiki to the functions of `wiki_core.drive_links`, with `root=`. In a
  wiki with a copy the call without it goes on as before. In an installed kit that call stops,
  because every link would come out as not published.
- Let a script of the wiki import the code of the wiki and the one of the kit in the same way,
  with a copy of the kit and without it. A command of the kit still imports nothing from the
  wiki. See
  [A script of the wiki that imports the kit](docs/references/guides/drop-the-copy.md#a-script-of-the-wiki-that-imports-the-kit).
- Give the coordinator the role of the kit in use, in a wiki without a copy that has none in
  `.skills/wiki-viva/reference/coordinator.md`. `wiki coordination` refused the packet. A role
  of the wiki still comes first, and a wiki with a copy goes on as before.
- Say in the skill Wiki Viva how each kind of wiki updates the kit. It only had the sync, also
  for an agent of a wiki without a copy, where the way is `wiki use` and `wiki check` and no
  file of the kit goes into the repository.
- Name with `--as-written`, in `tools/drop_copy.py`, the pages that tell what was done on a
  day. Without it, `--texts` writes `wiki check` in the place of a command that ran before that
  name existed. The plan shows every page that changes, and is where to look for them. See
  [The pages](docs/references/guides/drop-the-copy.md#1-the-pages).

## 9.3.0

A wiki no longer needs a copy of the kit. The command `wiki` is installed once on a
computer, and in each wiki it runs the version that this wiki names. A wiki that keeps its
copy goes on as before, and takes this version with the sync.

- **One check:** `wiki check` asks in one go what took a dozen commands, and says the page,
  the line, what is wrong and how to correct it.
- **The day of the owner:** `wiki today` lists what waits for the owner, and `wiki desk` shows
  it on a local page. A wiki may turn on the answers there.
- **Fewer files to keep:** a source and its rules may be one page, a generated page may be a
  short text, and the types and the templates may come from the kit.
- **To do in a wiki that updates:** the audit refuses more than before, and a page with the
  list of the pending actions has to become a short text. Start with
  [Upgrading](docs/references/releases/wiki-viva-v9.3.0.md#upgrading) in the release notes,
  which also tell the changes that have no line here.

### Changes

- Add `wiki_today.py`, a read-only list of what waits for the owner, for the
  question asked almost every day: what do I have for today? It reads the
  active actions and the one-line requests of the pages in `today.lists`, in
  English, Spanish and Portuguese, puts what is due first and never drops a
  line it could not read. `--ref origin/main` reads the approved pages when the
  folder is on another branch, and `--json` prints the `wiki_today.v1` payload.
- Read in the request lists what the owner answered and how an agent handled it, in
  the three languages. An answered item leaves the front and returns on its day,
  `--answers` lists what waits for an agent, `--check` reports an answer that was
  lost or not handled in two days, and `--only-answers A..B` tells whether a range
  has nothing but answers. The desk shows them, and the audit asks for no links in
  the words of the owner. See
  [What was answered](docs/references/guides/today.md#what-was-answered).
- Let the service of the desk put an answer of the owner in the approved branch in
  less than a minute, and take it back, for an owner who decides on the page and
  should not have to paste each answer in a conversation. It is off until
  `today.answers` is on. The answer is kept on the computer first, goes as one line
  in a commit made in a copy that only the service uses, and counts as recorded only
  when the branch is downloaded with it. Only a browser opened with
  `wiki_desk.py --open` may answer. The page says where each answer is, why one did
  not go in, and undoes it with one tap. What looks like an access secret or the number
  of a card is refused, and in doubt a sentence is refused too. When the copy of the
  service cannot be read or downloaded, the page says that the list may be old, and
  tries that copy again at every reading. When the list is read while the answered
  card leaves, a second tap does not change the answer, and who hears the page also
  hears that it was saved. With answers off it still only copies, and
  only some of its words changed, such as the ones for the search, the links, the time
  of a copy, the approved changes that are missing and a service that stopped. See
  [Recording answers](docs/references/guides/desk.md#recording-answers).
- Let `due_at` of an action carry an hour with its offset in the page contract,
  the cockpit snapshot and the page reader, and add the optional fields
  `snoozed_until`, `waiting_on` and `resolve_ref`.
- Prevent historical body text or editorial status from marking a canonical
  terminal action as needing attention in the operational pass. Canonical
  action status in the JSON report no longer falls back to body text. Preserve body
  signals and next steps for active actions and legacy compatibility.
- Read ordinary page headers with the C reader of PyYAML, when it is installed.
  It gives the same values several times sooner, and a header with a rarer
  or broken sign still goes to the Python reader.
- Add `wiki_desk.py` and `apps/wiki-desk`, a local, read-only page for the list
  of the day, for an owner who decides one item at a time and answers in the
  conversation. It reads the files or a Git revision without touching the
  branch, listens on `127.0.0.1` only and can write one HTML file. The page has
  no build step and no library. See the [Desk guide](docs/references/guides/desk.md).
- Ask for one command, `wiki_check.py`, in the checklist of `wiki_pr_summary.py`,
  the skills, the guides and the page templates, in the place of the older ones one
  by one. They still work. The skill says that `--public-export` is for what is about
  to be published, and not for an ordinary change of a private wiki.
- Check a large wiki several times sooner, with the same answer: only the parts of
  the Markdown that an answer needs are interpreted, a search in the history starts
  fewer Git processes, and with 500 pages or more independent checks run at the same
  time in copies of the process, which add some hundreds of megabytes of memory while
  they run. Where a copy cannot be made, they run one by one.
- Let `wiki_integration_check.py` finish in a wiki with many pull requests, with the
  same report: it reads the policy of each destination commit once, and compares an
  action only with the pull requests whose number the action writes. With 697 pull
  requests and 79 actions, on a busy computer, it gave no answer in 30 minutes and now
  takes less than 3.
- Check the action queue in about half of the processor time, with the same answer: an
  action that is the same in the base is interpreted once, and a page that is in no
  collection is left out by its path. The push hook has 10 seconds for all of its checks,
  and on a busy computer the queue of a large wiki alone used them.
- Find in `wiki_check.py` the event that has `source_id` and no page of its source. Only
  `wiki_semantic_inventory.py` did, and the instructions no longer ask for it.
- Find the page that does not exist and that `decisions`, `actions`, `roles`,
  `responsibilities`, `evidence_refs`, `related_holons`, `owner`, `claims` or
  `config_ref` names by its path. These fields also take a person, a code, an address
  or a sentence, which are not judged.
- Stop the checks of the log and of repeated text when Git cannot compare the change
  with the main branch, instead of taking it for a change that touches nothing. A page
  that leaves the memory has to be told in the log.
- Stop a command that is called from inside another wiki, with the exit code 125 and
  both folders in the message. It used to answer about the wiki that its file is in: from
  the folder of a small wiki, `wiki_check.py` of the kit read the pages of the kit and said
  that there was no problem. Two folders with the same `repo_id`, such as two worktrees,
  are one wiki, and `--root` still says the wiki in the call. A copy of the code that is not
  in a wiki works on the wiki of the current folder. See
  [Which wiki a command works on](scripts/README.md#which-wiki-a-command-works-on).
- Read the wiki that `WIKI_INSTALLED_CONTENT_ROOT` names in fifteen more commands:
  `wiki_action_adopt.py`, `wiki_action_queue.py`, `wiki_archive.py`, `wiki_consolidate.py`,
  `wiki_drive_publish.py`, `wiki_gate.py`, `wiki_insight_job.py`, `wiki_pack.py`,
  `wiki_pack_adopt.py`, `wiki_performance.py`, `wiki_score.py`, `wiki_vercel_preview.py`,
  `wiki_web_deploy_bundle.py`, `wiki_web_server.py` and `wiki_web_snapshot.py`. Until now they
  read the folder of the code. When the folder in this variable has no `wiki.config.yaml`,
  every command that follows the rule stops.
- Say in the first line of `wiki_check.py` which folder, branch and version of the kit
  the answer is about, and in `--json` the new fields `root`, `branch`, `kit` and
  `kit_version`. `schema_version` is the same, because nothing else changed there.
- Add the installed command `wiki`, with `wiki-viva` as a second name. It is installed once
  on a computer and runs, in each wiki, the version of the kit that this wiki names in
  `wiki.lock`, so a wiki does not need a copy of the kit. In a repository with a copy it
  runs the copy, with the libraries that the kit needs. It compares the commit of the
  version, keeps it in a folder where nobody can write, and ends with 125 when it cannot
  start. See [Install](README.md#install) and
  [the installed command](scripts/README.md#the-installed-command).
- Say in the first line of `wiki_check.py` which installed program answered, and in `--json`
  in the new field `command`. Other programs are called `wiki` too.
- Add `tools/drop_copy.py`, which takes the copy of the kit out of a wiki in two changes,
  one for the pages and one that only deletes. It follows `kit.lock` and the published
  history, shows the plan until `--write`, stops in a wiki that changed a file of the kit,
  and lists with the line what holds the removal and what is only to look at. See
  [From a copy of the kit to the installed one](docs/references/guides/drop-the-copy.md).
- Refuse, in the new check `kit_copy` of `wiki check`, a file in the path of a file of the
  kit in a wiki that runs the installed one. Types, templates, `pyproject.toml` and
  `scripts/README.md` are refused only when they are the same as the ones of the kit, and
  `packs/`, `.skills/` and `LICENSE` never, because the program reads them only in the wiki.
- Ask for the deep read of a folder that `wiki coordination` prepares with version 6 of
  `context_deep_read`, which has the commands by their name. Versions 1 to 5 stay, because
  their text is a part of the record of the readings, and version 5 still works there when
  `wiki.config.yaml` names it. The other readings, such as the ones of `wiki ingest`, still
  use version 4 when it names none.
- Write the commands by their name in the generated pages, the skills and the guides:
  `wiki check`, and not `python3 scripts/wiki_check.py`. A message on the screen, or an
  example in `--help`, has the name when the installed command started what wrote it, and
  the path when it did not. What a program runs, such as a hook or the sync of a copy, still
  has the path. A guide or a skill that cites a file that only the kit has now has the
  address of this file on GitHub.
- Ask, in the check `commands`, only for the commands of the wiki itself in its page of
  commands. They are the ones that are not in `kit.lock`, nor in the kit that runs when it
  is in another folder, compared by path. A command of the kit may still be listed there.
- Let a skill name `AGENTS.md` without a link, because it is the one of the wiki that uses
  the skill.
- Say, when the copy of the kit in a repository cannot start, that it is the copy, instead
  of ending with only the error of Python.
- Say that the local Google Workspace helper is missing, in `wiki_drive_publish.py`, instead
  of ending with the name of a library that nobody can install.
- Read a revision with `--ref` also with a Git from before 2.45.
- Read `wiki.page-types.yaml`, `wiki.templates.yaml` and what is in
  `docs/references/templates/` from the kit that runs when the wiki does not have the
  file, so that a wiki does not keep copies that nobody updates. A file of the wiki is
  used whole, and no other path comes from the kit. The folder that the kit calls
  `memories` takes the name that the wiki gives to it. See
  [where a type and its template are read from](docs/references/guides/template-authoring.md#where-a-type-and-its-template-are-read-from).
- Create a page without the broken links that it took from its template. `wiki_new.py`
  writes each link from the folder of the page, and keeps only its words when the wiki does
  not have the file. A path in those words starts with `./`, so that the check does not
  refuse the page on the day that the file exists, and so does a path in a command that has
  no link with it any more. An image, a block of code, a path that starts with `/` and an
  anchor with a space in it stay as the template has them. The check of repeated text and
  the quality report now compare a link by its words, and a path without `./`, so that
  these sentences are still recognized as text of the template.
- Refuse in the audit a type of page without a template, or with one that does not exist,
  also with `audit.page_type_registry_check` off. The key still decides whether the
  fields and the folder that each type requires are checked.
- Stop asking, in `wiki_check_methodology_coverage.py`, that the files of the program
  exist in the wiki.
- Correct the template `skill`, which `wiki_new.py` refused, and take out of five templates
  the related pages that were other templates.
- Let a file go away when only old entries of the log or of the ingestion events cite
  it. The checks asked to rewrite the entry, which the process forbids, or to keep the
  dead file. Links, paths in text and fields of the header of an event that no longer
  match the files are now counted in one line of `wiki_check.py`, listed by `--json` in
  `old_entries` and by `wiki_audit.py --list-stale-gaps`. `wiki_page_graph.py --impact`
  leaves them out of its errors too. What a change writes in these pages is still judged,
  and so is the header of the log. See
  [Old entries](docs/references/guides/wiki-check.md#old-entries-stay-as-they-were-written).
- Let one page hold a source and its rules. The `config_ref` of the source is then its own
  path, or that of another source whose rules it shares. The input stage, the ingestion and
  the protected ingestion read the rules there, and the guide and the template of a source
  now teach this form. A source with a separate `source_config` page works as before.
- Judge the recipe and the lenses of a source in the page that holds them, found through
  `page_type` and `config_ref`. `wiki_audit.py` found the recipe through the name of the
  folder, so it never read the ones of a wiki whose folders have other names.
- Let a wiki keep a short text in the place of each of the four generated pages, with the
  command that shows the contents now. The command does not write over it, and the checks
  accept it. Such a wiki leaves that command out of the `--c3-command` list of the sync.
  A wiki that keeps the contents in Git changes nothing. In the others, the contents of
  `wiki operational-pass` no longer end with how to write the page, and the web cockpit no
  longer offers "Refresh home view", which could only fail
  ([issue 575](https://github.com/kimlage/wiki-viva-kit/issues/575)). See
  [The four generated pages](docs/references/guides/generated-pages.md).
- Say at the end of `wiki_check.py` how many pages are past their review date, and the
  command that lists them. It refuses nothing, and `--json` has the number in `past_review`.
- Leave an ingestion event out of the pages past their review date: out of this number, out of
  the warnings of `wiki_audit.py` and out of `audit.freshness_budget`. It says what happened on
  one day and nobody may edit it, so there was no way to review it. A page of the type
  `system_log` is left out too, unless it is the log where the wiki writes now. With
  `freshness_scope: impact`, an old event that a change uses still asks for a review.
- Accept a page of the ontology without `owner`, `related_holons`, `roles`,
  `responsibilities`, `source_refs`, `claims`, `decisions`, `actions` or `evidence_refs`. The
  audit asked for the nine in every page there, also when all of them were empty, and refused
  a page made from the template of a decision, which never had them all. A field that is not
  there is now accepted as an empty list is. The value of one that is there is judged as
  before, and `wiki.page-types.yaml` still says which fields each type of page has to have.
  The templates no longer have `roles` and `responsibilities`, except the ones of a role, of
  a responsibility and of an assignment. The quality report counts an action without a
  responsibility only when its header has `responsibilities` and it is empty.
- Ask for one link to each page that a page names, as the message of `mentions` always said:
  "link the first time each name appears". The check asked for it at every time. One link in
  the text is now enough, by the path of the page, by a reference link or by its full address
  on GitHub or under `today.link_base`. One inside a comment or inside code does not count
  ([issue 576](https://github.com/kimlage/wiki-viva-kit/issues/576)).

### Upgrading

The [release notes](docs/references/releases/wiki-viva-v9.3.0.md#upgrading) have the steps in
order, for a wiki that keeps its copy of the kit and for one that takes it out. This section
has the detail of the changes above.

To use the list of the day, add the `today` section to your `wiki.config.yaml`
and the new action fields to your `wiki.page-types.yaml` and action template,
which the sync does not change; see [Today](docs/references/guides/today.md#adopting-it).
No wiki has to list them, nor any other command of the kit, in its page of commands.

A command called by its path from inside another wiki now stops with 125: call the one
of the wiki you want from its folder, or use `--root` where the command has it. Give each
wiki its own `repo_id`, and a `wiki.config.yaml` to a folder that had none: without this
file the commands stop too, unless the current folder is in a wiki. A tool that reads the
text of `wiki_check.py` from the first line finds the new line and an empty one before the
answer; `--json` is the form for a tool. A test or a tool of yours that copies one command
to a folder has to copy `scripts/_common.py` with it, and give the folder a
`wiki.config.yaml`.

A wiki with a copy of the kit does not need the command `wiki`: `python3 scripts/wiki_check.py`
and the others work as before. The skills, the guides and the generated pages now call them
by their names, so add this line to the `AGENTS.md` of this wiki. Keep it in one line: a path
without its link in the same line is refused by the check.

```markdown
Where `wiki` is not installed, `wiki check` is `python3 scripts/wiki_check.py` ([file](scripts/wiki_check.py)), and so are the other commands.
```

A wiki that names no version of `context_deep_read` in `llm.prompt_versions` gets version 6
in the next requests that `wiki coordination` prepares for a folder. Emit again the ones whose
reading was not recorded yet: they have version 5, and are refused with "request source
changed". The other requests still have version 4, which calls the commands by their path. A
wiki without a copy of the kit does not have these files: write `context_deep_read: v6` in it.

After the sync the generated pages of this wiki still have the paths, so `input_stage`,
`source_registry`, `operation_page` and `operational_pass` fail until somebody writes
these pages again, in this order: `wiki_input_stage.py`,
`wiki_source_registry.py`, `wiki_operation_compile.py` and `wiki_operational_pass.py`, each
with `--write`. A page that points to the action queue with the command by its path is still
accepted.

In a copy that has the main branch and not the commit where the change left it,
`log_changed` and `repeated_text` of `wiki_audit.py --check` now stop, where they used
to find nothing. In a copy without any main branch, such as the usual checkout of a pull
request, the audit still compares nothing and passes, and only `wiki_check.py` stops;
with `freshness_scope: impact` the audit fails too, for lack of that branch. Ask for the
whole history in both, such as `fetch-depth: 0` in `actions/checkout`. The audit may
also name a page that a field cites by its path and that no longer exists: correct the
path, or take it out of the field. `wiki_check.py` names an event that has only
`source_id`: confirm its source and put the page of the source in `source_refs`.

A wiki with a copy of the code still keeps `wiki.page-types.yaml`, `wiki.templates.yaml`
and its templates: the kit that runs there is the copy, and the sync does not bring these
files. It may see four differences. With `audit.page_type_registry_check` off, the audit
now also reads the page types and the installed packs, and refuses a type without its
template, a `schema_version` that it does not know, a file that cannot be read or that is
a symbolic link, and a pack that does not match its lock: correct the file, or write
`template: none` and the reason for a type that nobody creates by hand. Without
`wiki.page-types.yaml`, the audit no longer judges which types each folder of the ontology
takes. A paragraph with a link is the same as the paragraph with only the words of that
link, so a copy that differed only in this is now counted. In a new page, a link of a
template of the wiki may come out with another path, or only as words. To have the
corrections of the templates, copy them again.

When an entry of the log or of an ingestion event cites a file that is gone, `links`,
`references` and `events` of `wiki_check.py` also need the commit where the change left
the main branch, to say if the entry is old. Without it they stop. The checks of
`wiki_audit.py` stop too when only that commit is missing, and without any main branch
they fail as before. In a partial clone where Git cannot bring the text that the page had
there, both commands stop at that check and do not run the next ones: use a complete clone.

No source has to change. To join the two pages of one, move the rules, the recipe and the
fields that only the `source_config` page has to the source, make its `config_ref` its own
path, point to the source what cited the other page, and write the generated pages again.

A `config_ref` that already named a source was ignored, and is now followed, but only to
the page that it names. If source A names source B, and B has its rules in a separate
`source_config` page, A now takes the fields of the page of B, which may be empty, even
when that `source_config` page lists A. The input stage warns about it: make the
`config_ref` of A name the page with the rules. A `config_ref` with a comment after its
value, as the older template of a source had it, is now read without the comment. So put
quotes around a path that has a space before a `#`, as in `config_ref: "config/a #1.md"`.
`wiki_audit.py` may show new warnings about recipes that it did not read before; they
refuse nothing. With `audit.perspective_coverage_check` on, it refuses a lens that does
not exist in a source whose rules a `config_ref` names.

## 9.2.4 — release preparation

- Add opt-in `context_discovery.exclude` folder prefixes to keep explicitly
  selected documentary trees from becoming automatic context owners. Default
  discovery is unchanged. Root exclusion, malformed configuration and conflicts
  with explicit context access fail closed; path safety and read denials remain
  enforced. Files retain the nearest remaining context owner.
- Document the existing parent read ceilings and exact bilateral connections:
  a broad child requires broad enough ancestors, and `read: ["."]` alone does
  not authorize foreign document bodies. No permission semantics are widened.

### Upgrading

No configuration migration is required for existing behavior. To exclude a
documentary tree, review its ownership change and add the explicit option to
the approved `wiki.config.yaml`; see the [context reader guide](docs/references/guides/context-reader.md#documentary-trees-and-context-discovery).
Rebuild affected packets against the approved policy and an authorized content
revision. Exclusions do not reauthorize historical evidence.

The [release notes](docs/references/releases/wiki-viva-v9.2.4.md) also summarize
the already integrated changes since v9.2.3 and their adoption requirements.
Release preparation follows the existing [release policy](README.md#release-policy):
independent review, normal CI, release notes with an Upgrading section and a
tag. Adoption uses the reviewed B0/C1/C2/C3 flow; this entry does not publish a
release. The candidate version and README identify 9.2.4; use its tag only after
publication.
