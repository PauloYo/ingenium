# Ingenium Architecture

`src/main.py` is the current entry point. It prints `Ingenium ready.` once and reads commands at the `> ` prompt. The CLI ignores blank input, reports unknown commands, and exits on `exit` or end of input.

Commands live in a registry: the `COMMANDS` dictionary in `src/registry.py` maps a command name to a function. A skill registers itself with the `@command("name")` decorator, and the first line of its docstring is its description. The CLI loop looks up the typed name in `COMMANDS` and calls the function, so adding a command does not change the loop. A new skill is a file in `src/skills/` plus one import line in `src/main.py` so that it registers on startup.

Three skills exist today:

- `status` (`src/skills/status.py`) uses `psutil` to sample CPU usage over one second, read used and total memory, and obtain the system boot time. It prints CPU usage as a percentage, memory in GB, and uptime in hours and minutes.
- `ask` (`src/skills/ask.py`) takes the rest of the line as a request (registered with `@command("ask", takes_args=True)`; other commands still need an exact match) and prints only the agent's final answer. A single `Agent` lives for the whole CLI run, so consecutive `ask` commands share context.
- `help` (`src/skills/help.py`) lists the commands in the registry with their descriptions, plus `exit`, which the loop handles itself.

The diagnostic agent (S1) is split in layers that do not know each other's internals:

- `src/diagnostics.py`: structured collection (`memory_info`, `disk_info`) returning dicts; used by `status` and by the agent.
- `src/capabilities.py`: the allowlist, with description and JSON schema of `consultar_memoria` and `consultar_disco`.
- `src/execution.py`: the `Executor`. It refuses unlisted capabilities, unexpected, missing or mistyped arguments and nonexistent paths before calling the capability, and logs each attempt. A failure inside a capability is returned to the model as an error.
- `src/model_client.py`: `OllamaClient.chat` (standard library, `/api/chat`), plus removal of leaked reasoning. It never runs anything. Default model `qwen3:4b-instruct-2507-q4_K_M` (D-011), overridable with `INGENIUM_MODEL`; host with `OLLAMA_HOST`.
- `src/agent.py`: the loop (at most 4 model calls). Clarification is an explicit option, `pedir_esclarecimento`, offered next to the two capabilities. Text with no query never becomes an answer with data, a clarification wins over capabilities in the same message, and after a successful query the answer is built by code from the measured field (`usada_gb` or `livre_gb`, with label and GB), so model wording never reaches the person with numbers and the model is not called again. The model only chooses the capability or asks for clarification. Malformed clarification arguments and tool calls are treated as invalid: the default question is shown or the call is refused.

Conversation context (S2) lives in `Agent`, in memory only: `history` holds the last 6 turns (request, executed queries with their measured result, shown answer) and `last_query` holds the last executed capability with its arguments. Each request sends the history to the model, so short follow-ups and answers to a clarification question can be understood. The model has four options: a direct answer (`responder`), a capability, `repetir_ultima_consulta` and `pedir_esclarecimento`. Repeating is decided by code: short requests such as `mede de novo` or `de novo` are matched by code before the model is called, other phrasings let the model signal `repetir_ultima_consulta`, and the code re-runs `last_query` through the executor (always a new reading), or asks what to measure when the session has none. A direct answer, whether through `responder` or as plain model text (the real model often skips the tool for concepts), is accepted only if it is short, has no number with a unit, decimal or spelled-out number with a unit, and the request is not about the current state of the computer (`agora`, `estou`, `tenho`, `meu`...); a measurement therefore reaches the person only from the S1 renderer after an executed query. Otherwise the default question is shown. Failed turns are not remembered. A new CLI run starts with no history.

`tests/test_agent.py` tests the executor, the agent (with a scripted model) and the real capabilities. `tests/test_conversation.py` covers the session behaviour with a scripted model. `tests/test_cli.py` exercises the CLI in a subprocess. It covers repeated calls to `status`, `help`, both in the same session, unknown commands, blank input, and both ways of exiting.

`experiments/s1_modelos/` holds the script and report of the S1 model comparison (needs a real Ollama). `experiments/s2_conversa/validar.py` runs the S2 acceptance scenarios against a real Ollama. `experiments/s0_agno/` holds the S0 proof of concept (Agno versus direct model integration). It is not loaded by the CLI; its execution guard is tested by `tests/test_s0.py`.

See [STATUS.md](STATUS.md) for the current implementation state and [DECISIONS.md](DECISIONS.md) for accepted project decisions.

> This document describes only what actually exists. Future direction belongs in [PROJECT.md](PROJECT.md) and [ROADMAP.md](ROADMAP.md).
