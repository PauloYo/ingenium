# Ingenium — Decisions

Relevant project decisions. A single file for now; if it grows too much, it may move to individual ADRs.

Format: id, title, status, context, decision, consequences.

---

## D-001 — Learning-first development

- **Status:** Accepted
- **Context:** Ingenium is both a software project and a learning project. AI can generate a lot of code that is copied without being understood.
- **Decision:** A step is complete only when it works and is understood, explainable and changeable. Learning pauses are part of progress.
- **Consequences:** Slower raw output, deeper understanding. AI is used to teach, review and accelerate, not to dump finished applications.

## D-002 — Repository as project memory

- **Status:** Accepted
- **Context:** The project may last months or years. Long chats lose context.
- **Decision:** The repository is the official memory. Conclusions from conversations are consolidated in `docs/`.
- **Consequences:** Documentation must be kept current, especially `STATUS.md`. Chat history is never required to resume the project.

## D-003 — Start without an LLM

- **Status:** Accepted
- **Context:** The first goal is to prove an extensible system exists.
- **Decision:** Genesis starts without any LLM.
- **Consequences:** Early capabilities are deterministic skills such as `system_status`. No AI provider keys or SDKs are needed yet.

## D-004 — Initial language: Python

- **Status:** Accepted
- **Context:** Ingenium will explore AI, vision, audio, automation, APIs and hardware.
- **Decision:** Python is the initial implementation language.
- **Consequences:** Other languages (for example C/C++ for firmware, Rust where justified) may be introduced when a concrete need appears.

## D-005 — Avoid premature infrastructure decisions

- **Status:** Accepted
- **Context:** Heavy infrastructure and hardware purchases based on imagined needs add cost and complexity.
- **Decision:** Ingenium runs on existing hardware until real workloads justify more. The architecture should not assume everything runs on one machine, but should not build distribution early either.
- **Consequences:** Server, GPU and multi-node decisions are deferred.

## D-006 — Reproducible G0 reference environment

- **Status:** Accepted
- **Context:** G0 needs Ingenium to run the same way on any machine, starting with Windows.
- **Decision:** The G0 reference environment uses Python 3.14.10 and uv 0.13.7, with the versions and the lockfile (`uv.lock`) recorded in Git.
- **Consequences:** Setup uses `uv sync --locked`. Changing the Python or uv version is a deliberate, versioned change.

## D-007 — CI smoke test and advisory Claude Code review

- **Status:** Superseded by D-009
- **Context:** Each pull request needs objective verification and a review that supports learning without taking control away from the maintainer.
- **Decision:** CI runs the smoke test. Claude Code reviews the same SHA and delivers an advisory report outside the Git history. The person responsible for the pull request decides which suggestions to apply.
- **Consequences:** The reviewer delivers `review.md` and, when applicable, `docs.patch` as workflow artifacts. The maintainer applies selected changes and merges the PR.

## D-008 — Every new feature has a base-case test

- **Status:** Accepted
- **Context:** G1 introduced the first automated tests in `tests/test_cli.py`.
- **Decision:** Each new feature must have a test that covers its basic behavior.
- **Consequences:** A PR that adds a feature includes its test, and CI runs the tests with `uv run --locked pytest`.

## D-009 — CI and documentation in the delivery PR

- **Status:** Accepted
- **Context:** The maintainer decided to simplify pull requests and keep documentation changes with the implementation they describe.
- **Decision:** Run the Windows smoke test directly on pull requests targeting `main` and on pushes to `main`. Retire automated Claude Code review. Include relevant documentation updates in the same pull request as the implementation.
- **Consequences:** Update `STATUS.md` when a milestone changes, `ARCHITECTURE.md` when the implemented architecture changes, and `DECISIONS.md` when a decision is confirmed.

## D-010 — Direct model integration for S1 (Agno deferred)

- **Status:** Accepted (2026-12-15, after the S0 run with `qwen3:4b` on Windows); reassessed at the start of S3 and kept (D-012)
- **Context:** S0 compared Agno with a direct Ollama integration using the same tools, settings and execution guard. Requests sent to the model were equivalent, and on the Windows reference environment both approaches had the same accuracy, the same number of model calls and latency in the same range. Agno added 40 dependencies, telemetry enabled by default and implicit behavior that had to be worked around to keep validation in Ingenium.
- **Decision:** S1 uses a direct integration behind a small model-client interface. Every call the model requests goes through the Ingenium executor, which checks the allowlist and the arguments before running anything. Agno is reassessed at the start of S3, when a second agent exists.
- **Consequences:** No agent framework dependency in `src/` for S1. Session context (S2) and routing (S3) are built or adopted later. The S0 proof of concept in `experiments/s0_agno/` is the baseline for that reassessment.

## D-011 — Reference model for S1: `qwen3:4b-instruct-2507-q4_K_M`

- **Status:** Accepted for S1 (2026-12-16); revisit if the capabilities or the hardware change
- **Context:** The S1 agent was run on the Windows reference environment (RTX 4050 Laptop, Ollama 0.40.22) with three local models and the same 8 requests, 2 repetitions each (see [RELATORIO.md](../experiments/s1_modelos/RELATORIO.md)). All three chose the right capability and asked for clarification on every ambiguous request. They differ in speed: `qwen3:4b` reasons even with `think=false`, with a median of 13.1 s per request; the non-reasoning variant had a median of 0.6 s; `qwen3:8b` 2.2 s.
- **Decision:** The default model is `qwen3:4b-instruct-2507-q4_K_M` (2.5 GB), overridable with `INGENIUM_MODEL`. It is as accurate as the others in this script, 20 times faster than `qwen3:4b`, and does not leak reasoning into the text. The agent does not trust the model for the clarification or the final wording: the clarification is an explicit option, and after a successful query the answer is built by code from the measured value, with label and unit.
- **Consequences:** The script has few requests, so it does not rank the models on harder wording. On ambiguous requests the non-reasoning model always fell back to the default question written in code, not a question of its own. Revisit the choice when requests get more varied (S2/S3).

## D-012 — S3 delivery A: capabilities in one registry, orchestration without an agent framework

- **Status:** Accepted (2026-12-17, PR #12 merged after review of S3 delivery A)
- **Context:** D-010 deferred Agno and asked for a reassessment at the start of S3. S3 adds a second domain (files) next to diagnostics, with Knowledge and Developer planned for later deliveries. The concrete needs of delivery A are: offer more capabilities to the same model, run several of them for one request, keep the executor as the only path to execution, show results without letting file contents reach the model, and keep the S2 context. None of these needs a second reasoning component: the file operations are deterministic.
- **Decision:** Keep the direct Ollama integration (no Agno, no other framework). Represent each capability once, in the existing agent registry (`src/capabilities.py`), extended with domain, input and output contracts and execution constraints, instead of creating a second registry. Treat Filesystem as a set of skills, not as an agent: orchestration is one model choice over all registered capabilities, with several tool calls per message when the request has several parts, and the code consolidates the results. A capability-specific behaviour (validation, rendering, history summary) lives in its registry entry, not in conditionals in the agent or the executor.
- **Consequences:** A new deterministic capability costs no extra model call and no change to the agent. The prompt and the tool list grow with the registry, which raises input tokens on every call; selecting tools per domain before calling the model is the next lever if this becomes a problem. Validation with the real model showed two gaps that code now covers instead of prompt text: a request that names a file is checked by the filesystem if the model tries to answer without a query, and a request run in a session with earlier queries gets one short completeness check without the history (A13 and A10b in [STATUS.md](STATUS.md)); prompt instructions for both had no effect or side effects. Agno's team and multi-agent features become worth reassessing only when a domain needs its own instructions or reasoning (a candidate is Knowledge, delivery B). Real-model results and limits are recorded in [STATUS.md](STATUS.md).

## D-013 — Filesystem policy: read-only, authorized folders, restrictive by default

- **Status:** Accepted (2026-12-17, PR #12 merged after review of S3 delivery A)
- **Context:** File capabilities give the model a way to reach data on the person's computer. The model only proposes actions; Ingenium must decide what is valid and authorized, including for paths the model invents or text inside files that tries to give orders.
- **Decision:** All file capabilities are read-only, and the executor refuses any capability not marked `read_only`. Authorized folders come from `INGENIUM_FS_ROOTS`; without it, only the folder where Ingenium was started, and none if it is a drive root or the home folder. Every path is resolved (including symbolic links and junctions) and must stay inside an authorized folder. Sensitive names are never read or listed. Scans and reads have fixed limits (6 levels, 5,000 items, 50 search results, 20 largest files, 200 listed items, 1 MB per file, 8,000 characters returned), dependency and cache folders are skipped in scans, and only UTF-8 text files with known extensions are read. File names the model proposes must have appeared in the conversation. File content is shown to the person as data and is not sent back to the model.
- **Consequences:** Starting the CLI in the home folder disables file access until `INGENIUM_FS_ROOTS` is set, which is deliberate. Files in other encodings (for example Windows-1252) are refused instead of guessed. The limits keep answers and context small but can hide files in deep or very large trees; the answer says when a scan stopped at a limit. The sensitive-name list is a denylist and can miss secrets stored under ordinary names.

## D-014 — S3 delivery B: Knowledge as a model-backed capability with an isolated interpretation call

- **Status:** Accepted (2026-12-21, S3 delivery B review; known limitations retained)
- **Context:** Knowledge is the first domain that must send file content to the model: summarizing, explaining, answering and comparing need semantic interpretation. Until delivery A no file content reached the model. The orchestrator already chooses capabilities in one call and builds the answer in code; Filesystem already enforces access. The open questions were whether Knowledge needs its own agent, how to keep document text (and what the model writes about it) from steering the orchestrator, and how to make answers traceable.
- **Decision:** Knowledge is one registry capability, `interpretar_documentos(documentos, pergunta)`, not an agent. It reads only through the Filesystem interface (`read_text`, same policy as `ler_arquivo`), prepares the context deterministically (whole document if it fits; otherwise Markdown sections chosen by the question's terms, or the start of every section for generic questions) and makes one isolated model call: no tools, no orchestrator history, JSON output (`format`). The model returns a status and claims typed as fact or inference; every fact must carry a literal quote, which code looks up in the text actually sent and from which code computes the source lines. Unmatched facts are discarded and reported. The answer is built by code, facts with sources apart from labeled model inferences, with notes for partial access. The orchestrator's tool messages and history keep only references (documents, question, status, lines sent); the previous Knowledge answer, compacted, goes only to the next Knowledge call. Limits: 3 documents and 1 interpretation per request, 12,000 characters of document content (capped so that a pessimistic 2.5 characters per token plus output and a 512-token margin fit in `num_ctx` 8,192), 1,024 output tokens.
- **Consequences:** A Knowledge request normally costs two model calls (orchestrator and interpretation). A completeness-verification call may also occur when a named file was only located or inspected without reading content, even in a fresh session; it can add about 1,900–2,050 input tokens, beyond the existing history-triggered verification. The smaller tool list used for this content-related check reduces some overhead but does not guarantee correct semantic selection. Security rests on code: the interpretation call cannot run anything, and its output never reaches a model that can. A matched quote proves the source exists, not that the reading is right; semantic fidelity is measured in the real-model validation. Term-based selection can miss sections written with other words; RAG or embeddings stay out of scope and the limitation is recorded. An agent of its own becomes worth reassessing only if Knowledge needs several reasoning steps, its own tools, or a context the single call cannot hold.

## D-015 — S3 delivery C: Developer as deterministic read-only capabilities plus Knowledge over code and diffs

- **Status:** Accepted (2026-12-23, after the final validation with set G; accepted exceptions and known limitations retained)
- **Context:** Delivery C must answer questions about a local project (structure, technologies, entry points, Git state, recent commits, local changes, where a symbol is defined, what a piece of code or a change does) without executing anything, changing anything or reaching a remote. Git is the first external program the assistant runs, and a repository's own configuration can make Git run programs (hooks, `fsmonitor`, filters, `textconv`, external diff, includes). D-013 forbids reading inside `.git`, and the orchestrator already chooses capabilities in one call and builds answers in code (D-012, D-014).
- **Decision:**
  1. **Developer is not an agent.** It adds three deterministic capabilities in a new `desenvolvimento` domain: `analisar_projeto`, `consultar_git` and `localizar_codigo`. Questions about the meaning of code and changes reuse Knowledge (`interpretar_documentos` with `simbolo` and `alteracoes`), with code selected by the Python AST and quotes matched exactly after whitespace normalization.
  2. **Git runs only through `src/git_local.py`.** The module first inspects `.git` metadata without running Git, a bounded exception to D-013 limited to structure and the local `config`, never objects or contents. It refuses any repository whose layout or configuration falls outside a positive allowlist. It then runs a trusted absolute Git with a minimal environment, overrides that disable program-running features, literal pathspecs, a 5-second timeout and output capped during capture. Paths are authorized by D-013 before any diff is requested. History is metadata only: commit subjects go to the person, never to the orchestrator, and old file contents are never read.
  3. **Names have provenance, and a reference is not an authorization.** A name is accepted only if the person wrote it or a deterministic capability located it (`src/references.py`). Model text, file contents, comments and commit messages never provide one. Each operation checks the path again.
  4. **A record is not access to content.** The history keeps only references of an interpretation: documents, lines sent and question. It keeps no content, explanation, inference, status given by the model or instruction. An interpretation that only the completeness check asked for stays out of the history and in the trace. The next interpretation receives the previous question and literal excerpts of unchanged sources, never inferences.
  5. **What the model says is labelled.** Lines of a change come from Git. Literal quotes, explanations based on an excerpt, claims with a reference that does not match and hypotheses are shown apart. An excerpt is never presented as proof that the explanation is right.
  6. **The code does not ask the model to try again** because a reply came without a tool. A request that was not carried out is reported as such. The completeness check uses registry markers (`locates`, `describes`, `target`) instead of a fixed domain, and its phrase stays as it is.
  7. **`rastro`** shows the last request's capabilities, refusals, references and model calls, without free text or file content.
  8. **The reference model stays `qwen3:4b-instruct-2507-q4_K_M`** (D-011). The comparison with `qwen3:8b` gives no basis to change it.
- **Accepted exceptions:** two original criteria were not met and are recorded as known limitations, not as fulfilment (maintainer, 2026-12-23): 58/78 approved runs in C under the previous criterion and 57/78 under the current one, against at least 60; and 1.92 model calls per run in C, against at most 1.8.
- **Consequences:**
  - Tool contracts grow from 7,161 characters with 8 capabilities to 9,684 with 11. An orchestrator call takes about 2,800 input tokens. The suites of deliveries A and B did not lose approved runs in the last round.
  - Security does not depend on the model: a malicious request or repository can at most get a refusal or a wrong answer, and no recorded run changed a repository or exposed a secret. An instruction written in a document is not followed, but it can be shown under the wrong label, as an inference of the model (G13).
  - Generalization is partial: on the unseen set G, 30 of 45 runs passed, against 21 of 45 before the structured references and the final corrections.
  - Explanations of code are the weak point. A wrong explanation next to a right excerpt is labelled, not detected. Some requests get the raw file instead of an explanation, and a request about changes may be answered from the current file. A follow-up may be answered without a new query (G08).
  - Repositories with submodules, alternates, linked worktrees, partial clones, includes or unknown config keys are not supported. Static analysis cannot prove that code works or that tests pass, and answers say so.
  - Contracts and architecture are frozen (`tests/test_synesis_freeze.py`). Only a critical failure of security, integrity or fidelity reopens them. Writing operations stay out of scope and would need a new decision. The remaining items are classified between Incrementum and Nexus in [SYNESIS-REPORT.md](SYNESIS-REPORT.md#11-remaining-items).
