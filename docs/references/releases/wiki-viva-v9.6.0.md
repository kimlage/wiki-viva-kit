# Wiki Viva v9.6.0

The desk is now an app on the Mac, with a window and an icon of its own. The list of the day and
the work share the same projects.
The [changelog](../../../CHANGELOG.md#960) has every change.

## The Mac app

`wiki desk --install --shortcut` builds the app on the computer and puts a shortcut on the desktop.
The app opens the desk that is already running, or starts one while it is open. It signs in by
itself, and the number on its icon counts what is overdue or due today. Links open outside, in the
browser of the person. `wiki desk --uninstall` takes it out and keeps the answers. See
[The Mac app](../guides/desk.md#the-mac-app).

On Linux, or without the compiler of Apple, `wiki desk --open` stays as it was. On macOS it no
longer hands the sign-in page to an invisible browser of an agent.

## One set of projects

A project can now have several conversations, folders, sources, repositories and items, and an area.
The list of the day and the work name the same project, and say that they do not know when there is
no clear evidence. Both also say when the person wrote in a conversation after its question. This
version has the data. The page of the desk does not group by project yet. See
[Projects across the desk](../guides/work.md#projects-across-the-desk).

## What works better

- The list of the day opens without waiting for the conversations of the agents.
- An open page never sends an answer to another wiki that took its port, and keeps the draft.
- The name of what an agent is doing no longer shows a raw command.
- A long group of sources opens only on demand, and the names stay readable on a phone.

## Upgrading

Use the reviewed `v9.6.0` tag after publication, on a new branch of the wiki. The installed
command does not change.

**Without a copy of the kit:**

```sh
wiki use v9.6.0
wiki check
```

`wiki check` may now refuse a source whose `page_id` has a space, a capital letter or a sign of the
shell. Correct the id and its links in the same branch. **With a copy**, take this version with the
sync, as in [v9.3.0](wiki-viva-v9.3.0.md#keep-the-copy-and-take-this-version-with-the-sync), with
the new tag.

- **The desk that is running:** start its service again.
- **The app:** it needs a Mac with the Xcode Command Line Tools. Run
  `wiki desk --install --shortcut` in the wiki. If the desk uses another port, add `--port`. For
  another name or icon, write `desk_app` in `wiki.config.yaml` before. After a later version of the
  kit, install again, quit the app and open it.
- **The projects:** a `work.projects` from before keeps working. To group more than one conversation,
  give the project an `id` and list what belongs to it.
