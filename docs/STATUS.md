# Ingenium — Status

_Where are we now? Read this first when resuming the project._

## Current phase

**Genesis — complete (G0 to G4).** The next phase is not defined yet; see the proposal below.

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

## Next step

Proposed first use case after Genesis: **quick notes**. Commands such as `note <text>` and `notes` would save and list short notes in a local file. It is a real daily need, needs no LLM, and exercises two things Genesis does not cover yet: commands with arguments and persistence between sessions. It would be the first milestone of the next phase, to be defined in [ROADMAP.md](ROADMAP.md) after the maintainer approves it.
