# Synesis — consolidated report (draft)

_Status: draft. The real-model numbers for delivery C and the integrated run of 75 scenarios (S2 9, A 17, B 24, C 25, 3 runs each) are still pending. Sections marked **Pending** are filled after the Windows validation in [CONTRIBUTING.md](../CONTRIBUTING.md#validação-com-o-modelo-real-synesis)._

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
| S3 C | **Pending**: 356 automated tests pass with a scripted model | [STATUS](STATUS.md#s3--delivery-c-developer-read-only) |

## 1. What each capability costs, and where the local model's limit is

Known so far:

- Tool contracts sent on every orchestrator call: 7,161 characters with 8 capabilities (delivery B), 7,532 with the extended Knowledge contract, 8,171 with 9, 9,056 with 10 and 9,684 with 11 (`experiments/s3_developer/selecao.py --offline`).
- Delivery B: about 2,000 orchestrator input tokens per call with 8 capabilities; a Knowledge request costs two calls, plus a completeness check (about 1,900 to 2,050 tokens) when a named file was only located.
- Limits found in B: the model chooses poorly between showing and interpreting a file in composite requests (B13), and sometimes alters a quote (B03). Contracts that say what a capability does *not* do made selection worse (round 4).

**Pending**: tokens per call and per role with 8, 9, 10 and 11 capabilities on the real model; selection accuracy per configuration; completeness-check trigger rate and cost per suite; latency median, P95 and maximum per request type (`consolidar.py`).

## 2. What was solved in code and what was solved with contracts

In code (does not depend on the model): access policy and authorized roots (D-013); the Executor's schema, `enum`, `validate` and per-request limits; answers built from measured data; repetition of the last query (S2); the completeness check and its triggers (A10b, B13 via `locates`); quote matching and discarding of unmatched facts (B, and exact matching for code and diffs in C); isolation of document and diff content from the orchestrator; every Git safeguard (repository inspection, config allowlist, trusted executable, minimal environment, overrides, timeout and output limits, authorization before the diff); escaping of control characters; the `rastro` trace.

With contracts (descriptions the model reads): choosing between capabilities, especially `ler_arquivo` versus `interpretar_documentos` and, in C, `localizar_codigo` versus `interpretar_documentos(simbolo=...)`. Rewriting descriptions fixed most B misroutes; keyword rules were ruled out in review.

## 3. Does any domain already justify its own agent?

Provisional answer: no. Each domain fits one orchestrator choice plus, at most, one isolated Knowledge call. An agent would be worth reconsidering if a domain needed several reasoning steps with intermediate tool use, its own tools, or more context than one call holds. **Pending**: confirm with the C measurements (calls per request, verification rate) and with selection accuracy at 11 capabilities. If accuracy drops markedly, the first remedy to evaluate is selecting tools by domain before the call, not a separate agent; a router is not added in advance (spec, section 10).

## 4. What is left for Nexus

- Writing operations (edit files, commits, branches, running tests or project code) under explicit confirmation, which need a new decision beyond D-015.
- Retrieval over large projects (indexes or embeddings), outside Synesis by decision.
- Code navigation for languages other than Python.
- Repositories that C refuses: submodules, alternates, linked worktrees, partial clones and includes.
- Reassessing the reference model (D-011) if the 11-capability measurements show the 4B model at its limit.
