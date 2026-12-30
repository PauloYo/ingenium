# Nexus N0.4-B — Architect review and Windows acceptance (2026-12-30)

**Verdict:** accepted as an isolated experiment; integration of PR #19 still pending. This does not adopt Nexus as the production architecture, authorize C implementation, or establish a performance advantage.

Reviewed and validated implementation commit: `6131e83b78acc6740bb10b83ccae9a9ac61f03c9`.
Exact A baseline: `43f5af8b81b8efd1dc5495095d34aca6f9d005af`.

## Review and evidence

- REV-B01/B02: errors for empty lines and invalid structured arguments are explicit envelopes; no mutation and processing continues.
- REV-B03: documented complexity includes core ordering and adjacency counting.
- REV-B04: environment/commit identification failure blocks the validation verdict and exit code.
- Windows CI at the tested commit: success.
- Independent architect run of the isolated experiment on Windows/Python 3.14.10: 143 passed in 3.21s (28 A + 115 B); fixture transcript returned exit 1 as expected, including the intentional error and continued processing. See PR #19 discussion.
- Maintainer's initial full Windows validation at 10:45:09: B12 failed on three local JSON paths from older S3 experiments. No such paths exist in the PR diff versus A. Repeated in a clean detached worktree without removing the local files.

## Maintainer's clean Windows validation — 20261230-105956

Windows-11-10.0.26300-SP0; Python 3.14.10. Command: `uv run --locked python experiments/nexus/graph_management/validate.py`. Output supplied by Paulo.

| Criterion | Result | Tests |
|---|---|---:|
| Environment | PASS | — |
| B01 | PASS | 3 |
| B02 | PASS | 10 |
| B03 | PASS | 3 |
| B04 | PASS | 11 |
| B05 | PASS | 2 |
| B06 | PASS | 2 |
| B07 | PASS | 11 |
| B08 | PASS | 3 |
| B09 | PASS | 63 |
| B10 | PASS | 3 |
| B11 | PASS | 2 |
| B12 | PASS | 2 |
| B13 | REPORTED | 0 |

- B: 115 passed in 2.50s; A: 28 passed in 0.26s, A01–A12 pass.
- Synesis current: 674 passed, 2 skipped in 92.62s.
- Synesis baseline (same environment): 674 passed, 2 skipped in 90.03s.
- Both skip reasons: grupo s0 não instalado; links simbólicos exigem permissão no Windows.
- Production untouched: True. Paths outside docs/ and experiments/nexus/: none. A tests changed: none. A code changed: graph_core/__init__.py and graph_core/graph.py only, as approved.
- uv hardlink fallback to copy during environment setup was a warning; installation succeeded.
- B13 was reported by the validator. Raw Windows benchmark timings were not supplied in the chat, so no Windows performance interpretation is made here. Linux comparison and limitations remain in the implementation report. Regression time variation is descriptive only.

The previously frozen B01–B12 gate is satisfied and B13 was reported. Approve integration after the documentation-only update's checks are green. C remains subject to a separate approved protocol. NX-H01/H02 are represented and managed in an experiment, not proven superior to simpler alternatives; NX-H03 and later hypotheses remain open.
