# Nexus N0.4-B — Graph Management

**Status:** approved by Paulo on 2026-12-29 for isolated experimental implementation only. Implemented and accepted on 2026-12-30 after B01–B12 passed and B13 was reported in the clean Windows validation. See [acceptance evidence](../experiments/nexus/graph_management/results/REVIEW-WINDOWS-20261230.md). Merged in PR #19 on 2026-12-30 (`531d9eaeeefb099d1e3c09776444cf9f68ddda1a`); acceptance protocol unchanged.

## Objective and baseline

A established the isolated in-memory Graph Core and its invariants. B asks whether that core can be managed and inspected predictably by a person or deterministic caller without accessing any real resource. This is a laboratory interface, not Ingenium's production CLI or brain.

Baseline: main after PR #16 (foundations) and PR #17 (Graph Core), merge commit `43f5af8b81b8efd1dc5495095d34aca6f9d005af`. [A contract](NEXUS-N0-A-GRAPH-CORE.md), [technical report](../experiments/nexus/graph_core/RELATORIO.md), [Windows review](../experiments/nexus/graph_core/results/REVIEW-WINDOWS-20261229.md). A passed A01–A13 and reported A14, with 28 experimental tests and 674 regression tests passing, two identical baseline skips. A14 is descriptive; the graph costs more memory than a flat dictionary. No claim of discovery efficiency has been validated.

## Approved experimental architecture

```mermaid
flowchart LR
  H[Human or scripted input] --> CLI[Experimental REPL]
  CLI --> M[Management interface]
  M --> G[Graph Core]
  G --> N[Node and typed edges]
  G --> A[Activity-local activation]
  N -. inert identifier only .-> R[Resource reference]
```

- One live Graph per laboratory process; CLI commands in the same process operate on it. This is not a session-specific clone of the future persistent brain. Memory is lost at exit; multiple laboratory processes do not share state.
- The management interface accepts structured data and exposes explicit operations and serializable results without terminal dependencies. CLI is a thin adapter, not a new agent, graph store, registry, dispatcher for capabilities, or policy engine. Graph Core remains the sole authority for invariants. No access to its private maps outside the core.
- Standalone Python stdlib under `experiments/nexus/graph_management/`; only the isolated Graph Core may be imported from the project. Suggested invocation from repository root: `python -m experiments.nexus.graph_management` (document and test the actual invocation on Windows/Linux). Add a minimum public update operation to Graph Core if needed; no new graph abstractions, dependencies or changes in production.
- Start empty by default. An explicit `--fixture` loads the existing A synthetic fixture (four domains and eleven inert capabilities); reuse it, not a duplicate catalogue. No automatic scan, import of the real registry, filesystem inspection, discovery or resolution.
- CLI first: human-readable command names and JSON payloads/results allow replay and automated assertions. No graphical frontend in B. A visual renderer may be proposed later if it answers an observation need in C; it is not a commitment.

## Operation contract

Command names below form the approved experimental surface; changes require explicit review. One command per line: a name followed by one JSON object (optional for commands with no arguments). Use standard JSON, reject extra fields, duplicate keys, non-finite constants and wrong types; no evaluation or shell interpolation. Preserve A validation limits and error meanings. Blank lines ignored. On an error emit a structured error and continue processing the next command with unchanged graph state. Successful results and errors are distinguishable; specify the output envelope and exit-code rules in the README. EOF and explicit exit terminate cleanly. Avoid terminal/TTY-specific dependencies; scripted stdin uses the same adapter. No arbitrary file paths, file writes, or resource reads as part of any management command.

| Command | Arguments / behavior |
| --- | --- |
| `help`, `exit` | List commands with argument examples; end the process |
| `node.add` | node_id, kind, label; optional description, metadata, resource_ref (null or namespace/key) |
| `node.show`, `node.list` | node_id; optional kind filter on list |
| `node.update` | node_id and at least one of label, description, metadata, resource_ref |
| `node.remove` | node_id; preserve A conflict checks, no cascading cleanup |
| `edge.add` | source_id, target_id, relation_type; provenance defaults to declared; A closed vocabularies |
| `edge.show`, `edge.remove` | source_id, target_id, relation_type |
| `edge.list` | All edges in deterministic order |
| `node.neighbors` | node_id, direction (incoming/outgoing), optional relation_type; return the incident edges with endpoints, no recursive search |
| `activation.set` | activity_id, node_id, intensity; 0 clears |
| `activation.show`, `activation.clear` | activity_id, node_id; report intensity and derived active state |
| `activation.list` | activity_id; list nonzero records deterministically |
| `activity.list`, `activity.clear` | List activities with records; clear a specified activity explicitly |
| `graph.summary` | Counts of nodes, edges, activities and nonzero activation records |
| `graph.snapshot` | Return complete serializable graph state, including nodes, edges, activities and nonzero records; no persistence/import |

Updates: keep node_id and kind immutable. Unspecified fields are preserved; metadata is replaced as a whole ({} clears), resource_ref null clears it; description can be empty. Reject attempts to change identity/type, unknown fields, empty patches, nonexistent nodes and invalid values. Validate and defensively copy all new values before replacing the immutable Node. Preserve edges, activations and indexes; do not implement update as removal/re-add. There is no edge update in B: remove and explicitly add if needed. Provenance remains explicit and does not establish truth or permission.

Observability: results contain plain JSON-compatible copies, not live objects. Keep A canonical ordering for nodes/edges/activities/activations. Identical graph states produce identical snapshot content (no timestamps, runtime memory addresses or insertion-order noise); define field ordering for serialized output. Read commands never mutate. Global summary counts must agree with snapshot. No independent active boolean stored; expose it only as a derived view. Document output complexity; full snapshot is explicitly requested and is linear in data size plus sorting, not silently attached to every response.

### Example (contract, not yet implemented)

```text
node.add {"node_id":"domain:dev","kind":"domain","label":"Developer"}
node.add {"node_id":"cap:git","kind":"capability","label":"Git","resource_ref":{"namespace":"capability","key":"consultar_git"}}
edge.add {"source_id":"cap:git","target_id":"domain:dev","relation_type":"belongs_to"}
activation.set {"activity_id":"demo","node_id":"cap:git","intensity":0.7}
node.neighbors {"node_id":"cap:git","direction":"outgoing"}
graph.snapshot
exit
```

Nothing calls consultar_git. Nothing activates the Developer node automatically. These actions only manipulate the representation.

## Pre-registered acceptance protocol (approved)

Use deterministic tests at the management boundary and end-to-end subprocess tests; record test IDs and actual counts. No LLM. Tests use the fixture or synthetic input, never real resources.

| ID | Observable acceptance |
| --- | --- |
| B01 | Empty startup; explicit fixture has A's expected counts and content; multiple commands share one graph; restart returns empty by default |
| B02 | Add/show/list nodes and kinds; distinct IDs with same label; duplicate and invalid input fail without mutation |
| B03 | Partial update label, description, metadata and reference; preserve omitted fields, identity, type, incoming/outgoing edges and activations across successful update; clear metadata/reference explicitly |
| B04 | Reject invalid/empty update, unknown node/fields, attempts at identity/kind change; mixed valid and invalid fields fail atomically; returned snapshots and metadata cannot alter core by aliasing |
| B05 | Typed directed edge add/show/list/remove and one-hop inspection with direction/filter, distinct types for same pair, cycles retained without recursion |
| B06 | Reject duplicate, dangling, self or invalid edges; connected/active node removal fails; explicit cleanup succeeds; no cascading deletion |
| B07 | Manually set/show/list/clear activation; 0, fractional and 1 boundaries; wrong values fail; two activities independent; clearing an activity leaves other activity and structure intact; neighbors never auto-activate |
| B08 | Summary and complete deterministic snapshot agree, include all structural/functional/dynamic data; stable across repeated calls/equivalent insertion order; reads have no mutation |
| B09 | Bad JSON, duplicate keys, unknown command/argument, extra/missing arguments, wrong types and non-finite values report errors and processing continues; no eval/shell execution; invalid command leaves graph unchanged |
| B10 | Help and exit/EOF work with piped stdin on Linux and Windows; documented invocation and transcript demonstrate fixture and empty modes; no TTY dependency |
| B11 | Inert references including apparently executable strings never resolve/read/run; no network, runtime integration, model call, production registry import or resource I/O; extend A isolation checks to management |
| B12 | A01–A12 still pass unchanged; B tests and A tests reported separately; Synesis full regression compared with A-merged main in equivalent environment; no unexplained skips or production file changes |
| B13 | Report actual operation list, known constraints, complexity, cross-platform evidence and a reproducible manual transcript; repeat A14 on the same environment and compare with baseline A using the same benchmark protocol. Report differences and uncertainty, no performance threshold or token-saving claim |

Acceptance requires B01–B12 satisfied, B13 reported, and maintainer review. Establish baseline from the exact A-merged commit (not a moving origin/main or an older Synesis-only commit). Use the same dependency lock and environment, test paths and skip reasons for both sides. Report Windows CI plus Paulo's actual Windows validation; Linux results alone do not close the gate. No silent skip, blanket exception suppression, or criterion relaxation after implementation. If benchmark or regression timing fluctuates, report observations rather than infer causation from a single run.

## Deliverables and review gate

1. Isolated management interface, standalone CLI, tests, minimal documented Graph Core update if required.
2. README (command contract and errors, reproducible transcript, usage, limits, architecture boundary), validation script with B01–B13 evidence and retain A evidence.
3. Technical report: implementation choices and tradeoffs, actual tests, baseline comparison, descriptive benchmark, changes to A, limitations and unresolved questions.
4. Dedicated implementation branch and PR, no merge until architectural review and maintainer approval. Update status only with evidence; keep historical A report intact.
5. Stop after B. No implementation of C, production wiring, persistence, snapshot import, concurrency coordination, topology editing policy beyond A, recursive traversal, activation propagation, inference, learning, model routing or GUI.

## Decision ledger

**Already validated as experiment:** A representation, integrity, inert references and activity-local state. It does not prove the final architecture's efficacy.

**Approved for experimentation in B:** a deterministic management boundary and CLI, one transient graph per process, explicit fixture, controlled node update and read-only serializable observation. These are experimental choices, not accepted production decisions.

**Still hypotheses:** selective activation (NX-H03), adaptive working field (NX-H04), specialized networks, memory, plasticity, model specialization and other register entries remain governed by [NEXUS-HYPOTHESES.md](NEXUS-HYPOTHESES.md). B supports examination of NX-H01/H02 but does not prove their advantage over simpler alternatives. No idea is promoted just because it appears here. At N0.5 apply the documented disposition process to all remaining hypotheses.
