---
name: wiki-operation-compiler
description: Compile or review the living-wiki operation cockpit with current Git state, pending decisions, agent actions, source queues, stale contexts and validation links.
---

# Wiki Operation Compiler

Where the command `wiki` is not installed, see
[Start every session](../wiki-viva/SKILL.md#start-every-session).

## Workflow

1. Run `wiki operation-compile` to review the daily cockpit.
2. Run `wiki operational-pass` when the task needs source/action/context consolidation, next-step compilation, or cross-context backlog review.
3. Run `wiki input-stage` when root
   entity, input channels, source pages or source configs changed.
4. Review the top "Short-term memory" section first: review-now items, primary actions and latest updates are the resume surface.
5. Review decisions, actions, stale contexts, source queues, sources needing attention, input-stage warnings and problems/uncertainties.
6. Run the relevant compilers with `--write` when the compiled pages are correct. A wiki may
   keep a [short text](../../docs/references/guides/generated-pages.md) in one of these pages:
   leave it as it is, and only read what its command shows.
7. For the pages that have the contents, confirm the ones resolved by `WikiPaths.operation_page`,
   `WikiPaths.input_stage_page` and `WikiPaths.operational_pass_page`, with the
   intended `stale_after_days`.
8. Record relevant memory changes in the configured `WikiPaths.log_page`.
