# Wiki Viva v11.3.0

The Desk follows work across views and while you edit a reply. **Sync now**
checks the local readers. **Check sources** prepares a separate request for
a source round. The list date, approved revision and successful reads have
separate labels. Incomplete readings no longer silently remove work or
authorize a reply. A restricted reader drops unverified material.

Open **Context and access** in a project to inspect its rules, tools,
processes and sources. With an executor enabled, **Resolve** prepares a
new request for a chosen destination. Review the exact text before starting
it. A conversation receipt confirms the handoff. The original wiki item
remains open until its outcome is recorded.

The live interface can switch between English, Spanish and Portuguese
without rewriting any wiki page.

## Upgrading

- Existing wikis keep their settings. No migration of pages, credentials or
  answers is required. Save drafts before replacing a window that is already open.
- To limit the local conversation reader, set
  [`work.agent_projects`](../guides/work.md#limit-the-local-reader) to the
  host project IDs permitted in this wiki. Omission retains the previous
  host-wide behavior. An empty list permits no projects.
- To start work from the Desk, follow [Resolve](https://github.com/kimlage/wiki-viva-kit/blob/v11.3.0/docs/references/guides/desk.md#resolve).
  This is a separate opt-in from replies. The first adapter uses the locally
  installed T3 Code CLI. No fork, custom frontend or change to T3 updates is required.
- Use `guide_contexts` on a catalogue project to share named guides without
  changing ownership of items or sharing the other project's sources.
- Roll back configuration and the kit pin together. Older kits reject unknown
  configuration keys. Restore the earlier settings before running one.
