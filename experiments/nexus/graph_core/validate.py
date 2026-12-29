"""Validação reproduzível da Entrega N0.4-A: resultado por critério A01–A14.

Uso (a partir da raiz do repositório, com o ambiente de desenvolvimento ativo):

    python experiments/nexus/graph_core/validate.py [--skip-regression] [--skip-benchmark] [--out DIR]

Gera ``validation-<data>.json`` e ``.md`` com ambiente, commit, comandos, resultado de cada
critério, regressão da Synesis e benchmark (A14). Não altera nada fora do diretório de saída.
"""

from __future__ import annotations

import json
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))

# Linha de base medida em 85dbb5d (main) antes de qualquer mudança desta entrega.
BASELINE = {"passed": 674, "skipped": 2, "failed": 0,
            "skip_reasons": ["junctions só existem no Windows", "grupo s0 não instalado"]}
PRODUCTION_PATHS = ("src/", "tests/", "pyproject.toml", "uv.lock", ".python-version", ".github/")
ALLOWED_PATHS = ("docs/", "experiments/nexus/")
CRITERIA = [f"A{i:02d}" for i in range(1, 15)]


def sh(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, cwd=REPO, **kw)


def run_unit_tests() -> tuple[dict[str, dict], str]:
    """Roda os testes do Graph Core e agrupa por critério (prefixo test_aNN_)."""
    import pytest

    outcomes: dict[str, str] = {}

    class Collector:
        def pytest_runtest_logreport(self, report):
            if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
                outcomes[report.nodeid.split("::")[-1]] = report.outcome

    code = pytest.main(["-q", "-p", "no:cacheprovider", str(HERE / "tests")], plugins=[Collector()])
    per: dict[str, dict] = {c: {"tests": [], "passed": 0, "failed": 0} for c in CRITERIA}
    for name, outcome in sorted(outcomes.items()):
        m = re.match(r"test_a(\d\d)_", name)
        if m:
            c = per[f"A{m.group(1)}"]
            c["tests"].append(name)
            c["passed" if outcome == "passed" else "failed"] += 1
    return per, f"pytest exit code {code}"


def run_regression() -> dict:
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests", "-rs"]
    out = sh(cmd, timeout=1800)
    tail = out.stdout.strip().splitlines()
    summary = next((ln for ln in reversed(tail) if " passed" in ln or " failed" in ln), "")
    counts = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|skipped|error)", summary)}
    skips = re.findall(r"SKIPPED \[\d+\] \S+?:\d+: (.*)", out.stdout)
    ok = (out.returncode == 0 and counts.get("failed", 0) == 0 and counts.get("error", 0) == 0
          and counts.get("passed", 0) >= BASELINE["passed"]
          and sorted(skips) == sorted(BASELINE["skip_reasons"]))
    return {"command": " ".join(cmd), "summary": summary, "counts": counts, "skip_reasons": skips,
            "baseline": BASELINE, "ok": ok}


def production_untouched() -> dict:
    sh(["git", "fetch", "-q", "origin", "main"])
    changed = set(sh(["git", "diff", "--name-only", "origin/main"]).stdout.split())
    changed |= set(sh(["git", "ls-files", "--others", "--exclude-standard"]).stdout.split())
    prod = sorted(p for p in changed if p.startswith(PRODUCTION_PATHS))
    unexpected = sorted(p for p in changed if not p.startswith(ALLOWED_PATHS))
    return {"changed_vs_origin_main": sorted(changed), "production_files_changed": prod,
            "outside_allowed_paths": unexpected, "ok": not prod and not unexpected}


def check_benchmark(out: Path) -> dict:
    sys.path.insert(0, str(HERE))
    import benchmark as bm

    report = bm.run()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (out / f"benchmark-{stamp}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    (out / f"benchmark-{stamp}.md").write_text(bm.to_markdown(report), encoding="utf-8")
    problems = []
    required = {"construct_graph", "get_node", "outgoing_one_hop", "incoming_one_hop",
                "set_activation", "get_activation", "clear_activity"}
    for r in report["results"]:
        n = r["requested_nodes"]
        nodes, edges = bm.generate(n)
        if bm.fingerprint(nodes, edges) != r["fingerprint"] or bm.fingerprint(*bm.generate(n)) != r["fingerprint"]:
            problems.append(f"N={n}: carga não reprodutível")
        if r["actual_nodes"] != n or r["actual_edges"] != n * min(bm.OUT_DEGREE, n - 1):
            problems.append(f"N={n}: contagens reais inesperadas")
        if not required <= set(r["workloads"]):
            problems.append(f"N={n}: carga ausente")
        if any(len(s["raw_ns_total"]) != bm.REPETITIONS for s in r["workloads"].values()):
            problems.append(f"N={n}: repetições incompletas")
        if "graph_bytes" not in r["memory"]:
            problems.append(f"N={n}: memória ausente")
    return {"files": f"benchmark-{stamp}.json/.md", "sizes": [r["requested_nodes"] for r in report["results"]],
            "actual_counts": [(r["actual_nodes"], r["actual_edges"]) for r in report["results"]],
            "problems": problems, "ok": not problems}


def main(argv: list[str]) -> int:
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else HERE / "results"
    out.mkdir(parents=True, exist_ok=True)
    commit = sh(["git", "rev-parse", "HEAD"]).stdout.strip()
    result: dict = {
        "environment": {"python": sys.version, "platform": platform.platform(), "commit": commit,
                        "worktree_dirty": bool(sh(["git", "status", "--porcelain"]).stdout.strip()),
                        "reference_environment": "Windows, Python 3.14.10, uv 0.13.7 (docs/DECISIONS.md D-006)"},
        "commands": [f"{sys.executable} {Path(__file__).relative_to(REPO)} " + " ".join(argv)],
    }
    per, pytest_note = run_unit_tests()
    result["unit_tests"] = {"note": pytest_note}
    verdict: dict[str, str] = {}
    for c in CRITERIA[:12]:
        info = per[c]
        verdict[c] = "PASS" if info["tests"] and info["failed"] == 0 else "FAIL"
    result["criteria_detail"] = per

    prod = production_untouched()
    result["production_check"] = prod
    if "--skip-regression" in argv:
        result["regression"] = {"skipped": True}
        verdict["A13"] = "NOT RUN"
    else:
        reg = run_regression()
        result["regression"] = reg
        verdict["A13"] = "PASS" if reg["ok"] and prod["ok"] else "FAIL"
    if "--skip-benchmark" in argv:
        verdict["A14"] = "NOT RUN"
    else:
        bench = check_benchmark(out)
        result["benchmark"] = bench
        verdict["A14"] = "REPORTED" if bench["ok"] else "FAIL"
    result["verdict"] = verdict
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (out / f"validation-{stamp}.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    lines = [f"# Validação N0.4-A — {stamp}", "", f"Commit `{commit}` · {platform.platform()} · Python {platform.python_version()}",
             "", "| Critério | Resultado | Testes |", "|---|---|---|"]
    for c in CRITERIA:
        d = per[c]
        lines.append(f"| {c} | {verdict[c]} | {len(d['tests'])} |")
    lines += ["", f"Regressão: `{result['regression'].get('summary', 'não executada')}`",
              f"Produção intocada: {prod['ok']} (arquivos fora de docs/ e experiments/nexus/: {prod['outside_allowed_paths']})"]
    (out / f"validation-{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    ok = all(v in ("PASS", "REPORTED") for v in verdict.values())
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
