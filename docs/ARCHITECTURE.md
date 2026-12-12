# Ingenium Architecture

`src/main.py` is the current entry point. It prints `Ingenium ready.` once and reads commands at the `> ` prompt. The CLI ignores blank input, reports unknown commands, and exits on `exit` or end of input.

The CLI dispatches `status` to `src/skills/status.py`. The capability uses `psutil` to sample CPU usage over one second, read used and total memory, and obtain the system boot time. It prints CPU usage as a percentage, memory in GB, and uptime in hours and minutes.

`tests/test_cli.py` exercises the CLI in a subprocess. It covers repeated calls to `status`, unknown commands, blank input, and both ways of exiting.

See [STATUS.md](STATUS.md) for the current implementation state and [DECISIONS.md](DECISIONS.md) for accepted project decisions.

> This document describes only what actually exists. Future direction belongs in [PROJECT.md](PROJECT.md) and [ROADMAP.md](ROADMAP.md).
