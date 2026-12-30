# Nexus — Hypothesis register

**Status:** exploration only. These are not implemented features, accepted architecture decisions, or commitments to delivery. See [NEXUS-FOUNDATIONS.md](NEXUS-FOUNDATIONS.md) for active scope.

## Lifecycle

Recorded → selected → protocol approved → evaluated → adopted / reformulated / deferred / discarded.

Selecting a hypothesis only authorizes design discussion; implementation requires the relevant gate. An evaluated hypothesis must cite reproducible evidence and limitations. A deferred item must record an explicit reason, owner, and revisit trigger. An adopted decision must link the relevant ADR and delivery; a discarded item must record why. Reformulation must preserve provenance and link the successor.

Review at each milestone, at N0.5 and at the final Nexus closure. No unresolved item may be left as an undocumented or forgotten idea: explicitly close it or transfer it to an identified successor roadmap/backlog with a reason and revisit trigger. Incrementum remains the cross-phase improvement backlog; do not duplicate its items as implementation tasks.

## Register (2026-12-29)

| ID | Hypothesis | State | Required evidence or revisit trigger |
| --- | --- | --- | --- |
| NX-H01 | Nodes represent discoverable resources through structural, functional and dynamic layers; conceptual Nodes may be useful. | Selected for design | Minimum contract, identity, integrity and resource separation; N0.2/A |
| NX-H02 | Typed relations support navigation and multidomain discovery. | Selected for design | Compare with flat/hierarchical catalogue; N0.2/A–C |
| NX-H03 | Bounded selective activation discovers relevant resources with less context or better accuracy. | Protocol approved for C (2026-12-30); gains untested | Cost, precision, errors, limits and fallback; [C protocol](NEXUS-N0-C-SELECTIVE-ACTIVATION.md); D–E remain unapproved |
| NX-H04 | An adaptive working field per activity caches references and selected resources separately from the actual model input. | Recorded | Compare cold start, reuse, domain changes, freshness, accumulated context and tokens |
| NX-H05 | Specialized logical networks (capabilities, knowledge, memory and cognition) can interconnect under shared governance. | Recorded | Demonstrate need beyond a single logically partitioned graph |
| NX-H06 | Persistent differentiated memory enables continuity, retrieval and consolidation across interactions. | Recorded | Concrete workflow, retention, provenance, isolation, freshness and recovery; relates to EV-04 |
| NX-H07 | An installed extension can be assimilated by discovering, understanding, associating, testing and consolidating its usage. | Recorded | Compare explicit registration vs learned associations; no automatic installation or execution |
| NX-H08 | Controlled structural plasticity can propose useful relations and reusable workflows. | Recorded | Verified outcomes, authorization, versioning and rollback; no inferred fact promoted automatically |
| NX-H09 | Qualify models by cognitive responsibility and escalate only when appropriate. | Recorded | Model × task benchmarks, compute, latency, correctness, privacy; relates to EV-07/EV-13 |
| NX-H10 | Better architecture can compensate for some limitations of smaller models. | Recorded | Factorial comparison of architecture × model; report actual capability limits |
| NX-H11 | A code graph can improve Developer's structural understanding. | Recorded | Separate experiment against search/AST baseline; relates to EV-09 |
| NX-H12 | Event intake, selective filtering and concurrent activity management can coordinate one logical Ingenium across user requests, jobs and sensors. | Recorded | Concrete workloads and isolation; prove coordination rather than assume central bottleneck |

## Working-field hypothesis (NX-H04)

The maintainer proposed direct access when a required capability and knowledge are known, with a progressively assembled working field that retains references and selected data for an activity. Distinguish the global network, the working field and the model's actual prompt. Do not create duplicate authoritative data. A cold start may cost more than subsequent interactions, but a cheap deterministic retrieval could reverse that expectation; measure rather than assume. Compare static, per-request dynamic, adaptive and hybrid approaches. Management by the LLM, deterministic policy or a hybrid is unresolved. The later decision of a single logical identity does not prohibit separate activity contexts; they must not become unrelated personalities.

Biological analogies (attention, distributed coordination, procedural habits and plasticity) inspire these hypotheses, but are not evidence of software efficiency.
