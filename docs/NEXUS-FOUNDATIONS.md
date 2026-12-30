# Nexus — Foundations (N0)

**Status:** N0.4-A completed as an isolated experiment and merged on 2026-12-29 (PR #17); N0.4-B accepted as an isolated experiment on 2026-12-30 following review and Windows validation; merged in PR #19 on 2026-12-30. C approved for isolated experimental implementation on 2026-12-30. The broader architecture remains an investigation, not an adopted production design.

## Purpose and baseline

Nexus investigates whether Ingenium can organize, discover and coordinate its resources more effectively without becoming dependent on large generative models. It is intentionally experimental, but the operational system must remain usable.

Synesis closed with PR #15 merged on 2026-12-24 (85dbb5db1c7a884836dd96232587b1f5fa88b987). Its implemented architecture, tests, results and accepted exceptions remain the baseline. See [SYNESIS-REPORT.md](SYNESIS-REPORT.md) and [DECISIONS.md](DECISIONS.md). Do not reopen Synesis to chase accepted exceptions.

N0.1 completed a static study of [CodeGraph](https://github.com/colbymchenry/codegraph) (6b9839fe13e62d8ea2836f49dbd043b0ef05b398) and [SpannerCG](https://github.com/cloudspannerecosystem/spannercg) (74ada9f2c3754b084ad21ba70c4278d1cb7e2ecc). Neither was run; their published savings are not Ingenium results. Useful directions are selective discovery, bounded traversal, provenance, freshness and separating tool calls from model calls. No dependency was adopted.

## Design direction agreed for investigation

- Ingenium is one persistent logical entity with cooperating central responsibilities and replaceable extensions. Sessions are interaction channels; tasks and events may be processed concurrently without separate identities. Persistence and concurrency implementations remain open.
- The system, not only the generative model, contributes to operational intelligence. Prefer deterministic processing where adequate, and consider models qualified for specific responsibilities later.
- Resource representation is separate from implementation and authorization. Discovery or activation never grants access or execution.
- Start with the anatomy, not the complete brain. The first experimental slice is a manageable, observable graph.

### Node layers (candidate to test)

| Logical layer | Responsibility |
| --- | --- |
| Structural | Identity, type, metadata and typed relationships |
| Functional | Reference to the real resource, where one exists; not a second copy of the executable or its data |
| Dynamic | Activation state and intensity, scoped to an activity or request rather than overwritten globally by concurrent work |

These are logical responsibilities, not a commitment to three classes, tables or services. The exact identity scheme, relationship semantics, storage, management interface and limits are to be specified in N0.2/N0.3. The central brain is a conceptual coordination boundary, not a requirement for a monolithic process. Input identification and filtering are future responsibilities to investigate, not present features.

## Progressive scope

| Step | Objective | Gate |
| --- | --- | --- |
| N0.1 | Reference research | Completed: static study, with limitations |
| N0.2 | Define Nodes, relationships, boundaries and alternatives | Approved for A, B and C only; later scopes remain open |
| N0.3 | Pre-register experiment and criteria | A protocol approved 2026-12-29; B protocol approved 2026-12-29; C protocol approved 2026-12-30 |
| N0.4-A | Experimental graph representation, isolated from production | Completed and merged; A01–A13 passed, A14 reported |
| N0.4-B | Graph management and observation | [Approved B contract](NEXUS-N0-B-GRAPH-MANAGEMENT.md); accepted and merged; no execution authority |
| N0.4-C | Bounded selective activation | [Approved C contract](NEXUS-N0-C-SELECTIVE-ACTIVATION.md); compare relevance and representation cost; implemented in isolation (PR #21), pending review and Windows validation |
| N0.4-D | Controlled experimental integration with Synesis | Preserve policy enforcement and regression baseline |
| N0.4-E | Comparative evaluation | Report quality, total tokens, context, calls, latency, cost and limitations |
| N0.5 | Review evidence; decide what to adopt, reformulate or discard | Maintainer approves decisions and revised roadmap |

Delivery A is complete as an isolated experiment (PR #17; Windows validation and review in [REVIEW-WINDOWS-20261229.md](../experiments/nexus/graph_core/results/REVIEW-WINDOWS-20261229.md)). B is accepted as an isolated experiment (see [Windows review](../experiments/nexus/graph_management/results/REVIEW-WINDOWS-20261230.md)); C is approved for isolated experiment implementation; D–E remain subject to their own approval. No new graph database, external service, persistent memory subsystem, model router, autonomous evolution, or visual UI is required by this direction.

## Invariants and controls

- Existing registry and executor remain authoritative in the operational baseline. A graph reference or relationship does not authorize an operation. Graph management modifies graph metadata only, not referenced resources.
- Treat external content and inferred relationships as untrusted; record provenance and distinguish observed or declared facts from proposals.
- Do not hide ambiguous results or fabricate relationships. Bound traversal and output; make failures visible.
- Compare against flat and simpler hierarchical discovery wherever applicable. Match information available to each arm; separate costs of graph construction, maintenance, discovery and inference.
- Preserve a clean operational baseline and use isolated experiments. No silent cloud fallback, permissions expansion, or automatic change to the production structure.
- Freeze criteria, scenarios and limitations before evaluation; test on reserved scenarios and report per-case failures. No claim of efficiency based on reduced tool calls alone.

## Documentation governance

[The hypothesis register](NEXUS-HYPOTHESES.md) records ideas outside the active scope. A hypothesis is not a requirement, architecture decision, or implemented feature. The [roadmap](ROADMAP.md) is the delivery plan, [status](STATUS.md) records actual progress, and confirmed architecture decisions belong in [DECISIONS.md](DECISIONS.md), with implemented changes in [ARCHITECTURE.md](ARCHITECTURE.md).

At each gate, record evidence, scope changes, and the next step. At the end of N0 and again at the end of Nexus, review every unresolved hypothesis and explicitly adopt, reformulate, defer with owner and trigger, or discard it with rationale. Do not silently abandon ideas in project history.

**Next step:** architectural review, CI and the maintainer's clean Windows validation of the [Selective Activation implementation](../experiments/nexus/selective_activation/RELATORIO.md) against the [approved contract](NEXUS-N0-C-SELECTIVE-ACTIVATION.md); D does not start before that gate. A and B are accepted only as experiments, not a production architecture. Later protocols remain open.
