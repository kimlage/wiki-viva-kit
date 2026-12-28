# Wiki Viva v9.6.0

The desk is now an app on the Mac, with a window and an icon of its own. The data of the list of
the day and of the work name the same projects.
The [changelog](../../../CHANGELOG.md#960) has more details.

## The Mac app

`wiki desk --install --shortcut` builds the app on the computer and puts a shortcut on the desktop.
The app opens the desk that is already running, or starts one while it is open. In a wiki that
records answers, it signs in by itself. The number on its icon counts what is overdue or due today.
The links that it knows open outside the window, in their usual apps. `wiki desk --uninstall` takes
the app out and keeps the answers. See [The Mac app](../guides/desk.md#the-mac-app).

`wiki desk --open` still opens a running desk in the browser, on Linux as before. On a Mac it now
uses the browser in `BROWSER`, or looks for the one of the person, and avoids an invisible one of an agent.

## One set of projects

A project can now have several conversations, folders, sources, repositories and items, and an area.
The data of the list of the day and of the work name the same project, and leave it empty when there
is no clear evidence. When the desk reads the agents, the data may also flag a possible reply of the
person, with the link. It is a hint, and closes nothing. **The page does not show these parts yet.**
See [Projects across the desk](../guides/work.md#projects-across-the-desk).

## What works better

- The list of the day opens without waiting for the conversations of the agents.
- A page that finds another wiki on its port stops the answers and keeps the draft.
- The name of what an agent is doing no longer shows a command that the desk recognizes.
- A long group of sources opens only on demand, and the names stay readable on a phone.

## Upgrading

Use the reviewed `v9.6.0` tag after publication, on a new branch of the wiki. The installed
command does not change.

**1. Take the version.** Without a copy of the kit:

```sh
wiki use v9.6.0
wiki check
```

**With a copy**, take this version with the sync, as in
[v9.3.0](wiki-viva-v9.3.0.md#keep-the-copy-and-take-this-version-with-the-sync), with the new tag.

**2. Correct the ids of the sources, when `wiki check` names one.** The `page_id` of a source now has
from 1 to 121 characters: lowercase letters from `a` to `z`, numbers, dots, dashes and underscores. It
starts with a letter or a number. An id with only numbers goes between quotes. Change the id also
where other pages name it, as in `source_refs` and `refresh_with`, and run `wiki check` again. A file
saved for `wiki desk --data --refresh` with such an id has to be made again.

**3. Commit and merge.** Without a copy, `wiki.lock` and the corrections. With a copy, the files that
the sync changed, `kit.lock` among them, and the corrections.

**4. Start the desk again**, when it runs by itself: update the folder of the wiki that it uses and
restart its service, or stop `wiki desk` and run the same command. Then reload the pages that were
open.

**5. Install the app, if you want it.** It needs a Mac with the Xcode Command Line Tools. Run this in
the folder where the wiki stays, and not in a temporary one, because the app keeps the address:

```sh
wiki desk --install --shortcut
```

If the desk uses another port, add `--port`. For another name or icon, write `desk_app` in
`wiki.config.yaml` before. After a later version of the kit, or when the folder of the wiki moves,
quit the app and install again.

**The projects** are optional. A `work.projects` from before keeps working. To group more than one
conversation, give the project an `id` and list what belongs to it.
