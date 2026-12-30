"""Validação reproduzível da Entrega N0.4-C: resultado por critério C01–C12.

Uso (a partir da raiz do repositório, de preferência num clone LIMPO do commit a validar):

    python experiments/nexus/selective_activation/validate.py [--skip-regression] [--skip-benchmark]
                                                              [--repetitions N (< 30 = smoke, C12 NOT RUN)] [--out DIR]

Gera ``validation-<data>.json`` e ``.md`` com ambiente, commits, resultado por critério, testes de C, de A e
de B (relatados separadamente), regressão da Synesis contra o commit EXATO do merge de B, verificação de
caminhos, avaliação C09 e benchmark C12. Só escreve em ``--out``. Falhas de infraestrutura viram FAIL, nunca
sucesso; sem ambiente identificado ou sem resultados, nada é aceito (fail closed).
Arquivos não rastreados contam como mudança: uma pasta suja reprova C11 (use um clone limpo).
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
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
A_DIR = REPO / "experiments" / "nexus" / "graph_core"
B_DIR = REPO / "experiments" / "nexus" / "graph_management"

# Linha de base: o commit EXATO do merge da Entrega B (PR #19), não um origin/main móvel.
BASE_COMMIT = "531d9eaeeefb099d1e3c09776444cf9f68ddda1a"
PRODUCTION_PATHS = ("src/", "tests/", "pyproject.toml", "uv.lock", ".python-version", ".github/")
ALLOWED_PATHS = ("docs/", "experiments/nexus/")
A_CRITERIA = [f"A{i:02d}" for i in range(1, 15)]
B_CRITERIA = [f"B{i:02d}" for i in range(1, 14)]
C_CRITERIA = [f"C{i:02d}" for i in range(1, 13)]
PYTEST_BASE = ["-m", "pytest", "-q", "-p", "no:cacheprovider"]


class StepError(Exception):
    """Falha de infraestrutura da validação."""


def sh(cmd: list[str], cwd: Path = REPO, check: bool = True, **kw) -> subprocess.CompletedProcess:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, **kw)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise StepError(f"não foi possível executar {' '.join(cmd)}: {exc}") from exc
    if check and out.returncode != 0:
        raise StepError(f"{' '.join(cmd)} terminou com código {out.returncode}: {(out.stderr or out.stdout).strip()[:500]}")
    return out


def run_tests(tests_dir: Path, prefix: str, criteria: list[str]) -> tuple[dict, dict]:
    """Roda um diretório de testes (subprocesso, junit) e agrupa por critério (prefixo test_xNN_)."""
    with tempfile.TemporaryDirectory() as tmp:
        xml_path = Path(tmp) / "junit.xml"
        out = sh([sys.executable, *PYTEST_BASE, f"--junitxml={xml_path}", str(tests_dir)], check=False, timeout=1800)
        root = ET.parse(xml_path).getroot() if xml_path.exists() else None
    per = {c: {"tests": [], "passed": 0, "failed": 0} for c in criteria}
    problems: list[str] = []
    total = 0
    if root is None:
        problems.append("pytest não gerou relatório")
    else:
        for case in root.iter("testcase"):
            total += 1
            name = case.get("name", "")
            bad = case.find("failure") is not None or case.find("error") is not None
            if case.find("skipped") is not None:
                problems.append(f"teste pulado: {name}")  # sem skips silenciosos
            m = re.match(rf"test_{prefix}(\d\d)_", name)
            if m and f"{prefix.upper()}{m.group(1)}" in per:
                c = per[f"{prefix.upper()}{m.group(1)}"]
                c["tests"].append(name)
                c["failed" if bad else "passed"] += 1
    if out.returncode != 0:
        problems.append(f"pytest terminou com código {out.returncode}")
    if total == 0:
        problems.append("nenhum teste executado")
    summary = next((ln for ln in reversed(out.stdout.strip().splitlines()) if "passed" in ln or "failed" in ln), "")
    return per, {"tests_run": total, "summary": summary, "problems": problems, "ok": not problems}


def _suite(cwd: Path) -> dict:
    cmd = [sys.executable, *PYTEST_BASE, "tests", "-rs"]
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


class BaselineTree:
    """Worktree limpa do commit EXATO do merge de B, removida ao sair."""

    def __enter__(self) -> Path:
        sh(["git", "cat-file", "-e", f"{BASE_COMMIT}^{{commit}}"])
        self.dir = Path(tempfile.mkdtemp(prefix="ingenium-baseline-B-"))
        self.wt = self.dir / "wt"
        sh(["git", "worktree", "add", "-q", "--detach", str(self.wt), BASE_COMMIT])
        return self.wt

    def __exit__(self, *exc) -> None:
        sh(["git", "worktree", "remove", "--force", str(self.wt)], check=False)
        shutil.rmtree(self.dir, ignore_errors=True)


def run_regression() -> dict:
    """Suíte da Synesis (`pytest tests`) no commit de B e na árvore atual, mesmo ambiente."""
    with BaselineTree() as wt:
        baseline = _suite(wt)
    current = _suite(REPO)
    problems = [f"linha de base: {p}" for p in baseline["problems"]] + [f"suíte atual: {p}" for p in current["problems"]]
    if not problems:
        if current["counts"]["passed"] < baseline["counts"]["passed"]:
            problems.append("menos testes passando que a linha de base")
        if current["skip_reasons"] != baseline["skip_reasons"]:
            problems.append("skips diferentes da linha de base (novos ou removidos)")
    return {"baseline_commit": BASE_COMMIT, "baseline": baseline, "current": current,
            "platform": platform.platform(), "problems": problems, "ok": not problems}


def path_check() -> dict:
    """Produção intocada; testes (e código) de A e B listados; nada fora de docs/ e experiments/nexus/."""
    changed = set(sh(["git", "diff", "--name-only", BASE_COMMIT]).stdout.split())
    changed |= set(sh(["git", "ls-files", "--others", "--exclude-standard"]).stdout.split())
    prod = sorted(p for p in changed if p.startswith(PRODUCTION_PATHS))
    outside = sorted(p for p in changed if not p.startswith(ALLOWED_PATHS) and not p.startswith("docs/"))
    ab_tests = sorted(p for p in changed if p.startswith(("experiments/nexus/graph_core/tests/", "experiments/nexus/graph_management/tests/")))
    ab_code = sorted(p for p in changed if p.startswith(("experiments/nexus/graph_core/", "experiments/nexus/graph_management/"))
                     and p not in ab_tests)
    return {"changed_vs_b_merge": sorted(changed), "production_files_changed": prod, "outside_allowed_paths": outside,
            "ab_tests_changed": ab_tests, "ab_code_changed": ab_code,
            "ok": not prod and not outside and not ab_tests and not ab_code}


def run_evaluation(out: Path) -> dict:
    sub = out / "evaluation"
    sub.mkdir(parents=True, exist_ok=True)
    sh([sys.executable, "-m", "experiments.nexus.selective_activation.evaluate", str(sub)], timeout=1800)
    files = sorted(sub.glob("evaluation-*.json"))
    if not files:
        raise StepError("avaliação não gerou resultado")
    rep = json.loads(files[-1].read_text(encoding="utf-8"))
    problems = []
    if len(rep.get("cases", [])) < 12:
        problems.append("menos de 12 cenários rotulados")
    if not rep.get("graph_flat_all_identical"):
        problems.append("grafo e lista plana divergem em algum cenário")
    if len(rep.get("direct", [])) < 2 or not all(d["ok"] for d in rep["direct"]):
        problems.append("verificações diretas ausentes ou falhas")
    return {"file": files[-1].name, "cases": len(rep.get("cases", [])), "graph_flat_all_identical": rep.get("graph_flat_all_identical"),
            "problems": problems, "ok": not problems}


MIN_REPETITIONS = 30  # mínimo congelado no contrato (C12) e em benchmark.REPETITIONS


def c12_verdict(bench: dict, evaluation: dict, env_ok: bool, repetitions: int, skipped: bool = False) -> str:
    """C12 só fecha como REPORTED com o protocolo completo: repetições abaixo do mínimo são smoke (NOT RUN)."""
    if skipped or repetitions < MIN_REPETITIONS:
        return "NOT RUN"
    if bench.get("ok") and evaluation.get("ok") and env_ok and bench.get("repetitions", 0) >= MIN_REPETITIONS:
        return "REPORTED"
    return "FAIL"


def run_benchmark(out: Path, repetitions: int) -> dict:
    sub = out / "benchmark"
    sub.mkdir(parents=True, exist_ok=True)
    code = ("import sys; from experiments.nexus.selective_activation import benchmark as b; "
            f"sys.exit(b.main([{str(sub)!r}] ))" if repetitions == 30 else
            "import json, sys, time; from pathlib import Path; from experiments.nexus.selective_activation import benchmark as b; "
            f"rep = b.run(repetitions={repetitions}); out = Path({str(sub)!r}); "
            "stamp = time.strftime('%Y%m%d-%H%M%S'); (out / f'benchmark-{stamp}.json').write_text(json.dumps(rep, indent=1)); "
            "(out / f'benchmark-{stamp}.md').write_text(b.to_markdown(rep))")
    sh([sys.executable, "-c", code], timeout=7200)
    files = sorted(sub.glob("benchmark-*.json"))
    if not files:
        raise StepError("benchmark não gerou resultado")
    rep = json.loads(files[-1].read_text(encoding="utf-8"))
    problems = []
    if rep["protocol"]["repetitions"] < MIN_REPETITIONS:
        problems.append(f"menos de {MIN_REPETITIONS} repetições: smoke, não fecha C12")
    for r in rep["results"]:
        if not r["logical_identical_graph_vs_flat"]:
            problems.append(f"N={r['requested_eligible']}: grafo e plano divergem logicamente")
    if [r["requested_eligible"] for r in rep["results"]] != [11, 50, 100, 500]:
        problems.append("tamanhos do protocolo não executados")
    return {"file": files[-1].name, "repetitions": rep["protocol"]["repetitions"], "problems": problems, "ok": not problems}


def identify_environment() -> dict:
    return {"python": sys.version, "platform": platform.platform(),
            "commit": sh(["git", "rev-parse", "HEAD"]).stdout.strip(), "base_commit_B": BASE_COMMIT,
            "worktree_dirty": bool(sh(["git", "status", "--porcelain"]).stdout.strip()),
            "reference_environment": "Windows, Python 3.14.10, uv 0.13.7 (docs/DECISIONS.md D-006)", "ok": True}


def _guard(name: str, fn, result: dict, key: str):
    try:
        result[key] = fn()
    except Exception as exc:  # noqa: BLE001 - registrado e reportado como falha
        result[key] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        print(f"ERRO em {name}: {exc}", file=sys.stderr)
    return result[key]


def main(argv: list[str]) -> int:
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else HERE / "results"
    repetitions = int(argv[argv.index("--repetitions") + 1]) if "--repetitions" in argv else 30
    out.mkdir(parents=True, exist_ok=True)
    result: dict = {"commands": [f"{sys.executable} {Path(__file__).relative_to(REPO)} " + " ".join(argv)]}
    env = _guard("ambiente Git", identify_environment, result, "environment")
    commit = env.get("commit", "desconhecido")
    env_ok = env.get("ok") is True and bool(env.get("commit"))  # sem commit identificado, nada é aceito

    verdict: dict[str, str] = {"ENV": "PASS" if env_ok else "FAIL"}
    empty = lambda crit: {c: {"tests": [], "passed": 0, "failed": 0} for c in crit}  # noqa: E731
    suites = {}
    for key, tests_dir, prefix, crit in (("c", HERE / "tests", "c", C_CRITERIA), ("a", A_DIR / "tests", "a", A_CRITERIA),
                                         ("b", B_DIR / "tests", "b", B_CRITERIA)):
        try:
            suites[key] = run_tests(tests_dir, prefix, crit)
        except Exception as exc:  # noqa: BLE001
            suites[key] = (empty(crit), {"ok": False, "error": str(exc), "problems": [str(exc)]})
    (per_c, info_c), (per_a, info_a), (per_b, info_b) = suites["c"], suites["a"], suites["b"]
    result.update(c_tests=info_c, a_tests=info_a, b_tests=info_b, c_criteria_detail=per_c)
    for c in C_CRITERIA[:10]:  # C01–C10 têm testes próprios
        d = per_c[c]
        verdict[c] = "PASS" if info_c["ok"] and d["tests"] and d["failed"] == 0 else "FAIL"

    chk = _guard("caminhos e testes de A/B", path_check, result, "path_check")
    ab_ok = (info_a["ok"] and info_b["ok"] and all(per_a[c]["tests"] and per_a[c]["failed"] == 0 for c in A_CRITERIA[:12])
             and all(per_b[c]["tests"] and per_b[c]["failed"] == 0 for c in B_CRITERIA[:11]))
    reg: dict = {"skipped": True}
    if "--skip-regression" not in argv:
        reg = _guard("regressão", run_regression, result, "regression")
    else:
        result["regression"] = reg
    verdict["C11"] = "PASS" if ab_ok and chk.get("ok") and reg.get("ok") else ("NOT RUN" if reg.get("skipped") else "FAIL")
    if not env_ok:
        verdict["C11"] = "FAIL"
    ev = _guard("avaliação", lambda: run_evaluation(out), result, "evaluation")
    if "--skip-benchmark" in argv:
        verdict["C12"] = c12_verdict({}, ev, env_ok, repetitions, skipped=True)
    else:
        bench = _guard("benchmark", lambda: run_benchmark(out, repetitions), result, "benchmark")
        verdict["C12"] = c12_verdict(bench, ev, env_ok, repetitions)
    if not ev.get("ok") and verdict.get("C09") == "PASS":
        verdict["C09"] = "FAIL"  # a avaliação pré-registrada precisa ter rodado e sido relatada
    result["verdict"] = verdict
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (out / f"validation-{stamp}.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    lines = [f"# Validação N0.4-C — {stamp}", ""]
    if not env_ok:
        lines += [f"**FALHA: ambiente/commit não identificado ({env.get('error', 'commit ausente')}). Esta validação não pode ser aceita.**", ""]
    lines += [f"Commit `{commit}` · base B `{BASE_COMMIT[:8]}` · {platform.platform()} · Python {platform.python_version()} · "
              f"árvore suja: {env.get('worktree_dirty')}", "", "| Critério | Resultado | Testes |", "|---|---|---|",
              f"| ambiente | {verdict['ENV']} | — |"]
    for c in C_CRITERIA:
        lines.append(f"| {c} | {verdict[c]} | {len(per_c[c]['tests'])} |")
    lines += ["", f"Testes de C: `{info_c.get('summary', info_c)}`", f"Testes de A (separados): `{info_a.get('summary', info_a)}`",
              f"Testes de B (separados): `{info_b.get('summary', info_b)}` — A01–A12 e B01–B11 {'passam' if ab_ok else 'FALHAM'}"]
    if "current" in reg:
        lines += ["", f"Regressão atual: `{reg['current']['summary']}`",
                  f"Linha de base (commit `{BASE_COMMIT[:8]}`, mesmo ambiente): `{reg['baseline']['summary']}`",
                  f"Skips (atual): {reg['current']['skip_reasons']}", f"Skips (base): {reg['baseline']['skip_reasons']}"]
    if reg.get("problems") or reg.get("error"):
        lines += [f"Problemas na regressão: {reg.get('problems') or reg.get('error')}"]
    lines += [f"Produção intocada: {chk.get('ok')} · fora de docs/ e experiments/nexus/: {chk.get('outside_allowed_paths', chk.get('error'))} · "
              f"testes de A/B alterados: {chk.get('ab_tests_changed')} · código de A/B alterado: {chk.get('ab_code_changed')}",
              f"Avaliação C09: {ev.get('file', ev.get('error'))} · benchmark C12: {result.get('benchmark', {}).get('file', 'não executado')}"]
    (out / f"validation-{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if all(v in ("PASS", "REPORTED") for v in verdict.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
