# Ingenium — Status

_Where are we now? Read this first when resuming the project._

## Current phase

**Genesis — complete (G0 to G4). Synesis — S0 complete (Agno evaluated, D-010 accepted); S1 next.**

## What works

- G0 established the Windows reference environment with Python 3.14.10 and uv 0.13.7.
- G1 added a terminal loop for text commands. The CLI ignores blank input and exits on `exit` or end of input.
- G2 added `status`, which reports CPU usage, memory, and uptime. The system metrics are collected in `src/skills/status.py`.
- G3 added a command registry (`src/registry.py`) and a second skill, `help`, which lists the registered commands. `status` moved to the registry, and the CLI loop no longer names individual commands.
- G4 validated the whole path on Windows: install with `uv`, run `help`, `status` and `exit` in one session, and extend the CLI with a new command. Details below.
- The CI workflow runs the Windows smoke test on pull requests targeting `main` and on pushes to `main`. Submit relevant documentation updates in the same pull request as the implementation. See D-009 in [DECISIONS.md](DECISIONS.md).

## G4 validation result

Environment: the Windows job of the CI (`windows-latest`, Windows Server 2025 image, Python 3.14.10 from `.python-version`, uv 0.13.7), starting from a fresh checkout of `main` at the G3 merge. The maintainer's local Windows folder was not used because it sits on an old branch; the reproduction script in [CONTRIBUTING.md](../CONTRIBUTING.md) lets the maintainer repeat the check locally.

| Check | Result |
| --- | --- |
| `uv sync --locked` and Python version check | Passed. |
| `help`, `status`, `exit` in one session | Passed. Listed `help`, `status` and `exit`, printed CPU, memory and uptime, exit code 0. |
| Test suite (`uv run --locked pytest`) | 6 tests passed on Windows (and on Linux). |
| Temporary command `ping` | Appeared in `help`, printed `pong`. Required one new file and one import line in `src/main.py`; `input_manager` and `main` did not change. |

The temporary command lived only in a draft pull request (#6), which was closed without merging.

### Difficulties found

- Adding a skill needs an import line in `src/main.py`, otherwise the module is never loaded and the command is not registered. It was documented only in ARCHITECTURE; it is now a step in "Adicionar um comando" in CONTRIBUTING.
- `uv` must be exactly 0.13.7 (`required-version`); any other version makes `uv sync --locked` fail. CONTRIBUTING now says so.
- Piping input in PowerShell works best with `PYTHONUTF8=1` because the output has accented characters. The validation script sets it.
- Commands cannot receive arguments yet: the loop matches the whole typed line against the registry.

## S0 — Agno evaluation

The proof of concept lives in [`experiments/s0_agno/`](../experiments/s0_agno/README.md) and is not production code. It runs the same three requests (memory, disk space, and an ambiguous one) through Agno and through a direct Ollama integration, with the same model settings, the same two read-only tools and the same execution guard. Full results and analysis: [RELATORIO.md](../experiments/s0_agno/RELATORIO.md).

Validated on the Windows reference environment (Ollama 0.40.22, `qwen3:4b` Q4_K_M fully on an RTX 4050 Laptop GPU, 5 repetitions per request and approach):

- The Ingenium executor rejected all 5 injected calls (unauthorized capability, CLI command outside the allowlist, wrong argument type, unexpected argument, nonexistent path) before running anything. The same check runs in `tests/test_s0.py` in the Windows CI.
- For memory and disk requests, both approaches chose the right tool and stated the requested metric (memory used, free disk space) with the value the tool returned in 10 of 10 runs each, with 2 model calls per request. The check also fails an answer that cites any number missing from the tool result, such as a correct total with a wrong usage value; the official run was re-evaluated with it from the raw JSON and did not change.
- For the ambiguous request, both asked for clarification only 1 time in 5 and otherwise assumed disk. This is a model and prompt limitation, not a framework difference.
- Latency ranged from 8.9 to 37.0 s per request across the 30 runs (direct 9.0 to 22.7 s, Agno 8.9 to 37.0 s), with medians in the same range. It is dominated by the model: `qwen3:4b` reasons even with `think=false`, and the reasoning leaks into the answer text. Agno's own overhead is about 10 ms.
- Agno adds 40 packages and about 70 MB, enables telemetry by default, sends tool results as Python `repr()` instead of JSON and reports failures as response text.

Recommendation: do not adopt Agno in S1. Use a direct integration behind a small model-client interface, keep the Ingenium executor as the only path to execution, and reassess Agno at the start of S3. Accepted as D-010 in [DECISIONS.md](DECISIONS.md).

## Next step

Start S1: move the executor and the structured diagnostics into `src/`, add the direct model client (stripping leaked reasoning), and design an explicit clarification strategy, since the prompt alone made a 4B model ask in only 1 of 5 ambiguous requests. Before settling on the reference model for S1, compare `qwen3:4b` with a non-reasoning variant or `qwen3:8b` using the S0 procedure. See [ROADMAP.md](ROADMAP.md) for the acceptance criteria and [Incrementum](BACKLOG.md) for improvements that can be picked up across phases.
