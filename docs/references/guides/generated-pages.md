# The four generated pages

Four commands put together what is written in many pages. Without an option each one only
shows the result, and with `--write` it also keeps it in a page of the wiki:

| Command | What it shows | Where `wiki.config.yaml` has its page |
| --- | --- | --- |
| `wiki operation-compile` | What waits, what changed and the age of each context | `paths.operation_page` |
| `wiki source-registry` | The state, the date and the next review of each source | `paths.source_registry_page` |
| `wiki input-stage` | The channel, the lenses and the target pages of each source | `root_entity.input_stage_page` |
| `wiki operational-pass` | The sources, the actions, the doubts and the next steps, across the contexts | `paths.operational_pass_page` |

A wiki chooses, page by page, what it keeps in Git:

- **The contents.** This is the usual form. The page can be read in a browser, by whoever
  cannot run a command. It has to be written again in each change of what it shows, and
  `wiki check` refuses the change until then. Two changes that write it may conflict.
- **A short text**, with the command that shows the contents now. Nobody writes the page
  again, and the contents are never old. Whoever wants them has to run the command.

## Change a page to a short text

Keep the page in its place, so that the links to it still work:

```markdown
---
page_id: source-registry
page_type: source_registry
title: "Source registry"
context: system
visibility: private_self
updated_at: 2026-01-10
stale_after_days: 30
sources_policy: memoria_consolidada
gate: github_pr
sensitive_data_policy: private_sensitive_allowed
moc_parent: memories/index.md
stale_exempt: true
stale_exempt_reason: "This page only has the command that shows its contents."
---

# Source registry

<!-- wiki-viva:shown-by-command -->
The state, the date and the next review of each source are not kept here.
See them now with `wiki source-registry`.

In the browser, the [sources](../sources/index.md) say what each one is.
```

1. In the header, take `projection_inputs` and `collection` out and leave the other fields.
   Write `stale_exempt: true` and its reason, because this text does not get old.
2. In the body, write the mark `<!-- wiki-viva:shown-by-command -->` in a line of its own,
   and the command. The rest is yours, in the language of the wiki: what the page showed, and
   where to look in a browser. With less than three lines, `wiki check` may say that the page
   has almost nothing written. In a wiki with a copy of the kit, the command may have its path
   and the link of the file, in the same line.
3. Run `wiki check`. A page that only the generated one linked to has now no way to it, and
   the check names it: link to it from the page of its subject. This is common with a
   separate `source_config` page, so
   [join it to its source](default-open-source-process.md#rules-of-a-source) first.

`check.run` does not have to change. The check of the page accepts the short text, and does not
compare it nor run the command. It refuses one without the command, and one that still has
what the command wrote: the field `projection_inputs`, or a link with a `wiki-link-role`
comment after it. The mark would hide contents that nobody updates.

Also take the command of this page, with `--write`, out of the programs of the wiki that run
it, and out of the `--c3-command` list of the
[upgrade](wiki-viva-v8-downstream-upgrade.md#4-apply-c1-c2-and-explicit-c3). There it stops
with an error, and what comes after it does not run.

## What changes

- With `--write`, the command stops with an error, says why and writes nothing, also when
  only `--if-changed` or another format was asked for. Without it, it shows the contents of
  today, as in any wiki. The contents of `wiki operational-pass` end with how to see them
  again, and not with how to write the page.
- A proposal of the web cockpit leaves the page as it is. The view of the operations in
  that cockpit reads the file, so it has no sections there, and with a short text in the
  operation page the cockpit does not offer "Refresh home view".
- `wiki audit` does not ask for the date of today in the operation page.
- Only `wiki operation-compile`, when it writes its page, records by itself the point for
  taking care of it (`recompilar_pagina_antiga`, once a day, in `score-events.jsonl`). With a
  short text in the operation page, the wiki does not get this point any more.

To have the contents in the page again, take the line of the mark out and run the command
with `--write`.

The list of actions has a form of its own, with a fixed text: see the
[action queue](derived-action-queue.md).
