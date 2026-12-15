# Ingenium Architecture

`src/main.py` is the current entry point. It prints `Ingenium ready.` once and reads commands at the `> ` prompt. The CLI ignores blank input, reports unknown commands, and exits on `exit` or end of input.

Commands live in a registry: the `COMMANDS` dictionary in `src/registry.py` maps a command name to a function. A skill registers itself with the `@command("name")` decorator, and the first line of its docstring is its description. The CLI loop looks up the typed name in `COMMANDS` and calls the function, so adding a command does not change the loop. A new skill is a file in `src/skills/` plus one import line in `src/main.py` so that it registers on startup.

Two skills exist today:

- `status` (`src/skills/status.py`) uses `psutil` to sample CPU usage over one second, read used and total memory, and obtain the system boot time. It prints CPU usage as a percentage, memory in GB, and uptime in hours and minutes.
- `help` (`src/skills/help.py`) lists the commands in the registry with their descriptions, plus `exit`, which the loop handles itself.

`tests/test_cli.py` exercises the CLI in a subprocess. It covers repeated calls to `status`, `help`, both in the same session, unknown commands, blank input, and both ways of exiting.

`experiments/s0_agno/` holds the S0 proof of concept (Agno versus direct model integration). It is not loaded by the CLI; its execution guard is tested by `tests/test_s0.py`.

See [STATUS.md](STATUS.md) for the current implementation state and [DECISIONS.md](DECISIONS.md) for accepted project decisions.

> This document describes only what actually exists. Future direction belongs in [PROJECT.md](PROJECT.md) and [ROADMAP.md](ROADMAP.md).
