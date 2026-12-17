# Incrementum — Ingenium’s Evolution Backlog

Incrementum takes its name from the Latin word for growth or addition. The board records small new capabilities and improvements that can be delivered during Synesis or a later phase. The [roadmap](ROADMAP.md) defines what each phase must prove.

## Board

Use four states: **Inbox → Ready → In progress → Done**. Capture the idea in Inbox. Move it to Ready once there is an observable result and a reason to do it now. Record the PR at Done.

Review the board when planning a milestone, when blocked, or when a change already touches the relevant code. Pull an item when it solves a recurring problem, a dependency becomes ready, or the nearby change makes it cheaper to deliver. Keep the active milestone visible in [STATUS.md](STATUS.md).

| ID | Area | Improvement and expected result | When to pick it up | State |
| --- | --- | --- | --- | --- |
| EV-01 | CLI and UX | Add a startup locale option such as `--lang pt-BR` or `--lang en`. Use the selected language for welcomes, help descriptions, metric labels, and errors. Verify a complete session in each language. | A standalone UX improvement or the next change to CLI messages. | Inbox |
| EV-02 | CLI and UX | Evaluate localized aliases such as `ajuda` and `sair` alongside the existing command names. Document and test the aliases selected. | After EV-01, if typing localized names improves actual use. | Inbox |
| EV-03 | CLI | Support arguments on direct commands. Verify that a command can receive text and handle missing or invalid arguments. | When the first direct command needs input. | Inbox |
| EV-04 | Data | Persist the data or session context required by a concrete workflow. Test what survives closing and reopening Ingenium. Quick notes is one candidate and depends on EV-03 if exposed as `note <text>`. | When a workflow needs data across sessions. S2 only needs in-memory conversation context. | Inbox |
| EV-05 | CLI and automation | Run a registered command directly from PowerShell, return its result and exit. A script should be able to invoke diagnostics without starting an interactive session. | When a script or integration needs direct diagnostics. | Inbox |
| EV-06 | Architecture | Evaluate automatic skill discovery. Check that a skill can be added through the chosen registration mechanism and that the agent still receives only the actions it is allowed to request. | When explicit imports become a recurring burden. | Inbox |
| EV-07 | Model integration | Evaluate a provider-independent model client for local Ollama and remote GPT/Claude. Compare official APIs and supported CLI/SDK integration using existing subscriptions where permitted; verify authentication, terms, quotas, cost, privacy, tool-call compatibility and centralized execution. Start with manual provider selection and local default; assess automatic routing and multi-model collaboration separately after evidence. | When local model limitations justify a comparison, or after Synesis; do not expand the active S3 scope. | Inbox |

Use GitHub Issues for implementation discussions and link them from the board. If a visual board becomes useful, use GitHub Projects with the same four states and use this document as its index.
