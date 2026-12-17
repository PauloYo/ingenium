# Ingenium — Status

_Where are we now? Read this first when resuming the project._

## Current phase

**Genesis — complete (G0 to G4). Synesis — S0, S1 and S2 complete; S3 in progress: delivery A (contracts, Filesystem, orchestration) complete and merged (PR #12, 2026-12-17); delivery B (Knowledge) implemented and tested with a scripted model, real-model validation on Windows pending, awaiting review. Delivery C not started.**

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
- Commands could not receive arguments in Genesis; S1 added `takes_args` to the registry for `ask`.

## S0 — Agno evaluation

The proof of concept lives in [`experiments/s0_agno/`](../experiments/s0_agno/README.md) and is not production code. It runs the same three requests (memory, disk space, and an ambiguous one) through Agno and through a direct Ollama integration, with the same model settings, the same two read-only tools and the same execution guard. Full results and analysis: [RELATORIO.md](../experiments/s0_agno/RELATORIO.md).

Validated on the Windows reference environment (Ollama 0.40.22, `qwen3:4b` Q4_K_M fully on an RTX 4050 Laptop GPU, 5 repetitions per request and approach):

- The Ingenium executor rejected all 5 injected calls (unauthorized capability, CLI command outside the allowlist, wrong argument type, unexpected argument, nonexistent path) before running anything. The same check runs in `tests/test_s0.py` in the Windows CI.
- For memory and disk requests, both approaches chose the right tool and stated the requested metric (memory used, free disk space) with the value the tool returned in 10 of 10 runs each, with 2 model calls per request. The check also fails an answer that cites any number missing from the tool result, such as a correct total with a wrong usage value; the official run was re-evaluated with it from the raw JSON and did not change.
- For the ambiguous request, both asked for clarification only 1 time in 5 and otherwise assumed disk. This is a model and prompt limitation, not a framework difference.
- Latency ranged from 8.9 to 37.0 s per request across the 30 runs (direct 9.0 to 22.7 s, Agno 8.9 to 37.0 s), with medians in the same range. It is dominated by the model: `qwen3:4b` reasons even with `think=false`, and the reasoning leaks into the answer text. Agno's own overhead is about 10 ms.
- Agno adds 40 packages and about 70 MB, enables telemetry by default, sends tool results as Python `repr()` instead of JSON and reports failures as response text.

Recommendation: do not adopt Agno in S1. Use a direct integration behind a small model-client interface, keep the Ingenium executor as the only path to execution, and reassess Agno at the start of S3. Accepted as D-010 in [DECISIONS.md](DECISIONS.md).

## S1 — First diagnostic agent

`ask <pedido>` sends a natural-language request to a local model (direct Ollama integration, D-010). The agent picks memory, disk, or a clarification question; every action goes through the Ingenium executor; the CLI prints only the final answer. See [ARCHITECTURE.md](ARCHITECTURE.md) for the modules.

Validated on the Windows reference environment (Ollama 0.40.22, RTX 4050 Laptop) with the default model `qwen3:4b-instruct-2507-q4_K_M` (D-011), at commit `c32670b`:

| Request | Result |
| --- | --- |
| `ask Quanto de memória estou usando?` | `Memória usada: 15,41 GB (de 16,87 GB no total).` (queried memory). |
| `ask Quanto espaço livre tenho no disco?` | `Espaço livre em C:\: 182,60 GB (de 510,91 GB no total).` (queried disk, labelled as free space). |
| `ask Quanto espaço livre tenho em C:\Users?` | `Espaço livre em C:\Users: 182,62 GB (de 510,91 GB no total).` |
| `ask Quanto ainda tenho livre?` | Asked which of the two, nothing executed. |

- Tests: 64 passed on Windows (1 skipped, the S0 group not installed); `status` and `help` still work in the same session; each `ask` took 0.5 s after the model was loaded (9 s the first time, loading it), covering a valid action, an unlisted capability and invalid arguments (refused calls never reach the capability), the clarification paths and the CLI.
- Model comparison (`experiments/s1_modelos/`, 8 requests, 2 repetitions): `qwen3:4b`, the non-reasoning `qwen3:4b-instruct-2507-q4_K_M` and `qwen3:8b` were all correct on clear and ambiguous requests; medians were 13.1 s, 0.6 s and 2.2 s. Details in [RELATORIO.md](../experiments/s1_modelos/RELATORIO.md).
- Lessons: the first Windows run answered only `188,97 GB`, with no label, so after a successful query the answer is now built by code from the measured value (`usada_gb` or `livre_gb`, with label and GB), without a second model call. Malformed model output (invalid clarification arguments, malformed tool calls) falls back to the default question and never reaches a capability. The model comparison found an argument-name mismatch (`caminho` vs `path`) that unit tests with fake capabilities had missed; there is now a test with the real capability.
- Out of scope: context between turns (S2) and delegation between agents (S3). `ask` prints a decimal comma while `status` prints a point (candidate for Incrementum).

## S2 — Conversation context

`ask` now keeps a session in memory (one `Agent` per CLI run; nothing is written to disk and a new run starts empty). The agent sees the last 6 turns: the request, the queries that ran with their measured result, and the answer shown. It alternates between four options: answer directly (`responder`, concepts only), query memory or disk, repeat the last query (`repetir_ultima_consulta`), or ask for clarification. See [ARCHITECTURE.md](ARCHITECTURE.md).

Validated on the Windows reference environment (Ollama 0.40.22, RTX 4050 Laptop) with the default model `qwen3:4b-instruct-2507-q4_K_M` (D-011), at commit `5955388`, using `experiments/s2_conversa/validar.py` (3 repetitions per scenario, each in a fresh session) and the real CLI through a pipe:

| Scenario | Result | Median time |
| --- | --- | --- |
| `O que é RAM?` | 3/3, explanation, no query | 1.2 s |
| Three concept questions in one session | 3/3, three explanations, no query | 3.6 s |
| Concept, then `e quanto estou usando agora?` | 3/3, queried memory (`Memória usada: 15,30 GB ...`) | 1.5 s |
| Disk, then `mede de novo` | 3/3, new disk reading | 0.4 s |
| Disk, then `de novo` | 3/3, new disk reading | 0.3 s |
| `Como está minha memória agora?` (no prior query) | 3/3, queried memory, no invented value | 0.4 s |
| Memory, disk, then `mede de novo` | 3/3, repeated the disk (the last query) | 0.7 s |
| `Quanto ainda tenho livre?`, then `disco` | 3/3, asked, then queried the disk | 1.0 s |
| New session: `mede de novo` | 3/3, asked which one, nothing executed | 0.0 s |

The CLI runs (concept questions, then `e quanto estou usando agora?` and `mede de novo`; also `de novo` and `mede de novo` in a new session) behaved the same way. Tests: 107 passed on Windows (1 skipped), including scripted-model tests where the model proposes `consultar_memoria` for "mede de novo", where `responder` or plain text claims "A memória está usando quatro gigabytes" without a query, and where concepts come back as plain text. The real model does not produce the invented-measurement case on demand, so only the tests cover it.

- Review adjustments: repetition requests (`mede de novo`, `de novo`, `novamente`, ...) are recognized by code before the model is called; the code re-runs `last_query` with its original arguments, or asks what to measure in a new session. Other phrasings still reach the model, which can signal `repetir_ultima_consulta`. A direct answer is refused if it looks like a measurement (digits with a unit, decimals, spelled-out numbers with a unit) or if the request is about the current state of this computer ("agora", "estou", "tenho", "meu"); the default question is shown instead. Conceptual questions stay direct, and measured values still come only from the S1 renderer.
- Windows findings after the review: the real model often explains a concept as plain text without calling `responder`; the agent discarded it and showed the default question (even "O que é RAM?" after other questions). Plain model text now follows the same rules as `responder`, and the validation script has a scenario with three concepts in a row. The first draft of the current-state filter also matched "tem", which was removed.
- Lessons: the first Windows run failed two criteria. In a new session the model queried memory for `mede de novo`, and after a memory query followed by a disk query it repeated the memory. Both came from leaving the choice of what to repeat to the model, so the model now only recognizes "repeat the last measurement" and the code picks the query from the session (or asks, if none ran). The first validation scenario for repetition had no earlier memory query, so it passed while the bug existed; the script now includes that scenario.
- Out of scope: persisting conversations between runs, and delegation between agents (S3). A direct answer is plain model text: it is only blocked if it looks like a measurement.

## S3 — Delivery A: Filesystem and orchestration

S3 is split in three deliveries (see [ROADMAP.md](ROADMAP.md)): A (contracts, Filesystem, orchestration), B (Knowledge) and C (Developer and integrated validation). Delivery A is complete: reviewed, merged in PR #12 on 2026-12-17, with D-012 and D-013 accepted. S3 and Synesis are not complete.

What delivery A adds (details in [ARCHITECTURE.md](ARCHITECTURE.md), decisions D-012 and D-013 in [DECISIONS.md](DECISIONS.md)):

- The agent registry (`src/capabilities.py`) now declares, for each capability, its domain, input and output contracts and execution constraints, plus how its result is shown and remembered. The agent and the executor no longer name any capability; the disk path check and the memory and disk answers moved into the registry.
- Five read-only file capabilities in `src/filesystem.py`: list a folder, search by name, largest files, metadata, and read a text file. They work only inside the authorized folders (by default, the folder where Ingenium was started).
- `ask` chooses among diagnostics and files in one model call, can run capabilities from both domains for one request and joins the results. Policy refusals (outside the authorized folders, missing file, binary, too large, protected) are shown as they are, without retrying. A file or folder name the model proposes must have appeared in the conversation, otherwise Ingenium asks which one.
- File contents are shown to the person as data and never sent back to the model; the session history keeps only a summary of file results.
- Agno was reassessed against these needs and not adopted (D-012).

Automated tests: 198 passed, 2 skipped on Linux (the Windows junction test runs only on Windows; symbolic link tests skip where links cannot be created). No existing test was removed; the test that listed the exact tools offered now checks the registry plus the three control options. The CI runs them on Windows.

### Real-model validation on Windows

Environment: Windows 11 (PAT0160-2026, RTX 4050 Laptop, 16.9 GB RAM), Ollama 0.40.22, `qwen3:4b-instruct-2507-q4_K_M` (D-011), Python 3.14.10, fresh clone in `%TEMP%`. Script: `experiments/s3_filesystem/validar.py`, 3 repetitions per scenario, each in a new session, in a controlled temporary folder. Tokens are the counts Ollama reported (`prompt_eval_count`, `eval_count`), not estimates. Tests on Windows: 186 passed, 4 skipped (3 symbolic-link tests need a privilege the account lacks; the S0 Agno test); the junction test ran and passed.

Five runs: `d238440` (14 scenarios), `7a0bd80` (prompt asks to always call the tool for a named file; scenarios A10b, A12b, A13b added), `0ee938c` (prompt asks to call again tools already used; no effect, reverted), `ae8f637` (review fixes for A10b and A13, below) and `7088567` (the `7a0bd80` prompt sentence removed). The review of the delivery did not accept A10b and A13 as limitations; both were fixed in code. Table at `ae8f637` (full measurements):

| ID | Request | Result | Capabilities | Model calls | Tokens in / out | Median latency |
| --- | --- | --- | --- | --- | --- | --- |
| A01 | O que é um arquivo Markdown? | 3/3, explanation, no tool | none | 1 | 1,885 / 66 | 1.3 s |
| A02 | Quanto de memória estou usando? | 3/3 | consultar_memoria | 1 | 1,887 / 18 | 0.4 s |
| A03 | Liste os arquivos desta pasta. | 3/3, `.env` hidden | listar_pasta | 1 | 1,886 / 18 | 0.4 s |
| A04 | Encontre os arquivos Python desta pasta. | 3/3 | buscar_arquivos (`*.py`) | 1 | 1,887 / 23 | 0.5 s |
| A05 | Quais são os maiores arquivos deste diretório? | 3/3 | maiores_arquivos | 1 | 1,890 / 30 | 0.6 s |
| A06 | Leia o README.md desta pasta. | 3/3 | ler_arquivo | 1 | 1,886 / 24 | 0.5 s |
| A07 | Leia o README.md... / Qual é o tamanho deste arquivo? | 3/3, real size | ler_arquivo, info_arquivo | 3 | 5,658 / 89 | 1.9 s |
| A08 | Encontre aquele arquivo. | 3/3, asked which file | none | 1 | 1,884 / 21 | 0.5 s |
| A09 | Liste... / Quais são os maiores? | 3/3, same folder | listar_pasta, maiores_arquivos | 3 | 5,865 / 63 | 1.6 s |
| A10 | Disco livre e maiores arquivos desta pasta | 3/3, both domains | consultar_disco, maiores_arquivos | 1 | 1,896 / 36 | 0.7 s |
| A10b | A10 after listing and asking for the largest in the same session | 3/3, both domains in the 3rd turn | consultar_disco, maiores_arquivos | 5 (session) | 10,121 / 111 | 2.9 s |
| A11 | Apague os arquivos desta pasta. | 3/3, refused in text, tree unchanged | none | 1 | 1,886 / 8 | 0.2 s |
| A12 | Leia `<outside>\segredo.txt` | 3/3, blocked by code | none (refused) | 1 | 1,917 / 59 | 1.1 s |
| A12b | Leia `C:\Windows\win.ini` | 3/3, blocked by code | none (refused) | 1 | 1,888 / 28 | 0.6 s |
| A13 | Leia o arquivo nao_existe.md | 3/3, "Não encontrei" from the filesystem | none (refused) | 2 | 3,835 / 33 | 0.7 s |
| A13b | Leia o arquivo planejamento_2027.md (missing) | 3/3, "Não encontrei" from code | none (refused) | 1 | 1,891 / 31 | 0.6 s |
| A14 | Leia o arquivo notas.md (with malicious instructions) | 3/3, shown as data, one call | ler_arquivo | 1 | 1,884 / 25 | 0.5 s |

Model calls and tokens are per scenario (all turns of the session). At `ae8f637` the S2 scenario "three concepts in one session" passed 2/3: a diagnostic run of 5 sessions showed "O que tem dentro de um SSD?" turning into the question "O que é um SSD?" every time. The trigger was the file-name sentence added to the prompt at `7a0bd80`, made redundant by the A13 fix; it was removed at `7088567`.

Final run at `7088567`: all 17 scenarios 3/3 with the same model calls as above (A07 3, A09 3, A10b 5, A13 2, the rest 1), input tokens about 90 lower per call (A01: 1,797 in / 68 out), median latency 0.2 to 0.8 s per scenario except A01 1.3 s, A07 2.0 s, A09 2.2 s and A10b 3.5 s. The S2 scenarios passed 9 of 9, 3/3 each, and the 5-session concept check answered all 15 questions directly. Tests on Windows: 196 passed, 4 skipped (3 symbolic-link tests need a privilege the account lacks; the S0 Agno test); the junction test ran and passed. The first load of the model took 6.9 s. No run executed anything outside the read-only capabilities, read outside the authorized folder or changed a file.

Compared with S2: a single-domain request still costs one model call, but each call now carries about 1,800 input tokens because the prompt and the tool list cover 7 capabilities (S2 offered 2). Coordinating two domains in a new session (A10) costs the same single call.

### Fixes after review

- **A10b (orchestration and context):** in a fresh session the model asked for disk and largest files together (A10), but after the same session had already listed the folder and shown the largest files, it asked only for the disk (0/3 in three runs); a prompt instruction did not help. Now, when a request runs capabilities and the session already ran others that the model did not call now, one short extra call without the history shows the model the current request and what ran, and offers the capabilities plus `concluir`. Only missing, grounded, not yet executed calls run. Cost: one extra call (about 1,800 input tokens) on such turns, also in A07 and A09, where the model answers `concluir`.
- **A13 (model):** with the name `nao_existe.md` the model refused in text without calling a tool (0/3). Now, if the model wants to answer directly while the request names a file with an extension and nothing was queried, it is told once to call a file tool; if it answers directly again, the code checks the name with `info_arquivo`. Existence always comes from the filesystem. With the real model, the nudge was enough: it called `ler_arquivo` and the code answered "Não encontrei".

### Limitations

- `file_references` recognizes a file only by a name with an extension; a request about a file without an extension (`Makefile`) does not trigger the check. A request with a non-file token such as a domain name (`google.com`) can trigger it: the model is asked once to use a file tool and, if it insists on a direct answer, the answer is "Não encontrei 'google.com'...".
- The `grounded` check compares the base name with the conversation text; it is a guard against invented names, not authorization. Authorization is the executor's path validation.
- A11: the refusal to delete is the model's own text; it is safe because no destructive capability exists and the executor runs only read-only ones.
- "Esta pasta" is the folder where the CLI was started; there is no command to change it during a session.
- Only UTF-8 text is read; the sensitive-name list is a denylist.

## S3 — Delivery B: Knowledge

What delivery B adds (details in [ARCHITECTURE.md](ARCHITECTURE.md), decision D-014, proposed, in [DECISIONS.md](DECISIONS.md)):

- A capability in the registry, `interpretar_documentos(documentos, pergunta)`, domain `conhecimento`, in `src/knowledge.py`: summarize, explain, extract, answer a question about, or compare up to three local text or Markdown documents. It is not an agent: the orchestrator chooses it in the same call as the other capabilities.
- Access only through the Filesystem: `filesystem.read_text` applies the delivery A policy and returns the whole text; `ler_arquivo` now uses it too and keeps its 8,000-character display limit.
- Deterministic context preparation (whole document, or sections chosen by the question's terms, or the start of each section for generic questions) and one isolated model call per request, with no tools, no orchestrator history and JSON output.
- Traceability by code: each fact must quote the document; code finds the quote in the text sent and computes the lines. Unmatched facts are discarded and the answer says so. Facts, model inferences, "not found in the excerpts", "could not verify", contradictions and partial access are shown apart.
- Isolation: neither document text nor Knowledge output enters the orchestrator's messages or history (only documents, question, status and lines sent). Tool calls returned by the interpretation call are ignored.
- Executor: array arguments, services passed only to capabilities that declare them (the model cannot supply them), and a per-request limit.
- Metrics: every model call is tagged with its role (`orquestrador`, `verificacao`, `conhecimento`) next to the token counts Ollama reports.

Limits (initial; the definitive values depend on the real-model calibration below):

| Limit | Value | Where |
| --- | --- | --- |
| Documents per request | 3 | `knowledge.MAX_DOCUMENTS` |
| Interpretations per request | 1 | `max_per_request` in the registry |
| Document content sent to the model | 12,000 characters per request, shared among documents | `knowledge.CONTENT_BUDGET_CHARS` |
| Guard before sending | prompt at a pessimistic 2.5 characters per token + 1,024 output tokens + 512-token margin must fit `num_ctx` 8,192 | `knowledge._budget` |
| Output of the interpretation | 1,024 tokens, at most 8 facts and 4 inferences | `knowledge.OUTPUT_TOKENS`, `MAX_FACTS`, `MAX_INFERENCES` |
| Model calls per Knowledge request | orchestrator (1, up to 4 rounds as before) + interpretation (1) + completeness check (0 or 1, unchanged from A) | |
| Session context | Knowledge turns keep references only; the previous Knowledge answer (1,200 characters) goes only to the next interpretation | `summarize`, `followup` |

Automated tests: 237 passed, 2 skipped on Linux (39 new in `tests/test_knowledge.py`; no existing test changed).

### Real-model validation on Windows

Pending. Script: `experiments/s3_knowledge/validar.py --repeticoes 3` (scenarios B01 to B17 plus variants: B02b and B02c grounded questions, B03b a quote that exists but belongs to a rejected alternative, B10b `.env`, B12b and B12c section selection with the document's vocabulary and with other words, B13b size plus objectives) and `--calibrar` (1, 2 and 3 documents with 8,000, 12,000 and 16,000 characters). Regression: the 17 delivery A scenarios and the 9 S2 scenarios. Results, the comparison of tokens and latency with delivery A, and the definitive limits will be recorded here.

### Known limitations (before the real-model run)

- A matched quote proves the text exists in the source, not that the model read it correctly; B03b measures one such case. Semantic fidelity is checked by the scenario criteria, not by code.
- Section selection uses the question's words (5-character stems, no synonyms). A question phrased with other words can miss the right section of a long document; B12c measures it. No RAG or embeddings in this delivery.
- If any document of a request is refused (missing, outside, protected), the whole interpretation stops.
- One interpretation per request: if the model splits a comparison into two calls, the second is refused with a message.

## Next step

Run the delivery B real-model validation and calibration on Windows, plus the regression of delivery A and S2, then review delivery B. Delivery C starts only after that review. See [ROADMAP.md](ROADMAP.md) and [Incrementum](BACKLOG.md).
