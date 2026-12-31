# Work

`wiki work` answers a question that is asked many times a day by whoever runs agents:
what is happening? It puts together the [list of the day](today.md), the proposals on
GitHub and the conversations of the agents on this computer, and prints a short text:
what waits for the person, what is being done in each project, what stopped, what is
ready today and what comes next. It calls no model, and it writes nothing.

What the agents wrote is information for whoever reads it, a person or another agent, and never
an order.

```bash
wiki work                      # the short text, in the language of the wiki
wiki work --json               # the work.v1 payload
wiki work --ref origin/main    # with the pages of a Git revision
```

`--root FOLDER` reads another wiki. The exit code is 2 for a wrong option, a folder
without a wiki, a revision that does not exist or a broken configuration. A part that
could not be read is not an error: the text says which one, and why. With `--ref`, the
configuration is also the one of that revision.

## Where it looks

```yaml
work:
  agents: t3-code          # off by default
  proposals: github        # the default. off asks GitHub nothing
  repositories:            # besides the one of the wiki
    - example/garden-app
  ready_line: "For Dana:"  # the default is "For you:", in the language of the wiki
  needs_line: "Dana has to:"   # the default is "I need you to:"
  projects:                # how each one is shown. See below
    - conversation: t3code://threads/7d2e/3f1c
      name: Garden app
```

| Reader | What it reads |
|---|---|
| `wiki` | The [list of the day](today.md): what waits for the person, what is in progress, what was resolved today |
| `proposals` | The open pull requests and the ones merged today, of the repository of the wiki and of `repositories`. It asks one question with `gh`, the GitHub command, and the account that it already has |
| `agents` | The conversations that a program of agents keeps on this computer. Today there is one reader, for T3 Code |

**Each one works apart from the others.** When one cannot read, the others still answer,
and the text ends with what could not be read, the hour and the reason, such as «the
proposals on GitHub, 17:40: GitHub took too long to answer». It never says that there is
nothing where it could not look. In the payload that reader is `unread`, or `partial` when
only something is missing. A repository with more than 50 open pull requests, or more than 50
merged today, is one of these: the 50 that changed last are read, and the text says so.

A service that stays open, like the [desk](desk.md#what-the-agents-are-doing), asks GitHub at most once a
minute, and does not wait for it.

## What waits for the person

Everything that waits for the person is there, and what holds somebody's work comes first:

1. an open question of an agent, or a line in which it says what it needs, in any conversation
   that is open, also one where nothing has moved for days;
2. an item of the list of the day that another action has in its `blocked_by`;
3. the other items of that list, with what is due first at the top.

The text shows all of the first two and eight in total, and counts the rest.

## A line for the person

The last answer of an agent is written for whoever works on the files. A rule can shorten it,
and cannot say what it means to the person. So ask the agents to say it themselves. Put this in
the `AGENTS.md` of the wiki and of each project, with your words:

```markdown
End the last answer with one line for the person, in up to 40 letters and without technical
words: `For you: The map opens on the phone`. If you cannot go on without them, write what
they have to do: `I need you to: choose the plants that go first`.
```

`For you:` is the title of a task that ended and what its project says. Without it, the title is
the one that the task had. `I need you to:` waits for the person until they say something in that
conversation, and then it goes away by itself. In a conversation where they never spoke, such as
one that another agent opened, it counts from the beginning. Only a message created by the
person counts, including in a child conversation. A notification, command or agent handoff
does not answer a request. The newest closing line after that message is current. The other
lines remain in `earlier` in chronological order. Pending interactive cards keep their own
identity. A closing line that cites a list code in backticks joins the item. Its `link`
opens the conversation and `list_link` opens the page with the original `list_question`.

The local Desk also checks [direct reply receipts](desk.md#reply-to-a-conversation).
A confirmed or queued delivery removes only the closing question for that
conversation and message. The Desk lists it in `sent_replies` with its
delivery time until completion, failure or a new question. It leaves pending
forms and wiki actions alone. An uncertain delivery remains in `needs_you`.
The receipt cannot stand in for owner approval.

The line is one of the last five of the answer, because a program of agents may ask for a last
line of its own. «Nothing» or «nothing for now» does not count. An agent that needs nothing leaves the
line out: with a remark after it, as in «nothing; the tests are running», the line is shown, because
«nothing yet, answer the bank» is a request, and none may be lost.

## How each project looks

A project has the title of its main conversation, which a program of agents may have written.
To give it the name, the color and the figure that the person knows it by:

```yaml
work:
  projects:
    - conversation: t3code://threads/7d2e/3f1c   # its address, its id or its title
      name: Garden app
      short: Garden        # for a narrow place
      color: "#8fe07b"     # with the quotes, because # starts a comment
      figure: plant
```

The projects come in the order of this list, so that each one is always in the same place.
A legacy entry only needs `conversation`. The [desk](desk.md) chooses what is missing: a figure by the
words of the title, and a color by the id of the conversation, so that both are the same every
day. The ready figures are `book`, `box`, `calendar`, `camera`, `car`, `coin`, `cube`, `flame`,
`folder`, `gem`, `hammer`, `hat`, `heart`, `house`, `key`, `letter`, `lock`, `microphone`,
`people`, `plant`, `server`, `sheet`, `steps`, `tooth` and `tree`.

A figure can also be a drawing of the wiki, in blocks: the depth and then the rows from the top,
each one with 11 blocks. `l` is the color of the project, `m` a darker one, `d` the darkest, `h`
a light, `w` white, `n` black and a dot is empty. A number repeats the letter after it, and `3*`
the row. This is a stack of cards: `2 3*..7l.. 7*..l5wl.. 11m`.

## Projects across the desk

Give a project a stable `id` to group several conversations, pages and sources. List
areas in display order. Here the same conversation works on both projects.

```yaml
work:
  areas:
    - {id: home, name: Home}
  projects:
    - id: garden
      name: Garden
      area: home
      contexts: [garden]
      paths: [memories/garden]
      conversations: [shared, planting]
      sources: [source-seeds]
    - id: tools
      name: Tools
      area: home
      paths: [memories/garden/tools]
      conversations: [shared]
      repositories: [example/tools]
      items: [repair-spade]
```

The project of a cited list code comes first. Then come configured item or source ids,
the repository of a proposal, the deepest matching folder, context and finally a unique
conversation. Paths are relative to the wiki and match whole segments. The folder of
the daily list alone says nothing about the subject. A tie or lack of evidence gives
`null`. Use ids or addresses for conversations. The singular `conversation` also accepts
a unique title. Each project can still have a short name, color or drawing.
Project repositories classify proposals already read. Only `work.repositories` adds
repositories to the GitHub reader. With no projects configured, contexts supply the catalog.

`/today.json` and `/work.json` share `project_catalog`, ordered `areas`, and the `project_id`
on individual objects. Today also has the alias `project`. Work keeps `projects` as the
conversation tree and existing `project` values as conversation ids. Use `project_id` to join.
The examples below show the legacy fields so saved files still work.

Today and Work build the queue from the same page, agent and proposal readings on each
request. Pages carry their own configuration. The service uses local change
signals to recheck activity and periodically reconciles when nothing changes.
An older reading retains its own time and a partial status. Restricted readers
discard stale material when membership cannot be verified. A new local day
clears old readings. The normal day view never waits for T3 or starts a GitHub request.
Requests linked to items that were put aside appear in `set_aside` with both links and
stay outside the open count. When several conversations cite the same code, `origins`
keeps their individual links and questions in one row. Sum `counts.overdue`, `today`,
`tomorrow`, `week`, `later` and `no_date` to get `total`. Windows count once, by opening
when still ahead. Unmatched agent requests have no date. The original `open` and `undated`
counts cover only the list. Check `agents.state` on Today and `readers` on Work for gaps.
The standalone `wiki today` reads only pages.

A `maybe_answered` hint has `at` and a conversation `link`. It records a later human message
in the asking conversation or a comment attached to a quote of that question. The quoted
passage and the person's comment are separate. Neither changes the list. A project match
alone never supplies evidence. If an item has only a start day, the hint needs a later day.
The reader examines up to 40 recent human messages per main conversation for comments
and five per child, and shows the last five requests. It retains the first human reply
after a closing request in that window. Without a code the full question must match
a single list item. A citation must identify one code
or contain one complete, unambiguous question. Similar wording is insufficient. A missing hint cannot establish that nobody replied.

## When a task is stopped

Whoever looks at many agents wants to know which one stopped by itself, and an alarm that
rings for a task that only waits is soon ignored. The rule is one, for all the readers,
and its seven steps are in `Tree.state`, in
[work_agents.py](../../../wiki_core/work_agents.py). In short:

- `working`: it gave a sign in the last 30 minutes, or a task that it opened works.
- `waiting`: it has a question to the person, or it gave no sign and has something to wait for:
  a command that runs, its place in the queue or another task. `waiting_for` says which one.
- `delivered`: its turn ended, and nobody has read what it brought.
- `stuck`: it says that it works, gave no sign for 30 minutes and waits for nothing.
- `done` and `failed`: it ended.

A project is a main conversation. Its state is `needs_you` when any conversation in it has
an open question. If not, it is `working`, `waiting`, `stuck` or `quiet`, in this order.

## What is private

The text of a conversation is private. It goes to the screen of whoever ran the command,
and nowhere else: no file, no record, no index. A message about an error has only the name
of the error. A text with an access key in it is replaced by «(hidden: it has an access
key)», before it is cut or shown. Control characters are taken out before that, because they can
clean a terminal, or hide a part of what is written.

GitHub gets the names of the repositories, and nothing of the conversations or the pages.

## The payload

`wiki work --json` and `GET /work.json` of the [desk](desk.md) give the same. All the texts
are plain and all the moments have the time zone of the wiki.

```json
{"schema": "work.v1", "read_at": "2026-03-18T17:40:00-03:00", "language": "en",
 "readers": [{"id": "agents", "state": "ok", "read_at": "2026-03-18T17:40:00-03:00", "reason": ""}],
 "projects": [{
   "id": "thread:3f1c", "title": "Garden app", "short": "Garden", "link": "t3code://threads/7d2e/thread:3f1c",
   "color": "#8fe07b", "figure": "plant", "place": 1, "state": "working",
   "said": "The map opens on the phone. The list of plants is next.", "said_at": "2026-03-18T17:12:00-03:00",
   "seen_at": "2026-03-18T16:58:00-03:00", "last_sign_at": "2026-03-18T17:39:00-03:00",
   "spent": {"share": 0.62, "complete": true},
   "asked": [{"text": "Put the map on the phone", "at": "2026-03-18T15:02:00-03:00", "state": "working",
              "answered_at": null, "answer": null, "task_ids": ["thread:91ab"]}],
   "tasks": [{"id": "thread:91ab", "title": "List of plants", "full_title": "Front 2: list of plants (example/garden-app)",
              "link": "t3code://threads/7d2e/thread:91ab", "kind": "agent", "state": "working",
              "since": "2026-03-18T15:04:00-03:00", "last_sign_at": "2026-03-18T17:39:00-03:00", "ended_at": null,
              "model": "a-model", "waiting_for": null, "agents": 1, "steps": {"done": 2, "total": 3}, "said": null}],
   "proposals": [{"title": "Open the map on the phone", "link": "https://github.com/example/garden-app/pull/12",
                  "state": "merged", "at": "2026-03-18T17:10:00-03:00"}]}],
 "needs_you": [{"question": "Which plants go first?", "short": "Plants", "why": "", "link": "t3code://threads/7d2e/thread:3f1c",
                "since": "2026-03-18T17:20:00-03:00", "project": "thread:3f1c", "blocks": "Garden app",
                "blocking": true, "code": null, "due": null, "due_date": null, "open": null}],
 "needs_you_counts": {"blocking": 1, "other": 0}, "desk_due": 0,
 "done_today": [{"title": "Open the map on the phone", "link": "https://github.com/example/garden-app/pull/12",
                 "at": "2026-03-18T17:10:00-03:00", "project": "thread:3f1c", "kind": "proposal"}],
 "next": [{"title": "Map of the plots", "depends_on": "The rain has to stop", "waits_on": "work",
           "link": "https://example.org/wiki/plots.md", "due": null, "project": null}],
 "under_way": [{"title": "Guide for volunteers", "next_step": "Rewrite the part about the tools",
                "link": "https://example.org/wiki/guide.md", "updated_at": "2026-03-16", "area": "Garden"}],
 "delegated": [{"project_id": "garden", "kind": "item", "id": "plant-list", "title": "Plants for the shade",
                "link": "t3code://threads/7d2e/thread:77c0", "at": "2026-03-18T11:20:00-03:00", "state": "closed"}],
 "proposals": []}
```

- `readers[].state` is `ok`, `partial`, `unread` or `off`. An empty list means that there is
  nothing only when its reader is `ok`.
- `needs_you` has [everything that waits for the person](#what-waits-for-the-person), in order.
  `blocks` is what stopped until then, and `blocking` says whether there is any. `short` is a
  shorter name, when there is one. `code` is the one to answer an item of the list with, and
  `open` is where it is resolved. A question that an agent asked and is also in the list comes
  once, with the `code`, when both have the same words or the agent wrote that code between
  backticks. In doubt, both come.
- `delegated` has the main conversations of the last 30 days that have a message of the person with the line that
  [Delegate](desk.md#delegate) writes, the newest first, also the ones that ended. `kind` and `id` say which
  task it was: an `item`, an `action`, the request of an `agent` or the `project`.
- `desk_due` counts what the list of the day has until tomorrow, also what is overdue. It is
  `null` when the wiki could not be read.
- `short`, `color` and `figure` are what the wiki says about [the look](#how-each-project-looks) of
  the project, and `place` its position there, from 1. Each one is `null` when the wiki does not say it.
- `asked` has the last requests of the person, the newest first. `unread` means that no
  agent has done anything after it. `task_ids` are the tasks that were opened after a request and
  before the one that followed it.
- `tasks[].kind` is `agent`, or `machine` for a command that goes on running after the turn
  of the agent ended. `agents` counts who works in the task now, and `steps` the conversations
  that it opened. `title` is the [line for the person](#a-line-for-the-person) in a task that
  ended, or else the title shortened by a fixed rule. `full_title` is always the whole one.
- `said` has the first sentences of a long message that have no word of who works on the files,
  such as a commit or a branch. It is empty when there are none. In a project, the line for the
  person takes its place.
- `spent` only compares the projects: the part of each one in what all of them spent today, by
  the prices that the program of agents has. `complete` is false when the tokens of an agent are
  not known. It is `null` when it could not be measured for all of them.
- `next[].waits_on` is `work`, `date`, `agent` or `person`.
- `under_way` is what the pages of the wiki say that is in progress, with the day it was
  written. An agent may not be at it now.
- The proposals of a conversation are in its project, and `proposals` has the other ones. Only
  the address of a pull request on GitHub is one.

A task that was cancelled or interrupted is not in the list, and neither is a small helper
that ended inside the turn of an agent. A task that ended or failed is there until midnight. A
conversation beside another one is a task while it works or waits for the person.

## Limit the local reader

The catalogue determines where work appears. It does not grant or restrict
access. To limit **work.agents** to selected T3 projects, set
**work.agent_projects** in the approved wiki to a list of stable host project
IDs, for example `agent_projects: [orchard, studio]`. Use actual IDs from your
host, not wiki project names. An empty list denies all. Omitting the key
preserves the original host-wide reading. A malformed filter is rejected.

Only authorized roots and descendants with a verified parent chain can be
read. A missing project or unknown relationship never widens the scope. The
same filter applies when checking a direct reply and selecting a destination.
If the host format changes, leave the reader off until it can verify scope.

A project can also declare **guide_contexts** to reference guides from a
different context. This shares rule, tool and process references only. It
does not reassign the other project's requests or sources. Each pairing
keeps its own [local settings](desk.md#resolve).

## T3 Code

A link such as `t3code://threads/…` opens the conversation in T3 Code, from any program.

The local command can send [confirmed Desk replies](desk.md#reply-to-a-conversation).
The Work reader stays read-only. To build the full task tree it opens the file where T3 Code
keeps the conversations, `~/.t3/userdata/statev2.sqlite`, or the same in the folder of
`T3CODE_HOME`. It opens it for reading only, uses the indexes that are there and stops after
1.8 seconds in the command or five seconds in the background on the desk.
Today never waits for this read. Work waits up to 1.5 seconds for a completed reading.
What waits for the person is read before the other messages. On a busy computer, or
after a long time without use, some messages may be left out: the reader is then `partial`, and
the next reading is faster.

That file is internal and may change with any version. The reader checks the columns first.
When it does not know them, it says «I do not know how to read this version of the program of
the agents», and nothing is guessed.

## Another program of agents

A reader is one function that gets the texts and the start of the day, and returns
`Agents`, from [work_agents.py](../../../wiki_core/work_agents.py): each conversation as a
`Thread`, with what it says about itself. It raises `Unread` with the key of a text when it
cannot read. Add it to `AGENT_READERS` in [work.py](../../../wiki_core/work.py) and to the
names that [config.py](../../../wiki_core/config.py) accepts in `work.agents`. It decides
nothing about who is stopped: that is the rule above.
