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
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))

# A linha de base NÃO é um número fixo: a suíte da Synesis tem skips que dependem do sistema
# (ex.: junctions só existem no Windows). Ela é medida no mesmo ambiente, rodando a mesma
# suíte numa cópia limpa de origin/main (git worktree) antes da comparação (REV-A03).
BASE_REF = "origin/main"
PRODUCTION_PATHS = ("src/", "tests/", "pyproject.toml", "uv.lock", ".python-version", ".github/")
ALLOWED_PATHS = ("docs/", "experiments/nexus/")
CRITERIA = [f"A{i:02d}" for i in range(1, 15)]


class StepError(Exception):
    """Falha de infraestrutura da validação (Git, Pytest, parse). Nunca vira resultado positivo."""


def sh(cmd: list[str], cwd: Path = REPO, check: bool = True, **kw) -> subprocess.CompletedProcess:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, **kw)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StepError(f"não foi possível executar {' '.join(cmd)}: {exc}") from exc
    if check and out.returncode != 0:
        raise StepError(f"{' '.join(cmd)} terminou com código {out.returncode}: {(out.stderr or out.stdout).strip()[:500]}")
    return out


def run_unit_tests() -> tuple[dict[str, dict], dict]:
    """Roda os testes do Graph Core e agrupa por critério (prefixo test_aNN_).

    Erros de coleta, de setup/teardown e código de saída diferente de 0 invalidam tudo.
    """
    import pytest

    outcomes: dict[str, str] = {}
    errors: list[str] = []

    class Collector:
        def pytest_runtest_logreport(self, report):
            if report.when == "call":
                outcomes[report.nodeid.split("::")[-1]] = report.outcome
            elif report.outcome != "passed" and report.when in ("setup", "teardown") and not report.skipped:
                errors.append(f"{report.when} de {report.nodeid}: {report.outcome}")
            elif report.skipped:
                errors.append(f"teste pulado: {report.nodeid}")  # A13 proíbe skips novos sem explicação

        def pytest_collectreport(self, report):
            if report.outcome != "passed":
                errors.append(f"coleta de {report.nodeid}: {report.outcome}")

    code = int(pytest.main(["-q", "-p", "no:cacheprovider", str(HERE / "tests")], plugins=[Collector()]))
    per: dict[str, dict] = {c: {"tests": [], "passed": 0, "failed": 0} for c in CRITERIA}
    for name, outcome in sorted(outcomes.items()):
        m = re.match(r"test_a(\d\d)_", name)
        if m:
            c = per[f"A{m.group(1)}"]
            c["tests"].append(name)
            c["passed" if outcome == "passed" else "failed"] += 1
    info = {"exit_code": code, "errors": errors, "tests_run": len(outcomes),
            "ok": code == 0 and not errors and len(outcomes) > 0}
    return per, info


def _suite(cwd: Path) -> dict:
    """Roda `pytest tests -rs` em ``cwd`` e devolve contagens e motivos reais dos skips."""
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests", "-rs"]
    out = sh(cmd, cwd=cwd, check=False, timeout=3600)
    lines = out.stdout.strip().splitlines()
    summary = next((ln for ln in reversed(lines) if re.search(r"\d+ (passed|failed|error)", ln)), "")
    counts = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|skipped|errors?)", summary)}
    skips = sorted(re.findall(r"SKIPPED \[\d+\] .*?:\d+: (.*)", out.stdout))
    problems = []
    if not summary or "passed" not in counts:
        problems.append("resumo do pytest não reconhecido")
    if out.returncode != 0:
        problems.append(f"pytest terminou com código {out.returncode}")
    if counts.get("failed") or counts.get("error") or counts.get("errors"):
        problems.append("falhas ou erros na suíte")
    if counts.get("skipped", 0) != len(skips):
        problems.append("motivos dos skips não puderam ser lidos (use -rs)")
    return {"command": " ".join(cmd), "cwd": str(cwd), "summary": summary, "counts": counts,
            "skip_reasons": skips, "returncode": out.returncode, "problems": problems}


def run_regression() -> dict:
    """Compara a suíte atual com a MESMA suíte medida em origin/main neste ambiente (REV-A03)."""
    sh(["git", "fetch", "-q", "origin", "main"])  # falha explícita se não conseguir atualizar
    base_dir = Path(tempfile.mkdtemp(prefix="ingenium-baseline-"))
    wt = base_dir / "wt"
    try:
        sh(["git", "worktree", "add", "-q", "--detach", str(wt), BASE_REF])
        base_commit = sh(["git", "rev-parse", "HEAD"], cwd=wt).stdout.strip()
        baseline = _suite(wt)
    finally:
        sh(["git", "worktree", "remove", "--force", str(wt)], check=False)
        shutil.rmtree(base_dir, ignore_errors=True)
    current = _suite(REPO)
    problems = [f"linha de base: {p}" for p in baseline["problems"]] + [f"suíte atual: {p}" for p in current["problems"]]
    if not problems:
        if current["counts"]["passed"] < baseline["counts"]["passed"]:
            problems.append("menos testes passando que a linha de base")
        if current["skip_reasons"] != baseline["skip_reasons"]:
            problems.append("skips diferentes da linha de base (novos ou removidos)")
    return {"baseline_ref": BASE_REF, "baseline_commit": base_commit, "baseline": baseline,
            "current": current, "platform": platform.platform(), "problems": problems, "ok": not problems}


def production_untouched() -> dict:
    sh(["git", "fetch", "-q", "origin", "main"])
    changed = set(sh(["git", "diff", "--name-only", BASE_REF]).stdout.split())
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


def _guard(name: str, fn, result: dict, key: str):
    """Executa um passo; qualquer exceção vira FAIL explícito com o motivo, nunca sucesso."""
    try:
        result[key] = fn()
        return result[key]
    except Exception as exc:  # noqa: BLE001 - registrado e reportado como falha
        result[key] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        print(f"ERRO em {name}: {exc}", file=sys.stderr)
        return result[key]


def main(argv: list[str]) -> int:
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else HERE / "results"
    out.mkdir(parents=True, exist_ok=True)
    result: dict = {"commands": [f"{sys.executable} {Path(__file__).relative_to(REPO)} " + " ".join(argv)]}
    env = _guard("ambiente Git", lambda: {
        "python": sys.version, "platform": platform.platform(),
        "commit": sh(["git", "rev-parse", "HEAD"]).stdout.strip(),
        "worktree_dirty": bool(sh(["git", "status", "--porcelain"]).stdout.strip()),
        "reference_environment": "Windows, Python 3.14.10, uv 0.13.7 (docs/DECISIONS.md D-006)", "ok": True},
        result, "environment")
    commit = env.get("commit", "desconhecido")

    verdict: dict[str, str] = {}
    try:
        per, info = run_unit_tests()
    except Exception as exc:  # noqa: BLE001
        per, info = {c: {"tests": [], "passed": 0, "failed": 0} for c in CRITERIA}, {"ok": False, "error": str(exc)}
    result["unit_tests"], result["criteria_detail"] = info, per
    for c in CRITERIA[:12]:
        d = per[c]
        verdict[c] = "PASS" if info["ok"] and d["tests"] and d["failed"] == 0 else "FAIL"

    prod = _guard("verificação de produção", production_untouched, result, "production_check")
    if "--skip-regression" in argv:
        result["regression"] = {"skipped": True}
        verdict["A13"] = "NOT RUN"
    else:
        reg = _guard("regressão", run_regression, result, "regression")
        verdict["A13"] = "PASS" if reg.get("ok") and prod.get("ok") else "FAIL"
    if "--skip-benchmark" in argv:
        verdict["A14"] = "NOT RUN"
    else:
        bench = _guard("benchmark", lambda: check_benchmark(out), result, "benchmark")
        verdict["A14"] = "REPORTED" if bench.get("ok") else "FAIL"
    result["verdict"] = verdict
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (out / f"validation-{stamp}.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    reg = result["regression"]
    lines = [f"# Validação N0.4-A — {stamp}", "",
             f"Commit `{commit}` · {platform.platform()} · Python {platform.python_version()}", "",
             "| Critério | Resultado | Testes |", "|---|---|---|"]
    for c in CRITERIA:
        lines.append(f"| {c} | {verdict[c]} | {len(per[c]['tests'])} |")
    if "current" in reg:
        lines += ["", f"Regressão atual: `{reg['current']['summary']}`",
                  f"Linha de base ({reg['baseline_ref']} em `{reg['baseline_commit'][:8]}`, mesmo ambiente): `{reg['baseline']['summary']}`",
                  f"Motivos dos skips (atual): {reg['current']['skip_reasons']}",
                  f"Motivos dos skips (base): {reg['baseline']['skip_reasons']}"]
    if reg.get("problems") or reg.get("error"):
        lines += [f"Problemas na regressão: {reg.get('problems') or reg.get('error')}"]
    lines += [f"Produção intocada: {prod.get('ok')} (fora de docs/ e experiments/nexus/: {prod.get('outside_allowed_paths', prod.get('error'))})"]
    if not info["ok"]:
        lines += [f"TESTES DO GRAPH CORE INVÁLIDOS: {info}"]
    (out / f"validation-{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if all(v in ("PASS", "REPORTED") for v in verdict.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
