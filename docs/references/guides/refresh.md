# Refresh

`wiki refresh` is for the owner who wants to update every source with one request, and to know
what was read, when, and what was not. An agent reads. The command says what there is to read,
keeps what happened with each source, and compares the proposal of the agent with the approved
[list of the day](today.md). It reads no source, writes nothing in the wiki, calls no model and
runs nothing by the clock.

```bash
wiki refresh status                     # each source, with its last reading and who reads it
wiki refresh status --ref origin/main   # the same, from the approved pages
wiki refresh status --json              # the wiki_refresh.v1 payload

wiki refresh start                      # an agent begins a round
wiki refresh start --only source-mail   # with a single source
```

"When was the last reading?" is a question for `status`, in any conversation.

## What each source declares

The page needs a `page_id` matching `^[a-z0-9][a-z0-9._-]{0,120}$`. This id becomes
one argument of the refresh command and part of a link. Both Today and Refresh omit
invalid sources and include a warning with the page and line. `wiki check` rejects them.

Two optional fields in the header of a page of `page_type: source`:

```yaml
refresh_by: agent           # agent, or login when a person has to enter the account
refresh_with: source-mail   # read together with this other source, in the same line
```

- A source with `refresh_by` is one line of the round.
- One with `refresh_with` is in the line of the source that it names, and needs no `refresh_by`.
- One with neither is not read by a round. The page stays valid, and `status` says why it is out,
  from what the page already has: `refresh_policy`, `refresh_trigger` or a reading that is
  stopped. When the page has none of these, it says that nobody wrote who reads it.

A wrong value does not stop the round: `status` and `start` name the page and what to correct,
and that source stays out. The audit refuses a `refresh_by` that is not `agent` or `login`.
`refresh_priority` puts a line before or after the others, and then the one that was read longest
ago comes first. How to read each source stays in the [page with its rules](source-access-and-ingestion.md),
and when to do it again in the [refresh cadence](source-refresh-cadence.md).

## A round

The owner sends the request that is [ready in the payload](#the-request), and the agent runs
these commands. `start` prints its guide, with the key of the round already in each command.

| Command | What it does |
|---|---|
| `wiki refresh start` | Downloads the approved branch, opens the round and lists the lines, with the last reading written on each page |
| `wiki refresh mark --round KEY SOURCE… STATE` | Says what happened with one or more sources |
| `wiki refresh mark --round KEY` | Only says that the conversation goes on, such as during the review |
| `wiki refresh proposal --round KEY --branch NAME` | Compares the list of the day in the branch, already pushed, with the approved one |
| `wiki refresh finish --round KEY` | Ends the round, after the proposal was integrated, or when nothing is new |

| State | When |
|---|---|
| `read` | Everything that is new was read |
| `unchanged` | It opened, all of it was looked at, and there is nothing new |
| `partial` | Only a part was read. `--note` says what is missing |
| `listed` | Only the names were seen, such as a list of files. It is never `read` |
| `written` | It was read, and something was written in it, because its rules or the owner asked for that. `--note` says what |
| `login` | It waits for the person to enter the account |
| `failed` | It could not be read. `--reason` is `access`, `limit`, `format`, `offline`, `file`, `system`, `time` or `error` |

**Only one conversation at a time.** A second `start` is refused while the first one gave a sign
in the last 30 minutes. After that, the new one takes the round, with what was already read
today and with the open proposal, and the old one can mark nothing more. What waited for a login or
failed is read again, because the person may have entered the account meanwhile, and so is what was
read on another day.

With `--only`, a round of today goes on when that source is the only one left, waits for a login or
failed. While others are left, it is refused. A source that was already read begins another round,
with it alone, also when another one waits for a login.

**Without the network nothing begins**, and what was marked stays. `finish` refuses while a source
has no state, so each line ends with an hour or a reason.

**The last good reading stays.** When a source fails, its line also says when it was read well for
the last time, or that the last reading was in part. A reading written later on the page, such as
from another computer, is what counts.

A note is refused when it looks like it has a password, a code or a key. It has up to 120
characters, and never the title or the words of a message.

## What the desk may show

The [desk](desk.md) serves the same payload at `GET /refresh.json`, and only reads it. Its page
has the [Update button](desk.md#the-state-of-the-sources) when at least one source has `refresh_by`.

`proposal` has the items of the list of the day that are in the branch and not in the wiki yet:
`new`, `changed` and `closed`. The comparison is with the commit where the branch began, so what
others put in the approved branch meanwhile is not taken for a change of this round. An item
leaves when the approved branch has the same version, or a later one of its own. When the branch is
gone, it leaves with the next `start`, `proposal` or `finish`. What a person answered on the desk does
not hide a change. The words of the item count, with its dates and its history; what was only checked
again does not.

There is one proposal at a time. The list in the branch is read when `wiki refresh proposal` runs, so
after a review that changes it, push and run the command again. When a round integrates two proposals,
its end counts the last one. An item that others changed in the approved branch at the same time may
count as closed.

When the list in the branch has a new line that cannot be read, nothing is compared, because that
item would look closed.

## The payload

```json
{"schema_version": "wiki_refresh.v1", "repo_id": "example", "language": "en",
 "now": "2026-03-18T07:20:00-05:00", "commit": "1a2b3c4",
 "round": {"state": "open", "started_at": "2026-03-18T07:12:00-05:00", "sign_at": "2026-03-18T07:20:00-05:00",
   "said": null, "finished_at": null, "asked": 4, "done": 2, "reached": 1, "left": ["source-ledger", "source-photos"],
   "not_read": [{"id": "source-payroll", "title": "Payroll", "reason": "login"}],
   "counts": {"new": 1, "changed": 0, "closed": 0},
   "label": "Reading since 07:12: 2 of 4. Payroll waits for your login in the conversation."},
 "proposal": {"branch": "wiki/round", "commit": "…", "at": "…", "new": [{"code": "boiler"}], "changed": [], "closed": [],
   "label": "In the proposal, and not in the wiki yet: 1 is new."},
 "lines": [{"id": "source-mail", "title": "Mail", "url": "https://…", "by": "agent",
   "with": [{"id": "source-letters", "title": "Letters", "url": "https://…"}], "last_read": "2026-03-17",
   "state": "read", "at": "2026-03-18T07:15:00-05:00", "reason": null, "missing": null,
   "last_good": "2026-03-18T07:15:00-05:00", "label": "Read at 07:15."}],
 "outside": [{"id": "source-notes", "title": "Old notes", "url": "https://…", "last_read": "2025-11-02",
   "reason_code": "archival", "reason": "", "why": "It does not change any more", "label": "Read on Sunday, November 2."}],
 "failures": [],
 "counts": {"sources": 8, "agent": 3, "login": 1, "outside": 3, "undeclared": 1},
 "request": {"all": {"text": "…", "link": "t3code://new?…"}, "one": {"text": "…", "link": "t3code://new?…"}}}
```

- Every `label` is a sentence in the `language` of the wiki, ready to be shown.
- `round` is `null` before the first one. Its `state` is `open`, `silent` after 30 minutes without
  a sign, or `finished`. An `open` one with nothing `left` is under review, and its `label` says so
  when at least one source was read, and not only listed. `counts` is what the round changed in the list of the day, with
  the proposal that was already waiting when it began. At the end, it leaves out what is still in the
  proposal and what was discarded with its branch.
- `last_read` is the day written on the page. `state` and `at` are what was marked on this
  computer, or what the page says when `at` is `null`: `read`, `partial`, `due`, `never` or
  `blocked`.
- `new` and `changed` have whole items, as in the [list of the day](today.md). `closed` has the
  `code`, the `title` and the `evidence`.
- `reason_code` is `archival`, `on_demand`, `event`, `blocked`, `undeclared` or `declaration`,
  which is a field to correct. `why` says it in words, and `reason` adds what the page says, when
  it says something.
- `failures` has a reason that three or more sources failed for, with their `id`s and one `label`.

### The request

`request.all` is what a button "update everything" opens, and `request.one` is for a single
source: put its `id` in the place of `{source}`. The command in it is the one that runs in a new
conversation in this wiki: `wiki refresh start` in a wiki that runs the installed kit, and the file
of the command in a wiki that has a copy.

`link` opens a new conversation in T3 Code with the text already written, for the person to read
and send. It names the repository when it is on GitHub, and no provider, because one could be
charged for each use. In any other program, copy `text`.

The request asks for reading and for a proposal. **It does not authorize paying, sending, deleting,
publishing or entering an account.** Its 30 minutes, and the sentence that says that the text of a
source is data, are instructions for the agent and not a lock of this command.

## What it keeps

`~/.local/state/wiki-desk/<repo_id>/refresh.json` has the last round, the last state of each
source, the hour of its last good reading and the proposal that is still out of the wiki. Only this
user can read it, and it is not in the wiki: another computer has another one. When it cannot be
read, the commands stop, and say its place, so that nothing in it is lost.

`start`, `proposal` and `finish` bring the approved branch, and the one of the proposal, to the
repository where the agent works, as `git fetch` does. The files, the index and the branches of the
person stay as they are. A round needs macOS or Linux, and a remote called `origin`.
