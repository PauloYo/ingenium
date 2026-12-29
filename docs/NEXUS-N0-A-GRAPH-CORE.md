# Nexus N0.4-A — Graph Core: contract and acceptance protocol

**Status:** approved for isolated experimental implementation by the maintainer on 2026-12-29. N0.2/N0.3 are closed for delivery A only. No Graph Core code has been implemented or validated; these are approved experiment choices, not final architecture decisions. B–E will get separate scope and protocols before implementation.

## Objective

Build a deterministic, inspectable graph that can represent resources independently of their implementation and hold isolated dynamic activation state. This is the anatomy, not the cognition. Deliver a small isolated experiment, not a replacement for Synesis.

### Scope

- Baseline: Synesis main at 85dbb5db1c7a884836dd96232587b1f5fa88b987; use a clean separate checkout, with the Nexus documentation PR integrated or explicitly referenced.
- Python and standard library only, following the existing project conventions. Suggested location: `experiments/nexus/graph_core/` with its tests and README. No production import or startup change.
- An in-memory directed graph, a minimal programmatic interface, controlled fixtures and a reproducible validation script.
- No database, persistence across restarts, GUI, CLI command, model call, automatic activation propagation, planner, graph-driven capability execution, resource discovery or autonomous modification. B will address management and observation, C activation.

The storage choice is for this experiment, not an architectural commitment for the final brain.

## Model approved for the experiment

Three logical dimensions, not mandatory physical layers or classes.

| Dimension | Minimum fields |
| --- | --- |
| Structural | Stable explicit `node_id`, `kind`, label, short description, optional metadata; relationships live in the graph |
| Functional | Optional opaque `resource_ref` with a namespace and key. A conceptual or group node may have none |
| Dynamic | Activation intensity per `activity_id` and `node_id`, with active state derived from the intensity |

Identity is nonempty, case-sensitive, bounded and explicit; never generated from labels, content hashes, activation or position. Choose a documented validation rule; reject invalid IDs rather than silently normalizing them. Labels are not identifiers. Keep identifiers stable across metadata updates.

Resource references represent identifiers, not access rights or executable objects. For example a reference `capability:consultar_disco` may point at a registry entry later, but this prototype must neither resolve nor call it. Use inert references, not callable objects, file contents, credentials or arbitrary code. No duplication of source-of-truth registry entries in production.

Metadata is data only. For A use a small, bounded dictionary of string keys and string values (document limits), validated and copied defensively so outside mutations do not change graph state. Keep required identity and type separate. Explicitly select a minimal extensible kind vocabulary in the fixture (e.g. domain, capability, concept); do not implement a taxonomy of all future resources.

### Relationship

A directed edge contains `source_id`, `target_id`, `relation_type`, and provenance (declared or test fixture in A). Key = (source, type, target). A graph must support more than one distinct relation between the same pair.

Candidate types for this prototype:

| Type | Interpretation |
| --- | --- |
| `belongs_to` | Source is organized under target |
| `depends_on` | Source declares a dependency on target; does not execute it |
| `provides_context_to` | Source may provide context to target; does not authorize reading or sharing |

Use a closed type vocabulary for A; additions require deliberate review. Reject nonexistent endpoints, duplicate edges and self-edges. Directed cycles of length >=2 may be represented; A has no recursive traversal and must not infer transitive relationships or hierarchy from them. Whether particular relation types must later be acyclic is an open policy question. No learned weights, confidence scores or automatic edges in A.

### Activity-local activation state

An intensity is a finite real number between 0 and 1 inclusive, not a boolean. Unset intensity = 0 (inactive); intensity > 0 = active. The boolean is derived, not independently stored. Set or clear it explicitly. Activation is a temporary state of a node in an activity, not a persistent modification of the graph, authorization, or execution trigger. Distinct activities must not overwrite one another's state. This verifies logical isolation using sequential calls; thread safety and concurrent workers are out of scope.

## Core interface (behavior contract)

Method names may be idiomatic Python, but all behaviors below must be exposed in the experiment's documented API.

- Add and inspect nodes; reject duplicate IDs. Enumerate nodes deterministically.
- Add and inspect edges; enumerate incoming and outgoing neighbors, optionally filtered by relation type. Deterministic ordering; no recursive traversal or ranking.
- Remove edges; remove an isolated node. Refuse node removal while incident edges or nonzero activation records remain; callers must explicitly remove them first. No cascading deletion of referenced resources.
- Set, inspect and clear activation of an existing node for a named activity; clear all state for one activity. Refuse unknown nodes or invalid values.
- A missing ID is an explicit not-found result or documented exception, not an invented node. An activity with no activation records returns zero for existing nodes.
- Invalid operation leaves all existing state unchanged. Returned objects or collections cannot mutate internal graph state.
- Document validation/error types, input limits, complexity of operations and cleanup of activity state. No automatic imports, network calls or side effects involving real resources.

Keep implementation as small as possible. Prefer adjacency maps/sets and ordinary data structures to specialized frameworks; explain any alternative.

## Protocol — deterministic acceptance

Freeze the following cases before implementing. Include unit tests and one end-to-end fixture covering four domains and 11 inert capabilities analogous to the current registry (not a second production catalogue).

| ID | Observable acceptance |
| --- | --- |
| A01 | Empty graph; add/list/get domain, capability and concept nodes with stable identities and optional references |
| A02 | Distinct IDs with same label coexist; duplicate/invalid IDs rejected without changing state |
| A03 | Metadata and returned collections cannot mutate stored state by aliasing; invalid metadata rejected |
| A04 | Resource reference can be represented but is never resolved, read or executed, including an apparently executable reference |
| A05 | Valid directed, typed edges; in/out neighborhood and type filtering; distinct types for same endpoints |
| A06 | Reject unknown endpoints, duplicates, unknown relation types and self-edges without side effects |
| A07 | Represent a directed cycle safely; one-hop lookup terminates; no implied authorization or transitive edge |
| A08 | Remove an edge; reject removal of a connected node or a node with active state; explicit cleanup then succeeds |
| A09 | Default inactive; set intensity at 0, a fraction and 1; reject negative, >1, NaN, infinity, boolean or nonnumeric values |
| A10 | Same node in two activities has independent intensities; clearing one does not change the other or structural graph |
| A11 | Unknown node/edge and malformed operations fail honestly; operation failure leaves the graph unchanged |
| A12 | Core API runs without LLM, network, filesystem-resource access, executor or runtime integration |
| A13 | Existing Synesis regression suite passes under equivalent environment; no production files modified, no new unexplained skips |
| A14 | Reproducible benchmark with 11, 50, 100 and 500 synthetic resource descriptors: report construction, node lookup, one-hop neighbor lookup, activation operations and approximate memory footprint; fixed seed and edge density, actual node/edge counts, versions and raw timings. No speed claims beyond measurements |

The benchmark is descriptive: no latency threshold or token savings is claimed for graph-only A. Explicitly report tiny-catalog overhead and limits. Use fixed workloads and repetitions; record median and dispersion. Do not use the performance data to tune A14 after seeing it without documenting a new protocol. C–E will compare task resolution, model calls and full token cost with a flat catalogue and simple alternatives.

Mandatory acceptance: A01–A13 all satisfied, A14 reproduced and reported, no production behavior changes. On failure, stop and present the issue; do not weaken criteria. The maintainer decides whether to proceed to B.

## Deliverables

1. Graph Core implementation and tests in an isolated experimental area.
2. README: data structures, API examples, invariants, error semantics, complexity, known limitations and how to run.
3. Validation script and raw benchmark results; environment, commit, commands, pass/fail per A01–A14, and evidence of regression.
4. Delivery report: what changed, alternatives considered, tradeoffs, and what was deliberately not implemented.
5. PR on a dedicated branch, documenting actual results. Update project status with observed evidence only; do not mark N0, A or any hypothesis validated before review.

## Explicit remaining decisions

This approved experimental contract introduces an in-memory graph, explicit IDs, closed relation types, derived active flag, sequential activity isolation, and rejection of implicit cascade deletion. They are minimal experiment choices, not final Nexus decisions. Paulo approved these choices on 2026-12-29 before coding. B specifies user-facing management, C specifies selective activation. No automatic adoption of hypotheses from the separate register.
