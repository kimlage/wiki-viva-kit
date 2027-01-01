# Desk

`wiki desk` brings the [list of the day](today.md) and the work behind it together.
If you have configured [project areas](work.md#projects-across-the-desk), the page
opens on **Projects**. Otherwise it opens on the day, with one request and the
queue beside it. A wiki with a project catalogue can also open `#/projects`.

## Projects and deadlines

The home page groups projects by area and shows what is overdue or due today.
Open an area to see its other projects. Open a project for requests, work in
progress, changes since your last visit, next steps, connections and sources.
A task can link two projects when it belongs to one and its conversation to
another. Requests without a clear owner remain visible under **Unassigned**.

**Deadlines** filters the same requests by date. Search finds projects, requests
and tasks. Open **Work** directly from the top navigation. Portuguese users
see **Central** as the home title. With [direct replies](#reply-to-a-conversation)
enabled, eligible conversations and their delivery status appear on the home
page above the deadlines. An agent's request linked to a list item counts once. A possible
reply is a reason to check. **I already answered** sets the item aside for
review on this page, where you can restore it. It does not close a wiki item.

A card has two ways out. **Answer** records your choice in the wiki, and you can undo it.
[**Delegate**](#delegate) opens a conversation with the task and your words, for you to send.
Until you use one of them, what you write is a draft: this browser keeps it for 30 days, and the card
says that it is not in the wiki. When reading without a session, sign in to answer if the wiki allows it.
For an agent request, a wiki can also enable [direct replies](#reply-to-a-conversation). What you write for
one stays only in the window until you close or reload it, and the card says so. If the agent asks something
else meanwhile, its new card shows those words.

```bash
wiki desk --ref origin/main    # the approved pages
wiki desk                      # the files of this folder, as they are now
wiki desk --ref origin/main --export desk.html   # one file
```

Then open `http://127.0.0.1:8766/`. `--port` changes the port, `--root` the wiki
and `--data FILE` shows a saved `wiki today --json`. The live page starts in the language of
the wiki. Its language menu remembers the interface language on this device
for this wiki. It leaves authored content, generated requests and the wiki
configuration in their original language.

## Live updates

A visible Desk checks agent activity about every 2.5 seconds, including while
you are editing. A local change signal permits a new reading before the normal
cache expires. **Last successful reads** shows when each reader succeeded.
A partial reading can keep previously confirmed conversations with a warning.
With a project restriction the Desk drops unverified conversations instead.
It never uses an incomplete reading to authorize a direct reply.

A routine reread keeps the last successful result and its time visible.
`refreshing` means a replacement is in progress. A failed read or a result
older than 30 seconds shows a warning in the status control. Open it for
details. Sending always checks the conversation again. A change in the
set of permitted conversations invalidates the previous result immediately.

**Sync now** checks the wiki, activity and round status without starting an
agent or reading an external source. **Check sources** prepares the separate
[request for a source round](#the-state-of-the-sources). A request list dated
yesterday can still be the latest approved version. Check its date, the last
successful download and the activity reader separately.

In the project view, **Check sources** is available on the home screen
and in **Sources**. Item cards put the available answers before **Delegate**.
When the agent reader is off, **Work** still lists the wiki's active actions
and links to the [setup guide](work.md#where-it-looks).

## Delegate

**Delegate** opens a conversation in the program of the agents with the task already
written, as a draft. Nothing starts until the person reads it there and sends it.
It is off by default. On a trusted computer, turn on answers in the approved wiki
and name the program:

~~~yaml
today:
  answers: true
work:
  agents: t3-code          # also shows the conversations of each task
  executors: [t3-code]
~~~

Every task has the button: list items, actions, requests of an agent and the project
itself. What is written in the card goes first in the message, and then the task: its
question, reason, evidence, project, links and pages. The arrow beside the button shows
the other places: another project, or a conversation that already exists.

- **Where it opens.** In the T3 Code project of the repository of the task, by the
  `repositories` of its [project](work.md#projects-across-the-desk). Without one, in the project of the wiki. When
  T3 Code has neither, or a [reader scope](work.md#limit-the-local-reader) leaves both out, the
  draft opens without a project.
- **What does not fit.** A link of T3 Code 0.1.18 takes 8,000 characters. The whole pages
  of the task go to a file that only this user can read, in
  `~/.local/state/wiki-desk/<repo_id>/delegate/`, and the message says where it is. Files older
  than 30 days are removed at the next draft.
- **What never goes.** Text of yours that looks like a password or a code is refused, and the
  field keeps it. The same kind of text in a page is hidden in the file. A task that may ask for one tells the
  agent to leave signing in to the owner.
- **If the task changed** after the page was read, the draft is refused and the page is read again.
- **If the program does not open**, **Copy the message** has the same text.

The last line of the message, `wiki-viva: …`, says which task it is. While that line is in the
message, **Conversations of this task** lists the conversation, also after it is closed, for 30 days. A list
item shows them in its card. Other tasks show them with the places of the arrow.
It also puts the conversation in the project of the task, unless the
[configuration](work.md#projects-across-the-desk) says another one. Each new doubt can be delegated again,
to the same conversation or to a new one.

Delegating records nothing in the wiki and closes nothing. The message asks the agent to
propose changes to the source page, and not to pay, publish or decide for the owner. This is an
instruction and not a sandbox. Use the controls of the program of the agents for permissions.

The local service accepts **POST /delegate** with the same origin, session and JSON requirements
as answers. `{"op": "places", "project_id": …, "ref": …}` lists the `places` and the `talks` that came from the task, and `{"op": "draft", …, "to": …, "text": …}`
returns the address and the message. It starts nothing. Exported files do not have it.
Another program takes the same small interface: which projects it has, and how to open a draft.

## Reply to a conversation

Direct replies are off by default. Only enable them on a trusted computer where
the owner of the wiki also owns the T3 conversations. The project catalogue
groups local conversations. Set a [reader scope](work.md#limit-the-local-reader)
before enabling a reader that should see only selected projects.

Keep your project catalogue and existing configuration. In the same wiki, set
`today.answers: true`, `work.agents: t3-code` and `work.agent_replies: true`.
Follow [the requirements for answers](#what-it-needs) and restart the service.
The desktop [T3 command](https://t3.codes/docs/outside-agents#host-scripts-t3-thread)
must be available at `~/.t3/bin/t3` on the host. This feature uses the local T3
environment, including `T3CODE_HOME` when set.

1. Open a project and pick a text request from a conversation that finished its turn.
2. Type a reply. Review the destination, question and text. Use **Edit** to change it.
3. Choose **Send to T3** to start work in that conversation. A receipt means
   T3 accepted the message or queued it. Check the conversation for the outcome.

Only a single outstanding closing request in a main conversation assigned to a
project is eligible. Use T3 for live turns, child tasks, forms, permissions, private
codes and ambiguous requests. A message sent by the CLI has agent provenance in T3.
It cannot serve as proof of owner approval. It never writes a list answer or closes
a wiki action. The owner still approves consequential steps in their original context.

When T3 confirms delivery, the matching question leaves **Needs you** and
the pending counts. The Mac badge counts urgent wiki items and separate
agent requests that block work. **Agent replies** shows **Sent** and the delivery time.
The entry disappears when the agent reports completion. A later request
is a new question. A failed run shows as stalled. An unconfirmed delivery
stays pending with **Check delivery**.

The service checks the current request again and asks the host about the destination
before invoking `t3 thread send` once. It sends up to 4,000 UTF-8 bytes over stdin.
Avoid changing the conversation in another window while sending. T3 checks its
current state at send time and the CLI has no conditional send. If the receipt is
unclear, check the conversation directly. The Desk keeps an opaque marker and
delivery status in `~/.local/state/wiki-desk/.t3-replies/`, without the message
text. Wikis on this host that show the same request share this record, so
a second wiki cannot repeat a send. Distinct messages with the same timestamp
have separate receipts. An older marker that identifies only the timestamp
keeps the request visible with **Check delivery** and blocks resending.
The Desk never retries. To turn this off, remove `agent_replies` and
restart the service. Copy and open remain available.

## The Mac app

From the wiki, with Xcode Command Line Tools installed, run:

```bash
wiki desk --install --shortcut
```

Double-click **Wiki Viva** on the desktop. The app has its own dark window and its own WebKit
session. Closing the window keeps the app running. Click the Dock icon to bring it back. The
number on that icon counts the items in the overdue and today groups of the queue. Use ⌘R to
reload, ⌘[ to go back, ⌘+ and ⌘− to zoom, ⌘0 to reset and ⌘Q to quit. The menus follow the
language of the wiki. Use ⌘H to hide the app and ⌘M to minimize its window. **About**
shows the kit version installed with the app.

The command compiles Swift locally and signs the app ad hoc. It prints the location, normally
`/Applications/Wiki Viva.app`, or `~/Applications/Wiki Viva.app` without write access.
If the compiler is missing, run `xcode-select --install`.
On Linux, or without the compiler, use the service and `wiki desk --open` below.

For unattended updates, run `wiki desk --install` without `--shortcut` and keep the same
app name and location. The existing shortcut still works without reading the Desktop folder.
Finder can keep drawing the old icon on it after you change `desk_app.icon`. The command says when
the icon is new. Run it again with `--shortcut`, which makes the shortcut again in the same place.
Adding a shortcut, renaming or moving the app, and uninstalling it can require Desktop access.
Run these commands interactively. macOS may wait for your response to a permission dialog.
If you deny the read, the installer stops before replacing or removing the app.

The command installs only the app and optional shortcut. Use `--port` to choose another port.
On opening, the window reuses a desk for this wiki. If that desk stops, the window allows
about 20 seconds for a restart before taking over. A free port on first open needs no wait.
The app starts its own desk with the wiki, Python and kit recorded at installation. Keep them
available. If Python or the recorded kit is missing, run `wiki desk --install` again.
The app reads the local copy of the default branch of `origin` when available. Without
that branch or remote it reads the folder with recording disabled. If the remote has just
been added, fetch its default branch and reopen the desk.
If another service occupies the port, the window says so and retries. An open page rejects
a different wiki on that port and keeps drafts until the right wiki returns.
Closing the window keeps the app and its desk running. Quitting or losing the app ends
only the desk it started. A separately started desk keeps running.

With [answers enabled](#recording-answers), the app checks its session first. Only when needed,
a local helper passes a one-use code through a pipe to the window. WebKit returns the code only
to the requesting local page. When a session expires, the app signs in again without reloading,
leaving the question and draft open. If that fails, use **Sign in to answer**. Signing in never
submits an answer. A wiki with answers turned off stays read-only. The same single-user trust boundary
as for the browser applies. The app stays on the local desk. Links to HTTPS, T3, mail and phone
open outside. The app opens ordinary PDFs, images, audio, video, plain text and Markdown with
system viewers. Other local files are shown in Finder. Unsupported addresses get a warning.

To change the name and icon before installation, set these optional fields in `wiki.config.yaml`.
Use a square PNG, ideally 1024 by 1024, or a complete ICNS file inside the wiki. ICNS
keeps the individual drawings for each size.

```yaml
desk_app:
  name: My Desk
  icon: assets/desk.png
  mark: assets/small.png
```

The optional `mark` is a small square PNG for the page header and browser tab.
Choose public-facing artwork without private metadata. Use a file up to 32 KiB
under `assets/`, with letters, numbers, underscores and hyphens in its name.
Like the local app icon, it comes from the installation folder and its config
at startup, even with `--ref`. Restart the service to pick up changes. A missing
or unsupported file leaves the standard symbol in place. An export or a desk
started with `--data` uses the standard symbol.

If startup stops before the Mac window displays the list or its controls, choose
**Try again** or press **⌘R**. Both reload the page. Save any drafts before
reloading a working window. A later script error never reloads a draft automatically.

Quit and reinstall after changing the kit, wiki location or app name. The installer finds the
previous app by wiki identifier and moves its standard desktop shortcut. Other links stay where
they are. If the command names a custom shortcut, update its destination after a rename.
After an interruption, rerun the command. It restores a displaced bundle when there is no
installed app and cleans its own marked staging folder. If the marker or contents are
unrecognized, it stops and names the path for inspection.

Quit and run `wiki desk --uninstall` to remove the app and its standard shortcut. This keeps
the wiki, pending answers, sessions and independently started services. Use `wiki desk --forget`
to revoke sessions too.

For a windowless check as the owner, use the installed path printed by the command:

```bash
"/Applications/Wiki Viva.app/Contents/MacOS/Desk" --check
```

The check builds the same window and menus without making them visible. Its JSON reports
`app_version`, `page_version`, `contract_version`, `title`, `can_answer`, `badge`, `renewed`,
`errors` and `elapsed_ms`. `page_shown` means the window contains the page rather than the
connection panel. If the service has a different or missing window contract, the loaded page
stays usable and the badge and answer status are null. Page errors remain on the page.
The check may start its own desk and renew the session. It submits no answer. A read-only desk can
load successfully with `can_answer: false`. A connection or page failure exits nonzero.
For tests use a synthetic wiki, a separate home and port, and set `CFFIXED_USER_HOME` to that
home too so macOS keeps WebKit data separate.

## It only reads, unless answers are on

On the original day view, tapping an answer copies `code: answer`, to paste in the conversation with the
agent. That is all it does: nothing is sent, recorded or closed, and the page
says so. The items you copied stay marked in that browser only, with the time,
and the mark can be removed. What counts is the next reading of the wiki: the
deadline stays in sight beside the mark, and an item that comes back with another
one, that was put aside, or whose answer is already in the wiki, loses it and is
open again.

When the wiki already has an [answer](today.md#what-was-answered), the item shows
it, with what an agent did about it and the day the item comes back.

An item without a complete card shows its whole text and what is still to
prepare. The page never writes a recommendation that is not in the wiki.

With `today.answers: true` in the approved branch the page also
[records answers](#recording-answers).

## What is on the page

- **The item**, with its answers and four that serve any item: it is already
  done, do it for me, leave it until a day, no longer needed. Free words work
  too. Until the hour of an appointment its title leads, because the question is
  often about how it went; after that hour the question leads.
- **The queue**, with everything overdue or due today, and one square for each of
  the others. An item due now that did not fit in the short list is announced. So
  are an item that was put off and whose deadline has come, and a part of the wiki
  that could not be read, because it may hide an item. One that was answered and
  only waits for an agent is told without the color of an alarm. The page says above
  the queue how many are due. The phone adds the next hour of today, and so does a
  wider window when its item is not in the queue.
- **All of them**, with a search and filters by date and by area.
- **With others, snoozed, answered and resolved**, with how many of the answered
  ones wait for an agent, and two sections: **Work**, with the day
  each one was updated, and **Sources**, with the day each one was last read. In a wiki that
  says which program has its agents, **Work** is [another page](#what-the-agents-are-doing).
- **Check sources**, at the top of the day and of the sources, in a wiki where a source says who reads
  it. It is the [button of a round](#the-state-of-the-sources).
- **The request list date** describes the oldest configured request list. The
  service separately reports its last download and any approved changes missing
  from the displayed revision.
  An older text says when it was written.

| Key | What it does |
|---|---|
| `←` `→` or `J` `K` | Previous and next item |
| `1` to `9` | Go to that answer, and `Enter` records it. Where answers are only copied, choose it |
| `⌘` or `Ctrl` with `Enter` | Record what you wrote, also in the words that an answer asks for |
| `O` | Open the main link, or copy an address that a browser cannot open |
| `/` | Search |
| `Z` | Undo the answer just given, or remove the last mark |
| `Esc` | Go back |

## Which pages it reads

`--ref` reads a branch, tag or commit from the objects of the repository. The
branch, the index and the files of whoever is working there stay as they are.
The pages go to a private temporary folder, removed when the command stops, and
only what changed is read again. What the system cleans from that folder comes
back at the next reading. Nothing is fetched: `origin/main` is as new as
the last `git fetch` of this computer. With answers on, the service downloads the
branch into its own copy and reads that.

The visible page asks for the day every 30 seconds, on return and when the
local date changes. It retries a failed read sooner. An open item that
leaves the list stays on the screen with its draft, says so and records no answer, until
you go to another one. The rest of the list advances.
An outdated draft cannot be silently applied to a different item.

## What the agents are doing

With [`work.agents`](work.md#where-it-looks) in the configuration, the **Work** page shows what is
happening now, for whoever has many agents at work and wants to know in one look what waits
for them and what stopped. With areas, open the conversation or task from its project. The original day view still has a Work tab.

- **An island for each project**, always in the same place. Its [name, color and
  figure](work.md#how-each-project-looks) are the ones of the configuration, or the page chooses
  them. Each thing on it is a fact: a figure that moves is an agent at work, one that stands
  still waits, a box was delivered, a machine is a command that runs alone, a green stretch of the
  edge is something ready today, and an amber block waits for the person. An exclamation mark
  stands on a task that stopped by itself or failed.
- **What waits for you.** What holds up somebody's work comes whole and first. The rest is counted
  by its date, and each count opens the list of the day there.
- **What you asked** last in each project, and whether somebody took it or answered it.
- **What is ready today**, with a mark on what is newer than your last visit, what comes next and
  which project spends the most.

A project opens with its tasks. **Open the conversation** goes to the program of the agents. **Ask
for something** opens it with a request already written, such as «stop the task»: nothing is sent
until the person sends it there. The page never stops, repeats or answers anything by itself.

The activity reader follows the [live update cycle](#live-updates) across
views. Hidden windows stop polling. The next visible reading reconciles any
changes while away.

| Key | What it does |
|---|---|
| `1` to `9` | Open that project |
| `/` | Find a task, a request or something ready |
| `Esc` | Go back |

`/work.json` has its payload, [`work.v1`](work.md#the-payload), with the protections of the list.
One reading at a time serves all the windows. The conversations are read every time. The pages of the
wiki and the proposals on GitHub come from their last reading, of up to two minutes and of one
minute, and the next one is made beside it. The service reads the `work` section of the configuration
when it starts. With `--data` this address only exists with `--work FILE`, which shows a saved
`wiki work --json`. The exported file does not have this page.

## Recording answers

With `today.answers: true` in the approved branch, the service can put an answer
in the wiki in less than a minute, as [one line](today.md#what-was-answered) in the
name of the person that Git has. **It records a choice. It does not authorize
paying, sending, deleting or publishing.** It is off by default.

```bash
wiki desk --ref origin/main    # the service
wiki desk --open               # opens the page, able to answer
wiki desk --forget             # revoke every app and browser session
```

An answer is first kept in `~/.local/state/wiki-desk/<repo_id>/`, which only this
user can read. It goes 20 seconds after the last answer, or 60 after the first,
and what was waiting when the computer slept or the service stopped goes when they
are back. The service has a whole copy of the approved branch there, and reads the
page from it. That copy, `wiki.git`, has nothing of its own. When it is gone, or any
part of it cannot be read, the service downloads it again by itself, and the answers
that wait go after that. Meanwhile the page shows what the last `git fetch` of this
computer brought, says that the list may be old, and tries the copy again at every
reading. The first time, while the copy is on its way, it says that it is getting the
newest list. A link or a file in the place of that copy is never written or removed: the
service sends nothing, and says what to take away. The service writes each answer on top of the
latest commit, checks that nothing but answers changes, and pushes one commit without
force. An answer counts as recorded only after the branch is downloaded again with it.
The folder, the branch and the index of whoever works in the wiki are never touched.

- If the item changed or closed meanwhile, that answer does not go in, and the others do.
- If the branch moved, the service starts again on top of it, up to five times.
- Without the network it waits longer each time. When the password of Git or the
  protection of the branch refuses it, it stops and says why.
- A push may go in after its connection was lost. Its answer is looked for in the
  branch before it is sent again or forgotten. To undo one of those waits until the
  branch has it or goes on without it, for ten minutes at most, and the page says so.
- What looks like a password, a code, a key or the number of a card is refused before it
  reaches the disk. The code of an order, a product, a client, a booking or a flight is not
  one of them, unless the same line says that it opens something or has a door, a gate, a
  lock or the wifi in it. In doubt the service refuses, because what goes into the history
  does not come out: another ordinary sentence with one of these words and a number may be
  refused, and can be written in another way. When the question itself asks for one, any
  word with a digit and four or more letters is refused, unless it is a date, an hour, a price,
  an address or the number of a pull request or an issue. A question about the work, such as
  "Renew the token?", does not ask for it. A password made only of ordinary words may look like
  any other answer, so never write one there.
- An answer can be taken back until an agent handles it, with one more commit. When it
  is too late, the page says so. That commit takes the line out of the page, but the
  text stays in the history of the repository, so never write there what nobody may see.

### What the owner sees

| When | What the page says |
|---|---|
| Something is written, and not sent | «Draft kept in this browser. It is not in the wiki.» It stays there for 30 days, or only in the window when the item may ask for a password |
| The answer is given | The card says **You answered**, with the answer and «Recording in the wiki…», and **Undo** |
| It is in the approved branch | «Recorded in the wiki at 07:12. For the next round of the agents.», with **Undo** until an agent handles it |
| The question changed after it was read | «The question changed after you read it.» The draft stays, and can only be sent after **I read it** |
| It could not be sent | The reason, with the text kept, **Try again** and **Copy** |
| The service does not answer | «Your answer was not saved.» Each one stays in the open page until you send it again or discard it, and the browser asks before that page closes |
| The item changed | «The item changed. Your answer did not go in.» One tap confirms it for the item as it is now. **Try again** never does that by itself |
| It is too late to undo | «It could not be undone.», and why: an agent handled it, its item left the list, or two items may have it. The answer stays in the wiki |
| It looks like a password or a code | It says so. The text stays in the field, and nowhere else |

The top of the page counts the answers that are not in the wiki yet. **Answered**
says how many wait for an agent, and **Copy request** copies them to paste in a
conversation. «Do it for me», with what you wrote, and an item that is only the page of an
action are copied too, because an agent takes them from the conversation.

An app or browser session lasts 90 days. A plain browser visit without a session only
reads and copies. On macOS, `--open` respects `BROWSER` first. Otherwise, with a single
personal browser process, it uses the standard Mac open command. With several processes
it targets the oldest regular one without a test profile, automation, remote debugging
or headless flags. This may require approval in **System Settings → Privacy & Security →
Automation**. If the browser is closed it starts a new instance. If it cannot identify
the right process, it gives the plain address for reading and withholds the sign-in page.

### What it needs

The service needs macOS or Linux, a remote called `origin`, the `user.name` and
`user.email` of Git, a way into the remote that asks nothing, and `--ref` with the
approved branch. Without one of them the page only reads, and says why. When `origin` has
another address for `git push`, the answers go there. They count as recorded when the
address of `git fetch` has them.

**Only the owner answers here.** Any program of the same user can pretend to be the
browser, because it can read the same files. An agent never answers on the desk,
opens it with `--open` or calls these addresses, even when asked to test it. It adds
a `Handled` line in a proposal.

**Use it on a computer that only one person uses.** `--open` trusts whatever answers at
the port of the desk. When the service is stopped, a program of another user of the same
computer could be there, take the code of `--open` and show a page of its own.

An independently started service can run without the window. Restart it after a change
to `today.answers` or to the kit.

### What the page asks for

`--open` leads the browser to `/#CODE`. The code works once, for 60 seconds, and
becomes the key of a session of 90 days. When no browser takes it in 45 seconds, the
command says so and ends with an error: run it again. The page keeps the key in `localStorage`
and sends it in the header `X-Desk-Session`. There is no cookie, because a browser
sends cookies to every port. Every POST is JSON up to 8 KB, with the `Origin` of the
page itself.

| Request | What it does |
|---|---|
| `POST /session` `{"code": "…"}` | Returns `{"session": "…"}` |
| `GET /answers.json?identity` | Only the wiki identifier, before sending the session or an answer |
| `GET /answers.json` | What is on its way, and whether this browser may answer |
| `POST /answers` | Keeps one answer |
| `POST /reply` with `reply_id` and `text` | With direct replies enabled, returns `repo_id` and `delivery` (`started` or `queued`). The service resolves the destination. Only eligible requests on the live day carry a `reply_id` and `reply_to`. An attempted request may instead show `delivery`, including `uncertain`. |
| `POST /answers/undo` `{"key": "…"}` | Takes one back |
| `POST /answers/retry` `{}` | Sends now, also after a problem that stopped it |

```json
{"key": "0b6f6b52-6f0e-4b43-9d0a-5a3f8a1c2d4e", "code": "paid-plan", "mark": "5f0c…-9a41…",
 "label": "Cancel", "day": null, "time": null, "text": "export the files first"}
```

`key` is a new UUID, so that the same request sent twice is one answer. `mark` is the
one of the item in `/today.json`. An answer has a `label`, a `text` of up to 2,000
characters, or both. `day` is `2026-03-20` and `time` is `17:40`. To put an item off,
the label is `Leave until`, `Dejar para` or `Deixar para`, with the `day`.

The other three return what `GET /answers.json` does:

```json
{"schema_version": "wiki_desk_answers.v1", "repo_id": "example", "read_only": null, "session": true,
 "commit": "1a2b3c4", "list": null, "waiting": 1, "problem": null,
 "how_to_read": "wiki today --answers --ref origin/main",
 "answers": [{"key": "0b6f6b52-6f0e-4b43-9d0a-5a3f8a1c2d4e", "code": "paid-plan", "title": "Paid plan",
   "label": "Cancel", "day": null, "time": null, "text": "export the files first", "at": "2026-03-18T07:12",
   "state": "saved", "problem": null, "in_wiki_at": null, "undo": true}]}
```

- `answers` has what is not in the wiki yet and what can still be undone, or could
  not be, in the order it was given. The last one of a `code` is the one that counts.
  `code` is the one that the item has now, also when an agent changed it.
- `state` is `saved` on this computer, `in_wiki`, `undoing`, or `refused` with a
  `problem`: `changed`, `gone` or `unplaced`. To confirm a refused answer, send it
  again with a new `key` and the present `mark`. To drop it, undo it.
- One that could not be undone is `in_wiki` with a `problem`: `handled`, `gone` or
  `unplaced`. To undo it once more puts the problem away, and changes nothing in the wiki.
- `waiting` counts what is still on its way. While it is not zero, ask again every
  few seconds. When `commit` is not the one in `content` of `/today.json`, the list
  has something new.
- `checking: true` means a download is pending. The previous revision remains
  readable. The visible page checks status again after three seconds and reads
  the day on completion, even when there are no pending answers.
- `list` is `null` when the list comes from the copy of the service. It is `downloading`
  while the first copy is on its way, and `old` when the copy could not be downloaded or
  read. The list is then the one of the last `git fetch`, and may be older than what this
  page already showed.
- `how_to_read` is the command that shows the answers of `main` in a terminal, by its
  name when the installed command started the desk, and by its path when it did not.
- `problem` is why the last try failed: `offline`, `busy`, `late`, `failed`,
  `credential`, `protected` or `off`, with a `message` in English. `late` is an answer that
  was undone and may still arrive. `stopped` says that it waits for the person to try
  again. It is `null` again when another try begins.
- `read_only` is why nobody can answer here, as `{"code", "message"}`: `not_approved`, `not_fetched`,
  `no_git`, `no_remote`, `no_identity`, `other_desk`, `state` or `system`.

`/today.json` already has the answers that are on their way, so an answered item
leaves the front at once. It waits up to two seconds for the approved branch, which
can be checked again 25 seconds after the last download attempt.

A refusal is `{"error": {"code": "…", "message": "…"}}`. For an answer: `secret`,
`changed`, `gone`, `action_only`, `past_day`, `too_long`, `repeated_key` or
`bad_request`. For undoing: `handled`, `gone` or `unknown`. For whoever asks: `no_session`,
`wrong_code`, `other_site` or `read_only`.

With answers off none of these addresses exist, and `/` does not load `answers.js`.

## The state of the sources

`GET /refresh.json` says when each source was last read, by whom, what is missing, and
how the round that reads them is going. It only reads and asks for no download. The
[Refresh guide](refresh.md#the-payload) has the payload. With `--data` there is no wiki to ask,
and the address only exists with `--refresh FILE`, which shows a saved `wiki_refresh.v1`.

When a page of a source says who reads it with `refresh_by`, the page of the desk has an
**Check sources** button at the top of the day and of the sources:

1. **Check sources** opens T3 Code with the request written, and the person sends it there. The page
   sends nothing. Where the link does not open, as on a phone, the request is copied, and the
   button and what the page says after it tell that.
2. A line tells the round in the words of the payload: how far it got, who waits for a login, that
   it is under review, **Continue** when it gives no sign, and its end. The end has a sign of warning
   when a source failed or none was read.
3. On the day, what is in the proposal and not in the wiki yet is marked **New**, **Changed** or
   **Closed**, with what is new in it. A changed item takes no answer until it is in the wiki. The mark
   leaves when the approved branch has the same item.
4. When the round ends, or the approved branch is another one, the page reads the list again. Until
   it comes, for up to 100 seconds, the marks at the top leave and the card of a changed or closed item
   keeps its notice. The next day read checks for an eligible download.
5. Nothing takes the text from who writes. A question that was open when its item changed stays with its
   text, and sends nothing while the change waits. Once it is in the wiki, the service refuses the answer,
   which was about the item as it was read, and the page offers to confirm it. When the item left the list, the page keeps it until the person ends.
6. **Sources** has each line with its last reading, the ones read together with it and **Update
   this one**, which leaves while a round reads. A reason that many sources failed for is one line at
   the top. The sources that the button does not read come at the end, with the reason. A source that a
   round read today counts as read today, also when it had nothing new.

The visible page checks round status every 10 seconds during a round or
just after a request, and every 15 seconds at rest. It can pick up a round
started elsewhere. Neither opening the page nor a new day starts a source
read. A failed check keeps the last result with its time.

## Who can open it

The service listens on `127.0.0.1` only, and there is no option to change that.
With answers off it answers GET for the page, its files, `/today.json`,
`/refresh.json` and `/work.json`, and nothing else.
It refuses another name in the `Host` header and a request that comes from
another site, so a page on the internet cannot read the list through your
browser. It keeps no record of what was opened. Other programs of the same
computer can read it while it is running, like any local service.

The exported file has the content of the wiki inside and is created readable by
you only. Treat it as a private page: to share it is to share the list. It loads
nothing from the network and shows the reading it was made from, with its date.

The page is described in [apps/wiki-desk](../../../apps/wiki-desk/README.md).
