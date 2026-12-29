# Ingenium — Roadmap

This is a direction, not a contract. It evolves as we learn.

## Phase 1 — Genesis

Genesis is a phase name, not necessarily a module of the system. Its goal is to discover and validate Ingenium's first architectural DNA.

The smallest interesting version:

```text
User
  ↓
Ingenium
  ↓
finds a capability
  ↓
runs that capability
  ↓
returns the result
```

No LLM at first, on purpose: we want to prove that an extensible system exists.

### First imagined feature

```text
$ ingenium

Ingenium ready.

> status

CPU: 7%
Memory: 5.3 GB / 16 GB
Uptime: 02:14:32
```

Condition: `status` must not be implemented directly inside the main program. Conceptually:

```text
main → input → capability lookup → SystemStatusSkill → operating system → result
```

First important architectural test: **can we add a second skill without changing the central flow?**

### Milestones

| Id | Name          | Goal                                                          |
|----|---------------|---------------------------------------------------------------|
| G0 | Foundation    | The repository exists and Python can run the project.         |
| G1 | Input         | Ingenium receives text commands.                              |
| G2 | First Skill   | Ingenium runs an isolated capability (candidate: `system_status`). |
| G3 | Extensibility | A second skill can be added without changing the main flow.   |
| G4 | Validation    | A person can install, run and extend Ingenium on Windows by following the docs. Closes Genesis. |

Genesis is complete: G0 to G4 were delivered and validated (see [STATUS.md](STATUS.md)).

## Phase 2 — Synesis

Synesis validates whether Ingenium can understand a request in natural language, choose a permitted capability, and answer using the result of its execution.

| ID | Milestone | Completion criteria |
| --- | --- | --- |
| S0 | Evaluate Agno | Compare Agno with a direct model integration using the same model and two read-only diagnostics for memory and disk space. Record tool selection, results, model calls, latency, permission checks, setup on the Windows reference environment, and the effort required to swap the integration. Use a local model for the comparison. Document the adoption decision and a reproducible procedure. |
| S1 | First diagnostic agent | From the CLI, the agent chooses between memory and disk diagnostics, uses the real result, and asks for clarification when needed. Ingenium rejects unauthorized or invalid calls before execution. Refactor the diagnostic collection to return structured data shared by the direct CLI and the agent. Verify the flow with a real model and test the execution rules independently. |
| S2 | Conversation context | The agent resolves follow-ups from the current session. After a disk-space request, “measure again” triggers a fresh disk check. In a new session the same request requires clarification. |
| S3 | First delegation | Add capabilities from distinct domains and coordinate them in one conversation. Verify each capability’s permissions and trace which domain and action handled a request. Split in progressive deliveries (below). |

S3 is delivered in three parts, each reviewed before the next starts:

| Delivery | Scope |
| --- | --- |
| A | Capability contracts in the registry, read-only Filesystem skills with authorized folders, and orchestration between diagnostics and files (one model choice, several capabilities per request, consolidated answer). |
| B | Knowledge: interpret local text and Markdown documents (summarize, explain, answer questions, compare up to three) through the Filesystem, with sources checked by code and document content isolated from the orchestrator. No RAG, embeddings, indexes or persistent memory. |
| C | Developer: understand local software projects read-only (manifests and structure, local Git state, history metadata and diffs, code navigation, code and diff interpretation through Knowledge) and validate all domains together (75 scenarios, three runs each), with cost and selection measured as the catalogue grows from 8 to 11 capabilities. Validated with the real model, with two exceptions accepted as known limitations. The unseen set G went from 21/45 to 30/45. D-015 accepted on 2026-12-23. |

Domains are added as skills first; a domain becomes an agent only when it needs its own instructions, reasoning or context (D-012).

Synesis is complete, with its results and limitations in [SYNESIS-REPORT.md](SYNESIS-REPORT.md). PR #15 merged on 2026-12-24 (`85dbb5db1c7a884836dd96232587b1f5fa88b987`).

At the end of each milestone, record what was learned and which architectural decisions the implementation validated.

## Phase 3 — Nexus

Nexus investigates a modular, persistent cognitive system, starting with resource representation and selective discovery. N0 is in progress; its scope, gates and proposed experimental deliveries are recorded in [NEXUS-FOUNDATIONS.md](NEXUS-FOUNDATIONS.md). The later N1–N7 roadmap remains provisional until N0 is evaluated.

Ideas that are not in the active delivery scope live in [NEXUS-HYPOTHESES.md](NEXUS-HYPOTHESES.md). Review and explicitly disposition them at the end of N0 and at Nexus closure. An idea is not an accepted design or delivery commitment.

## Incrementum

[Incrementum](BACKLOG.md) tracks small new capabilities and improvements to the CLI, UX, and internals across phases. Items can be delivered alongside a milestone or picked up in a later phase. When a milestone depends on an item, link it from that milestone and include it in the acceptance criteria.

## Infrastructure

No hardware will be bought based on imaginary requirements. Ingenium first runs on existing hardware. A dedicated Linux server (for example Ubuntu Server LTS) becomes a real concern only with real workloads: a permanent local LLM, 24/7 services, vision, audio, multiple agents or continuous processing. For local AI, GPU and especially VRAM matter more than many CPU cores.
