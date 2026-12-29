# Wiki Viva v11.1.0

The Desk can send a reviewed text reply to the existing local T3 conversation
that asked for it. The owner sees the destination and the text before sending.
A receipt distinguishes a new turn, a queued message and an uncertain result.
A second click or a restart cannot repeat a dispatch for that request.

This is an optional connection for agent requests. List answers keep their
existing Git workflow. Copies, exports and wikis without the integration keep
their previous behavior. See [direct replies](../guides/desk.md#reply-to-a-conversation).

## Upgrading

No migration is required. To opt in, upgrade the kit first and then add
`agent_replies: true` under `work` in a wiki with project assignments,
`agents: t3-code` and `today.answers: true`. Use the local desktop CLI
with the thread commands available in T3 Code 0.1.18. Restart the Desk
service. Save any draft before quitting and reopening an older window.

To go back, remove the setting before switching to v11.0.0. Existing
receipts stay on this computer. T3 retains messages it has accepted.
