# Nexus N0.4-C — Selective Activation

**Status:** approved by Paulo on 2026-12-30 (decision card in the implementation thread); criteria C01–C12 unchanged. Neither this policy nor the experiment establishes a production decision.

## Question, scope and baseline

A represented resources and activities; B made the graph manageable. Both are accepted and merged experiments. C tests whether explicit activity-local signals can discover a small relevant candidate set by bounded propagation through typed relations, and whether adjacency indexing provides a worthwhile benefit relative to simpler representations.

Baseline: B-merged main `531d9eaeeefb099d1e3c09776444cf9f68ddda1a` (PR #19), including the approved B contract and [Windows acceptance](../experiments/nexus/graph_management/results/REVIEW-WINDOWS-20261230.md). Keep A and B unchanged where possible. No production changes; Python stdlib only. Suggested package `experiments/nexus/selective_activation/`, using only the public Graph Core/management APIs. No graph database, model call, real resource access, registry import, context construction, tool execution, persistence, concurrent coordination, learned edges, learning, model routing, GUI or Synesis integration. D and E require separate gates.

The experimental questions are distinct:
1. Does multihop selective navigation improve candidate relevance over a simple one-hop selector with the same signals?
2. Does indexed graph representation improve traversal cost relative to a flat edge-list implementation of the *same* policy?
3. When the resource is already explicitly known, is direct lookup sufficient? Do not force traversal in this case.

C does not test natural-language interpretation, actual prompt/token savings or cognitive quality. Input interpretation is deliberately external; supplied seed IDs are not inferred by a model. Scores are heuristics, not probabilities, resource permissions or evidence of correctness.

## Proposed conceptual interface

```mermaid
flowchart TD
  R[Activity and explicit input signal] --> Q{Known target IDs?}
  Q -->|yes| D[Direct ID lookup]
  Q -->|no| S[Explicit seed nodes]
  S --> P[Bounded typed propagation]
  D --> V[Ranked candidate view]
  P --> V
  V --> O[Trace, limits and unresolved status]
  V -. explicit lab publication .-> A[Existing activity-local Graph Core state]
```

Expose deterministic programmatic functions with JSON-compatible results; a small executable lab/demo may reuse B for inspection. Input is exactly one of (a) explicit known target IDs or (b) explicit seed IDs and strengths. Require an activity ID, use A ID validation rules, reject duplicate/unknown IDs and invalid configuration, no graph mutation on invalid request. Empty seeds return unresolved without traversal (no invented default). Known targets are explicitly supplied by caller; return validated existing eligible nodes directly, never infer them, never expand neighbors, never silently fall back when a known target is invalid. This is the fast path, not a model-driven classifier. Graph topology and resource references remain inert.

Eligible output candidates: nodes of kind `capability` with a non-null resource reference. Concepts and domains may carry activation but are not callable candidates. Rank by score descending, then stable node_id ascending. Return up to K (default 5); in direct mode return all explicitly requested eligible IDs up to a documented bound (max 5; reject excess, do not silently discard a required ID). No implicit execution or access.

Propagation is a read-only calculation returning a proposed activation field scoped by activity ID, scores, explanations and termination status. C's lab may explicitly publish a successful result through existing Graph Core activation methods into a **fresh** activity ID, declining one with existing records. Validate before publication, keep other activities and topology unchanged; no publication on invalid or budget-truncated calculation. Calculation itself never changes A/B state. Clearing the new activity via B removes it. Do not introduce a new persistent field/cache or concurrency contract.

## Candidate policy (freeze before evaluation)

This deliberately simple policy prioritizes reproducibility and debuggability over biological fidelity. It is a starting hypothesis, not an asserted best configuration.

Use integer strength units 1–1000 (1000 = 1.0), with result intensity = strength / 1000 in Graph Core's existing scale. Strict integer inputs (not bool); no change to A's numeric contract. Default seed strength 1000 when omitted; max 5 seeds. Each permitted directed traversal attenuates as `next = floor(current * percent / 100)`. Reject values outside the allowed range. Fixed policy:

| Stored relation | Travel from source→target | Travel from target→source |
| --- | ---: | ---: |
| belongs_to | 50% | 75% |
| depends_on | 85% | never |
| provides_context_to | never | 80% |

Rationale: travel up and down explicit organization with weaker upward signals; follow declared prerequisites, and find potential context providers from a target. Reverse directions for dependency and context delivery are not implied. All percentages are uncalibrated proposals. Declared and fixture edges both participate, with exact provenance returned in trace. No inferred or automatically created edges.

- Start by inserting seed states (depth 0) into a deterministic priority frontier. Pop highest strength, then lower depth, then node ID; choose a documented stable tie-break for equal-strength paths (canonical ordered sequence of edge IDs/directions).
- Track best strength for (node_id, depth), not merely node_id: a shallower arrival may still have a larger remaining hop budget. Discard inferior/duplicate states; skip stale frontier entries. Strict attenuation prevents cycle amplification. Cap hops; cycles may be traversed within bounds but cannot grow intensity. For each node, reported strength is the maximum discovered strength across depths/routes, not a sum. Ties choose shortest then canonical route. Explain seeds and traversed relations (including direction/provenance) for each reported node. No probabilistic or additive reinforcement in C.
- Default fixed operating settings: max depth 3, minimum strength 200 (inclusive), max expanded states 32, max evaluated incident edges 128, K 5. A state at max depth is scored but not expanded. Score eligible seeds as candidates too. Canonical edge iteration including direction; count every evaluated incident edge, including rejected directions; avoid double evaluation of the same incident edge within one expansion. On hitting a work budget while potential work remains, stop deterministically and label result partial (explicit reason); never present such a result as complete. Hops/threshold are policy limits; record their pruning counts, not failures. K limits candidates shown, not the traversal. Validate any test configuration within documented finite bounds (depth 0–4, floor 1–1000, expansions 1–128, evaluated edges 1–512, K 1–5); use frozen defaults for evaluation except explicitly declared stress/one-hop cases. No auto escalation or silent retry.
- Output: activity_id, mode, ordered activated nodes with strengths and best trace, ranked candidates, visited/expanded state counts, evaluated edges, materialized incident edges, threshold/direction/hop/budget pruning, termination reason, and unresolved (no eligible candidate) / partial flags. Output ordering deterministic; separate raw timings from deterministic content. No timestamps in traces/snapshots.
- A's public in/out API materializes and sorts all incident edges for a node. Edge-evaluation/expansion budgets bound scoring work, not adjacency materialization or total wall-clock/memory. Report materialized edges and costs explicitly, including high-degree hubs. Do not bypass private maps or add caches/indexes to hide this overhead; a hard bounded adjacency API is a later design question if evidence justifies it.

### Illustrative example (not a gold scenario)

Seed concept:repo at 1000. If cap:inspect provides_context_to concept:repo, the inverse permitted traversal proposes strength 800 for cap:inspect. If cap:inspect depends_on cap:read, its outgoing dependency proposes strength 680 for cap:read. A separate unrelated component receives nothing. This does not invoke either resource. Whether those nodes are truly relevant depends on the independent task labels in the experiment.

## Comparisons and evidence protocol

Freeze fixtures, scenario IDs, intended task requirements, explicit inputs and gold eligible candidate ID sets **before** running or tuning the implementation. Store the preregistration with the PR and maintain change history. Gold labels describe the requested task, not paths generated by the policy. No tuning on reserved cases. If a later policy is needed, preregister a new round and reserve fresh cases; preserve first-round failures.

Reuse A's fixture (17 nodes); add one synthetic test topology with multi-domain paths, misleading links, cycles, same-label nodes, dense hub and disconnected region. All data inert. At least 12 labelled discovery scenarios (6 development, 6 reserved), including actual one-hop and multihop needs, incorrect/missing seed, unrelated misleading path, ambiguous or competing seeds, cycles/hub/budget cutoff, no relevant resources and cross-domain task. Coverage can overlap. Include at least two direct known-ID checks separately. Explain label choices without deriving them solely from relation proximity. Report failure/partial cases even if aggregate looks good.

Comparison arms: identical descriptors, IDs, edge/provenance information, seeds, eligibility, tie-breaks and top-K cap wherever applicable.

| Arm | Question |
| --- | --- |
| Direct known-ID lookup | When a caller truly knows the target, no propagation. Test separately; not an oracle for other arms. |
| One-hop selector | Same score rules, same graph and seeds, depth at most 1, same top-K/budget. Minimal competing discovery policy. |
| Bounded multihop graph (candidate) | Proposed defaults. |
| Bounded multihop flat edge-list scan | Same algorithm and exact permitted transitions/ordering/limits; incident adjacency obtained by scanning the same flat edge list rather than using graph indexes. Assert identical ranked outputs/traces and decisions. Separately count full-list inspections/materialization; do not confuse logical evaluated-edge budget with physical scans. |
| Full eligible catalogue | Unranked reference of all eligible IDs; report size and coverage, not a top-K competitor. Cannot claim it has equal reading cost or that a model would choose correctly. |

For each labelled case record returned IDs, expected IDs, TP/FP/FN, candidate count, precision@K, recall@K, exact-set success, unresolved and partial flags, mode, work counts and per-case failures. Define precision/recall on empty gold or empty result explicitly (report N/A where denominator zero; report correct no-result separately); no silent exclusion. Report development and reserved separately, with aggregate and per-case. No guaranteed improvement threshold: negative evidence is an acceptable research result; implementation correctness and honest evidence are mandatory. No token-saving claim based on candidate counts.

Measure cost on both representations using fixed seed synthetic workloads with 11, 50, 100, 500 eligible resource descriptors plus supporting nodes; publish actual nodes/edges, topology/density, generator seed, configuration, workload fingerprint, query set, versions, identical data. Report build/preparation time, discovery latency (median and dispersion), approximate memory with documented method, examined/materialized edges and output size. Use warm-up and at least 30 measured repetitions per size/arm; alternate order where applicable; distinguish cold/warm preparation and avoid including fixture construction in per-query latency. Separate memory overhead of graph indexes and flat data (don't count both representation copies for one arm). Run on same machine/process conditions; no claim from isolated timing differences. If workload or environment is unsuitable, report it and do not silently substitute.

## Proposed acceptance criteria (pre-register before coding)

| ID | Observable acceptance |
| --- | --- |
| C01 | Explicit known-ID fast path finds eligible targets with no traversal; invalid/missing/noneligible IDs rejected, empty discovery input unresolved; no model or inferred seed |
| C02 | Fixed-strength computation matches hand-calculated values, obeys typed direction/provenance, strict attenuation and threshold, no amplification or implicit reverse links |
| C03 | Multihop discovery/ranking handles domains/concepts, same-label nodes, disconnected components, cycles and multiple seeds; retain max rather than sum and depth-aware state |
| C04 | Repeatable candidate order, traces and best routes under ties/reversed insertion order; trace matches actual edges/directions and scores |
| C05 | Hop, threshold, top-K, expansion and edge budgets work at boundaries; hubs report materialization and partial cutoff honestly; no silent fallback |
| C06 | Invalid IDs, duplicate or too many seeds, wrong types, strengths or config fail explicitly without mutation; unavailable relevant resource is not invented |
| C07 | Read-only calculation, explicit lab publication into fresh activity, other activity state/topology unchanged; clearing removes only that activity; reject existing target activity/partial publication |
| C08 | One-hop and flat-scan comparison arms use equivalent inputs; graph/flat multihop produce identical logical results for every scenario, with physical work counted separately |
| C09 | Preregistered development/reserved cases, explicit gold labels and every metric/failure reported (including empty and partial cases); no superiority requirement or post-hoc protocol changes |
| C10 | Inert references, no production import, LLM, network, filesystem resource access or execution; extend isolation tests and provide deterministic demo |
| C11 | All A/B tests unchanged and passing, current vs exact B-merged baseline Synesis regression in equivalent environment, same skip reasons, no paths outside docs/ and experiments/nexus/; fail closed on missing environment/results |
| C12 | Descriptive comparable benchmark, raw evidence, actual counts, limits, dispersion and both OS validation reports; do not claim token savings or overall intelligence gain |

Acceptance: C01–C11 pass, C12 reported, architectural review and Paulo's clean Windows validation after Linux and Windows CI. Use exact B merge commit, not moving main. Report path check, test counts and skip reasons. If negative results emerge, retain them and recommend reformulation or a simpler selector before D. No selection of favorable results.

Deliver: isolated package, deterministic tests/demo, committed preregistration, README, reproducible validate script, raw results and technical report on a dedicated PR. Keep A/B evidence intact; record current state. No merge without review/maintainer approval. Stop before D.

## Hypothesis disposition

NX-H03 moves from design selection to protocol approval only when Paulo accepts this contract; gains remain untested. NX-H01/H02 are validated as representation/management, not as superiority. NX-H04 (adaptive working field), persistent brain, specialized networks, assimilation, plasticity and model qualification remain hypotheses in the register. Do not implement them here. At N0.5 explicitly adopt, reformulate, defer with owner/trigger or discard every unresolved hypothesis per the existing governance.
