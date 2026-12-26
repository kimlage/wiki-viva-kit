# Wiki Viva v9.5.0

This version shows what is happening. `wiki work` and the **Work** page of the desk say what waits
for the person, what the agents are doing in each project, what stopped by itself and what is
ready today. The desk also has an **Update** button: two taps, and an agent reads the sources again.
The [changelog](../../../CHANGELOG.md#950) has every change.

## Two new commands

- `wiki work` puts together the list of the day, the proposals on GitHub and the conversations of
  the agents on this computer. A part that could not be read says so, with the reason and the hour.
  It writes nothing and calls no model. See [Work](../guides/work.md).
- `wiki refresh` says when each source was last read, and keeps one round at a time of an agent that
  reads them again when the owner asks. Nothing runs by the clock. See
  [Refresh](../guides/refresh.md).

## In the desk

The **Work** page has an island for each project. It reads again by itself while somebody looks, and
opens a conversation with a request already written, which the person sends. The list of the day
stays the first page, as it was. See
[What the agents are doing](../guides/desk.md#what-the-agents-are-doing).

**Update** opens a conversation with the request written, and the person sends it. The page then
tells how the reading goes, who waits for a login and what is new, changed or closed in the
proposal. **Sources** says when each one was last read and why some are left out. See
[The state of the sources](../guides/desk.md#the-state-of-the-sources).

## What works better

- `wiki check` names a link to a section that its page does not have, with the most similar one.
- A push that is stopped by a secret says the file, the line and the kind. Code, settings and the
  names of guides are no longer taken for access codes.
- The buttons of `wiki web-server` work in a wiki without a copy of the kit.
- `wiki integration-check` never tells to clean the worktree of an agent that is active, nor to
  delete the branch that a site is published from.

## Upgrading

Use the reviewed `v9.5.0` tag after publication, on a new branch of the wiki. The installed
command does not change.

**Without a copy of the kit:**

```sh
wiki use v9.5.0
wiki check
```

`wiki check` may now name links to sections that changed their name. Correct them in the same
branch. **With a copy**, take this version with the sync, as in
[v9.3.0](wiki-viva-v9.3.0.md#keep-the-copy-and-take-this-version-with-the-sync), with the new tag.

Both new parts are off until the wiki asks for them:

- **The agents, and the Work page:** `work: {agents: t3-code}` in `wiki.config.yaml`. The names, the
  colors and the figures of the projects go in `work.projects`. Then start the service of the desk
  again.
- **The Update button and the round:** `refresh_by` on the page of each source that an agent may read, and
  `refresh_with` on one that is read together with another.
