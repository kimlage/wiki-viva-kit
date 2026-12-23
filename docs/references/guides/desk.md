# Desk

`scripts/wiki_desk.py` opens the [list of the day](today.md) as a local page:
one item at a time, with its question, why it matters now, what was already
checked, what the agent would do and the answers. The queue is beside it, by
date. It answers the owner who asks almost every day what is waiting, and wants
to decide without reading a report.

```bash
python3 scripts/wiki_desk.py --ref origin/main    # the approved pages
python3 scripts/wiki_desk.py                      # the files of this folder, as they are now
python3 scripts/wiki_desk.py --ref origin/main --export desk.html   # one file
```

Then open `http://127.0.0.1:8766/`. `--port` changes the port, `--root` the wiki
and `--data FILE` shows a saved `wiki_today.py --json`. The page is in the
`language` of the wiki.

## It only reads

Tapping an answer copies `code: answer`, to paste in the conversation with the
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

## What is on the page

- **The item**, with its answers and four that serve any item: it is already
  done, do it for me, leave it until a day, no longer needed. Free words work
  too. Until the hour of an appointment its title leads, because the question is
  often about how it went; after that hour the question leads.
- **The queue**, with everything overdue or due today, and one square for each of
  the others. An item due now that did not fit in the short list is announced.
  So are an item that was put off and whose deadline has come, and a part of the
  wiki that could not be read, because it may hide an item. The page says above
  the queue how many are due. The phone adds the next hour of today, and so does a
  wider window when its item is not in the queue.
- **All of them**, with a search and filters by date and by area.
- **With others, snoozed, answered and resolved**, with how many of the answered
  ones wait for an agent, and two sections: **Work**, with the day
  each one was updated, and **Sources**, with the day each one was last read.
- **The date of the content**, always. It stands out when it is not today's, and
  also when approved changes on this disk are missing from what is shown. When
  the reading is from another day, its date comes beside the date of the content.
  An older text says when it was written.

| Key | What it does |
|---|---|
| `←` `→` or `J` `K` | Previous and next item |
| `1` to `9` | Copy that answer |
| `O` | Open the main link, or copy an address that a browser cannot open |
| `/` | Search |
| `Z` | Remove the last mark |
| `Esc` | Go back |

## Which pages it reads

`--ref` reads a branch, tag or commit from the objects of the repository. The
branch, the index and the files of whoever is working there stay as they are.
The pages go to a private temporary folder, removed when the command stops, and
only what changed is read again. What the system cleans from that folder comes
back at the next reading. Nothing is fetched: `origin/main` is as new as
the last `git fetch` of this computer.

The service reads the wiki again for every request. The page asks again when you
come back to it, every ten minutes and when the day turns. A question that is
open stays open, with what you have written in it. If its item left the list
meanwhile, the new reading waits until you answer or close the question.

## Who can open it

The service listens on `127.0.0.1` only, and there is no option to change that.
It answers GET for the page, its five files and `/today.json`, and nothing else.
It refuses another name in the `Host` header and a request that comes from
another site, so a page on the internet cannot read the list through your
browser. It keeps no record of what was opened. Other programs of the same
computer can read it while it is running, like any local service.

The exported file has the content of the wiki inside and is created readable by
you only. Treat it as a private page: to share it is to share the list. It loads
nothing from the network and shows the reading it was made from, with its date.

The page is described in [apps/wiki-desk](../../../apps/wiki-desk/README.md).
