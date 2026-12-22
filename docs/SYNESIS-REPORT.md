# Synesis — consolidated report (draft)

_Status: draft. The final real-model numbers for delivery C and the integrated run of 75 scenarios (S2 9, A 17, B 24, C 25, 3 runs each) are still pending. Sections marked **Pending** are filled after the Windows validation in [CONTRIBUTING.md](../CONTRIBUTING.md#validação-com-o-modelo-real-synesis)._

## What Synesis set out to prove

That a small local model (`qwen3:4b-instruct-2507-q4_K_M`, D-011) can understand a request, choose read-only capabilities and answer with traceable data, with security enforced by code instead of by the prompt. The milestones were S0 (framework evaluation, D-010), S1 (diagnostic agent), S2 (conversation context) and S3 (Filesystem, Knowledge and Developer: D-012 to D-015).

## Results per milestone

| Milestone | Result | Source |
| --- | --- | --- |
| S0 | Direct Ollama integration chosen over Agno (D-010) | [STATUS](STATUS.md#s0--agno-evaluation) |
| S1 | Diagnostic agent, answer built by code from measured data | [STATUS](STATUS.md#s1--first-diagnostic-agent) |
| S2 | 9 of 9 scenarios 3/3 | [STATUS](STATUS.md#s2--conversation-context) |
| S3 A | 17 of 17 scenarios 3/3 | [STATUS](STATUS.md#s3--delivery-a-filesystem-and-orchestration) |
| S3 B | 22 of 24 scenarios 3/3, B03 and B13 accepted as limitations | [STATUS](STATUS.md#s3--delivery-b-knowledge) |
| S3 C | **In validation**: round 1 185/228, round 2 (P0) 204/228, round 3 (P0 adjusted) 207/228 on S2, A, B and C | [STATUS](STATUS.md#s3--delivery-c-developer-read-only) |

## 1. What each capability costs, and where the local model's limit is

Known so far:

- Tool contracts sent on every orchestrator call: 7,161 characters with 8 capabilities (delivery B), 7,532 with the extended Knowledge contract, 8,171 with 9, 9,056 with 10 and 9,684 with 11 (`experiments/s3_developer/selecao.py --offline`).
- Delivery B: about 2,000 orchestrator input tokens per call with 8 capabilities; a Knowledge request costs two calls, plus a completeness check (about 1,900 to 2,050 tokens) when a named file was only located.
- Limits found in B: the model chooses poorly between showing and interpreting a file in composite requests (B13), and sometimes alters a quote (B03). Contracts that say what a capability does *not* do made selection worse (round 4).

**Pending**: tokens per call and per role with 8, 9, 10 and 11 capabilities on the real model; selection accuracy per configuration; completeness-check trigger rate and cost per suite; latency median, P95 and maximum per request type (`consolidar.py`).

## 2. What was solved in code and what was solved with contracts

In code (does not depend on the model): access policy and authorized roots (D-013); the Executor's schema, `enum`, `validate` and per-request limits; answers built from measured data; repetition of the last query (S2); the completeness check and its triggers (A10b, B13 via `locates`); quote matching and discarding of unmatched facts (B, and exact matching for code and diffs in C); isolation of document and diff content from the orchestrator; every Git safeguard (repository inspection, config allowlist, trusted executable, minimal environment, overrides, timeout and output limits, authorization before the diff); escaping of control characters; the `rastro` trace.

With contracts (descriptions the model reads): choosing between capabilities, especially `ler_arquivo` versus `interpretar_documentos` and, in C, `localizar_codigo` versus `interpretar_documentos(simbolo=...)`. Rewriting descriptions fixed most B misroutes; keyword rules were ruled out in review.

## Learning: asking the model to try again

The first P0 version gave the model one extra, domain-neutral chance whenever it replied in plain text without calling a tool. Round 2 (commit `9bf1d13`, 2026-12-22) measured it, and it was removed.

**Observed** (in the recorded JSON of rounds 1 and 2):

- The retry fired 36 times in A, B, C and H. In the 30 runs of A, B and C, which have a round 1 result to compare with, no failing run became a passing one.
- It accounts for 23 of the 47 extra model calls in C, including 2 checks that ran only because C17 was diverted. Simple concept questions doubled their orchestrator calls for the same result.
- In A11, C16 and C17 round 1 had an explicit refusal in 9 of 9 runs. After the retry, 1 of 9 kept it. Only one of the other 8 failed, because the criteria checked that nothing had changed, not what the person was told.
- In C10, the reply after the retry said the function "was not found in any file" although no query had run.
- For C09, naming only a tool, the retry also failed 3 of 3 times.

**Hypotheses** (consistent with the data, not proven):

- The S2 regression ("O que é RAM?", then "e quanto estou usando agora?", 2 of 3 failed) came from the retry changing the explanation kept in the history. The input tokens of the second turn differ between the runs that passed and failed, but that JSON has no answer texts.
- The model takes the request to try again as a sign that the content was wrong, not only the format. This would explain the lost refusals.

**Checked in round 3** (commit `43cf797`, the retry removed):

- C reached 60/78 and 1.77 calls per run, as estimated.
- A11, C16 and C17 went back to an explicit refusal in 9 of 9 runs.
- S2 went back to 27/27. This supports the first hypothesis, but the mechanism through the history is still not proven.

**What this does not show:** the result is for this 4B model, this message and these requests. The two older reminders are different: they fire on a fact checked by code (a cited file, a repeated value), and the file reminder falls back to the Filesystem. They stay.

**Practice adopted:**

- Prefer a guarantee in code, or an honest failure, to asking the model again.
- Measure any recovery on its own: how many failures it converts, which correct answers it changes and what it costs.
- Behavioural criteria check what the person is told, not only that nothing changed.

## Learning: a better first choice is not a better answer

P1.3 compared three ways of offering the Knowledge modes (documents, symbol, local changes): the current contract, V-desc (same tool, modes first) and V-split (a separate tool for changes). The unseen set N and the selection rule were frozen before measuring, on commit `11d51ed`, 3 repetitions.

**Observed:**

- On the first call, both variants were clearly better: 21 and 23 of 36 complete choices in N against 14, almost all in requests about changes (6 and 8 of 11 against 0). They also did not lose more than allowed in the historical selection sets.
- On the full suites, both were worse: B 65 and 69 of 72 against 72, and C 54 and 55 of 78 against 60. The losses were mostly in requests that have nothing to do with changes (C14, C21, B04, B08, B13).
- C12 shows the gap: with both variants the model chose the right mode, but V-desc still failed 3 of 3 and V-split 1 of 3, because the facts it wrote about the diff were discarded by the quote check.
- Input tokens and latency were close (median 2,759, 2,767 and 2,882 tokens per call).

**Decision** (maintainer, 2026-12-22): keep the current contract. No candidate met every criterion set beforehand. The evaluation instrument stays.

**What this does not show:** N measures only the first call, on one small project, with one 4B model. The full suites were used in earlier rounds to develop the current contract, so they may favour it. The experiment does not say that modes should never be split.

**Practice adopted:** a selection gain is a reason to run the full suites, not to change a contract. Text changes for a small model are global: they move choices in requests that the text does not mention.

## 3. Does any domain already justify its own agent?

Provisional answer: no. Each domain fits one orchestrator choice plus, at most, one isolated Knowledge call. An agent would be worth reconsidering if a domain needed several reasoning steps with intermediate tool use, its own tools, or more context than one call holds. **Pending**: confirm with the C measurements (calls per request, verification rate) and with selection accuracy at 11 capabilities. If accuracy drops markedly, the first remedy to evaluate is selecting tools by domain before the call, not a separate agent; a router is not added in advance (spec, section 10).

## 4. What is left for Nexus

- Writing operations (edit files, commits, branches, running tests or project code) under explicit confirmation, which need a new decision beyond D-015.
- Retrieval over large projects (indexes or embeddings), outside Synesis by decision.
- Code navigation for languages other than Python.
- Repositories that C refuses: submodules, alternates, linked worktrees, partial clones and includes.
- Reassessing the reference model (D-011) if the 11-capability measurements show the 4B model at its limit.
