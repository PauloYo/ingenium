# N0.4-A — Windows validation and architectural review

**Date:** 2026-12-29  
**Validated implementation:** `38261ebda3fcb0bbabe151a1a2b42bfd7dd05fd3` (PR #17).  
**Verdict:** accepted as an isolated experiment, pending integration after PR #16 and successful CI. No production architecture or subsequent Nexus delivery is approved.

## Maintainer's Windows reference-environment run

The maintainer supplied the terminal summary of `validate.py` run `20261229-105937`. This document records the summary as provided; the original JSON/benchmark files from that particular run were not available to the reviewer.

- Windows 11 (10.0.26300-SP0), Python 3.14.10.
- Graph Core: **28 passed in 0.36s**.
- A01–A13: **PASS** (A01: 2, A02: 4, A03: 4, A04: 3, A05: 2, A06: 1, A07: 1, A08: 2, A09: 4, A10: 2, A11: 1, A12: 2).
- A14: **REPORTED**.
- Regression on the candidate: **674 passed, 2 skipped in 168.42s**.
- Regression on `origin/main` at `85dbb5db` in the same environment: **674 passed, 2 skipped in 87.08s**.
- Identical skip reasons: S0 group not installed; symbolic links require permission on Windows.
- Production unchanged: true; no changed files outside docs/ and experiments/nexus/.

The regression run took 1.93 times the baseline wall time. This is one observation, not an attribution to Graph Core: the experiment is not imported by production or by the separately executed Synesis suite. A has no latency acceptance threshold; retain this observation, and repeat equivalent runs if there is a recurring slowdown. No performance improvement is claimed.

## Independent review

Before the maintainer's full run, the reviewer fetched the corrected SHA through GitHub and separately ran the 28 Graph Core tests on Windows 11/Python 3.14.10: **28 passed in 0.88s**, including the previously failing A12. The full A14 benchmark was also reproduced in that environment, on the fetched experimental files (not a Git checkout). Results included 17.0 KiB for 11 graph nodes and 707.2 KiB for 500, compared with 2.9 and 114.5 KiB for the flat reference. This is an overhead characterization, not an equal-functionality comparison or a token-saving claim.

REV-A01 and REV-A02 were corrected and covered by the independent tests. REV-A03 and REV-A04 were inspected in the corrected validator, and the maintainer's complete run confirmed the successful baseline comparison and criterion reporting. GitHub Actions run 52533705535 was successful for the validated SHA. The earlier Linux report remains in the PR; this review does not replace its raw evidence.

## Disposition

The A acceptance protocol is satisfied for the validated SHA. The representation is accepted only as the basis of the isolated Nexus experiment. It is not evidence that selective activation is superior or that this should become the production catalogue.

Integrate PR #16 first, verify the remaining diff and the CI of PR #17, then integrate A. Do not start B until the maintainer authorizes its design and scope. Keep the unresolved hypotheses in the register.
