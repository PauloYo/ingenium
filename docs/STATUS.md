# Ingenium — Status

_Where are we now? Read this first when resuming the project._

## Current phase

**Genesis — complete (G0 to G4). Synesis — S0 in progress: proof of concept ready, run with the local model pending.** See [ROADMAP.md](ROADMAP.md) for the milestones.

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

The proof of concept lives in [`experiments/s0_agno/`](../experiments/s0_agno/README.md) and is not production code. It runs the same three requests (memory, disk space, and an ambiguous one) through Agno and through a direct Ollama integration, with the same model settings, the same two read-only tools and the same execution guard.

What was validated:

- The Ingenium executor rejects unauthorized calls and calls with invalid arguments before running anything (5 of 5 injected calls; covered by `tests/test_s0.py`, which runs in the Windows CI).
- Both approaches send equivalent requests to the model and need 2 model calls for a diagnostic and 1 for a clarification. Against a simulated model, both chose the right tool and quoted the real values in 60 of 60 runs.
- Agno adds about 10 ms per request, 40 packages and about 70 MB to the environment. It also enables telemetry by default, sends tool results as Python `repr()` instead of JSON, and reports failures as response text. See [RELATORIO.md](../experiments/s0_agno/RELATORIO.md).

What is pending: the run with a real local model on the Windows reference environment. The environment where the proof of concept was built cannot download Ollama models, so no real model has been run yet. The procedure is in the experiment README ("Roteiro no Windows").

Preliminary recommendation: do not adopt Agno in S1. Use a direct integration behind a small model-client interface, keep the Ingenium executor as the only path to execution, and reassess Agno at the start of S3. Proposed as D-010 in [DECISIONS.md](DECISIONS.md), to be confirmed after the real run.

## Next step

Run the S0 procedure on the Windows reference environment with a local model that supports tool calls, add the result to `experiments/s0_agno/resultados/`, and confirm or revise D-010. Then start S1 by moving the executor, the structured diagnostics and the chosen model client into `src/`. See [ROADMAP.md](ROADMAP.md) for the acceptance criteria and [Incrementum](BACKLOG.md) for improvements that can be picked up across phases.
