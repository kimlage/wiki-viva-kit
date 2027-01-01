# Wiki Viva v12.0.0

Every task on the Desk can now be delegated. **Delegate** opens a conversation in T3 Code,
in the project of the task, with the context and what you wrote already in the message.
Nothing starts until you send it there. The arrow beside the button shows other projects and the
conversations that already exist, with the ones that came from the task.

What is permanent is also simpler. **Answer** records your choice in the wiki with one tap,
and **Undo** takes it back. What you only typed is a draft, and the card says that it is not in
the wiki. The draft of a list item survives closing the page, unless the item is private. A draft that
went to T3 Code does not go along with the next answer. Nothing answers a question that changed until you
read it.

## Upgrading

This version removes **Resolve**, **Context and access** and the address `/operations`. **Delegate** never starts
an agent, so the review before starting is now the draft in T3 Code. Direct replies to a conversation
(`work.agent_replies: true`) stay as they were: you review them on the Desk, and **Send to T3** delivers them.

- `work.executors: [t3-code]` stays the same and turns on **Delegate**. It still needs `today.answers: true`.
- Local settings saved in **Context and access** are no longer read. Guidance that you want to
  keep belongs in the wiki pages of the project. The old files on the computer are not removed.
- A conversation started with **Resolve** may lose its project in **Work**. To keep it there, add it to the
  `conversations` of the project, in `work.projects`.
- A list answer has no review step. Use **Undo** if you tap by mistake.
- The links of an item say **Open link** when the wiki gives them no other name. The word
  `Resolve` in the pages of the wiki is still read in the same way.
- `work.v1` gains `delegated`. Programs that read it need no change.
- T3 Code 0.1.18 or newer opens the drafts. With an older one, use **Copy the message**.

Save drafts, update the kit and restart any separately managed Desk service. On a Mac, reinstall the app and
open it again. See the [Desk guide](../guides/desk.md#delegate).
