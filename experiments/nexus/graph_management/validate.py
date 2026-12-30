"""Validação reproduzível da Entrega N0.4-B: resultado por critério B01–B13.

Uso (a partir da raiz do repositório, com o ambiente de desenvolvimento ativo):

    python experiments/nexus/graph_management/validate.py [--skip-regression] [--skip-benchmark]
                                                           [--rounds N] [--out DIR]

Gera ``validation-<data>.json`` e ``.md`` com ambiente, commits, resultado por critério, testes de
A e de B (relatados separadamente), regressão da Synesis contra o commit EXATO do merge de A,
verificação de arquivos de produção e a repetição do benchmark A14 (A × B no mesmo ambiente).
Só escreve em ``--out``. Falhas de infraestrutura viram FAIL, nunca sucesso.
"""

from __future__ import annotations

import json
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
A_DIR = REPO / "experiments" / "nexus" / "graph_core"

# Linha de base: o commit EXATO do merge da Entrega A (PR #17), não um origin/main móvel.
BASE_COMMIT = "43f5af8b81b8efd1dc5495095d34aca6f9d005af"
PRODUCTION_PATHS = ("src/", "tests/", "pyproject.toml", "uv.lock", ".python-version", ".github/")
ALLOWED_PATHS = ("docs/", "experiments/nexus/")
A_CRITERIA = [f"A{i:02d}" for i in range(1, 15)]
B_CRITERIA = [f"B{i:02d}" for i in range(1, 14)]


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
        out = sh([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={xml_path}",
                  str(tests_dir)], check=False, timeout=1800)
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


class BaselineTree:
    """Worktree limpa do commit EXATO do merge de A, removida ao sair."""

    def __enter__(self) -> Path:
        sh(["git", "cat-file", "-e", f"{BASE_COMMIT}^{{commit}}"])
        self.dir = Path(tempfile.mkdtemp(prefix="ingenium-baseline-A-"))
        self.wt = self.dir / "wt"
        sh(["git", "worktree", "add", "-q", "--detach", str(self.wt), BASE_COMMIT])
        return self.wt

    def __exit__(self, *exc) -> None:
        sh(["git", "worktree", "remove", "--force", str(self.wt)], check=False)
        shutil.rmtree(self.dir, ignore_errors=True)


def run_regression() -> dict:
    """Suíte da Synesis (`pytest tests`) no commit de A e na árvore atual, mesmo ambiente."""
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


def production_and_a_check() -> dict:
    """Produção intocada, testes de A intactos e mudanças no código de A listadas."""
    changed = set(sh(["git", "diff", "--name-only", BASE_COMMIT]).stdout.split())
    changed |= set(sh(["git", "ls-files", "--others", "--exclude-standard"]).stdout.split())
    prod = sorted(p for p in changed if p.startswith(PRODUCTION_PATHS))
    outside = sorted(p for p in changed if not p.startswith(ALLOWED_PATHS) and not p.startswith("docs/"))
    a_tests = sorted(p for p in changed if p.startswith("experiments/nexus/graph_core/tests/"))
    a_code = sorted(p for p in changed if p.startswith("experiments/nexus/graph_core/") and p not in a_tests)
    return {"changed_vs_a_merge": sorted(changed), "production_files_changed": prod,
            "outside_allowed_paths": outside, "a_tests_changed": a_tests, "a_code_changed": a_code,
            "ok": not prod and not outside and not a_tests}


def _bench_once(tree: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    sh([sys.executable, str(tree / "experiments/nexus/graph_core/benchmark.py"), str(out)], cwd=tree, timeout=3600)
    files = sorted(out.glob("benchmark-*.json"))
    if not files:
        raise StepError(f"benchmark não gerou resultado em {out}")
    return json.loads(files[-1].read_text(encoding="utf-8"))


def run_benchmark(out: Path, rounds: int) -> dict:
    """Repete A14 no commit de A e na árvore atual, intercalados, no mesmo ambiente/protocolo."""
    runs: dict[str, list[dict]] = {"A": [], "B": []}
    with BaselineTree() as wt, tempfile.TemporaryDirectory() as tmp:
        for i in range(rounds):
            for side, tree in (("A", wt), ("B", REPO)):
                runs[side].append(_bench_once(tree, Path(tmp) / f"{side}{i}"))
    problems = []
    rows = []
    for idx, r0 in enumerate(runs["A"][0]["results"]):
        n = r0["requested_nodes"]
        for load in r0["workloads"]:
            def per_op(side: str) -> list[float]:
                return [run["results"][idx]["workloads"][load]["median_ns_per_op"] for run in runs[side]]
            a, b = per_op("A"), per_op("B")
            rows.append({"nodes": n, "workload": load,
                         "A_median_ns_per_op": statistics.median(a), "B_median_ns_per_op": statistics.median(b),
                         "ratio_B_over_A": statistics.median(b) / statistics.median(a),
                         "A_runs": a, "B_runs": b,
                         "A_spread": (max(a) - min(a)) / statistics.median(a),
                         "B_spread": (max(b) - min(b)) / statistics.median(b)})
        fa = {run["results"][idx]["fingerprint"] for run in runs["A"] + runs["B"]}
        if len(fa) != 1:
            problems.append(f"N={n}: cargas sintéticas diferentes entre os lados")
        mem_a = runs["A"][0]["results"][idx]["memory"]["graph_bytes"]
        mem_b = runs["B"][0]["results"][idx]["memory"]["graph_bytes"]
        rows.append({"nodes": n, "workload": "memory.graph_bytes", "A_median_ns_per_op": mem_a,
                     "B_median_ns_per_op": mem_b, "ratio_B_over_A": mem_b / mem_a})
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)
    (out / f"benchmark-compare-{stamp}.json").write_text(
        json.dumps({"rounds": rounds, "rows": rows, "environment": runs["B"][0]["environment"],
                    "protocol": runs["B"][0]["protocol"]}, indent=1), encoding="utf-8")
    lines = [f"# A14 repetido — A × B ({stamp})", "",
             f"Mesmo ambiente, mesmo protocolo, {rounds} rodadas intercaladas por lado. A = commit `{BASE_COMMIT[:8]}`; "
             "B = árvore atual. Valores em µs por operação (mediana das rodadas); razão = B/A; dispersão = (máx−mín)/mediana "
             "entre rodadas do mesmo lado. Descritivo: sem limiar e sem alegação de ganho.", "",
             "| N | carga | A µs/op | B µs/op | B/A | dispersão A | dispersão B |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        if r["workload"].startswith("memory"):
            lines.append(f"| {r['nodes']} | memória do grafo (bytes) | {r['A_median_ns_per_op']:.0f} | {r['B_median_ns_per_op']:.0f} | {r['ratio_B_over_A']:.3f} | — | — |")
        else:
            lines.append(f"| {r['nodes']} | {r['workload']} | {r['A_median_ns_per_op'] / 1000:.2f} | {r['B_median_ns_per_op'] / 1000:.2f} | "
                         f"{r['ratio_B_over_A']:.3f} | {r['A_spread']:.0%} | {r['B_spread']:.0%} |")
    (out / f"benchmark-compare-{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"files": f"benchmark-compare-{stamp}.json/.md", "rounds": rounds, "problems": problems, "ok": not problems}


def identify_environment() -> dict:
    return {
        "python": sys.version, "platform": platform.platform(),
        "commit": sh(["git", "rev-parse", "HEAD"]).stdout.strip(),
        "base_commit_A": BASE_COMMIT,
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
    rounds = int(argv[argv.index("--rounds") + 1]) if "--rounds" in argv else 3
    out.mkdir(parents=True, exist_ok=True)
    result: dict = {"commands": [f"{sys.executable} {Path(__file__).relative_to(REPO)} " + " ".join(argv)]}
    env = _guard("ambiente Git", identify_environment, result, "environment")
    commit = env.get("commit", "desconhecido")
    # Sem commit/ambiente identificado a evidência não é reprodutível: bloqueia a aceitação (REV-B04).
    env_ok = env.get("ok") is True and bool(env.get("commit"))

    verdict: dict[str, str] = {"ENV": "PASS" if env_ok else "FAIL"}
    empty = lambda crit: {c: {"tests": [], "passed": 0, "failed": 0} for c in crit}  # noqa: E731
    try:
        per_b, info_b = run_tests(HERE / "tests", "b", B_CRITERIA)
    except Exception as exc:  # noqa: BLE001
        per_b, info_b = empty(B_CRITERIA), {"ok": False, "error": str(exc)}
    try:
        per_a, info_a = run_tests(A_DIR / "tests", "a", A_CRITERIA)
    except Exception as exc:  # noqa: BLE001
        per_a, info_a = empty(A_CRITERIA), {"ok": False, "error": str(exc)}
    result.update(b_tests=info_b, a_tests=info_a, b_criteria_detail=per_b, a_criteria_detail=per_a)
    for c in B_CRITERIA[:11]:  # B01–B11 têm testes próprios
        d = per_b[c]
        verdict[c] = "PASS" if info_b["ok"] and d["tests"] and d["failed"] == 0 else "FAIL"

    chk = _guard("produção e testes de A", production_and_a_check, result, "production_check")
    a_ok = info_a["ok"] and all(per_a[c]["tests"] and per_a[c]["failed"] == 0 for c in A_CRITERIA[:12])
    reg: dict = {"skipped": True}
    if "--skip-regression" not in argv:
        reg = _guard("regressão", run_regression, result, "regression")
    else:
        result["regression"] = reg
    verdict["B12"] = "PASS" if a_ok and chk.get("ok") and reg.get("ok") else ("NOT RUN" if reg.get("skipped") else "FAIL")
    if not env_ok:  # evidência sem identificação do ambiente nunca fecha B12/B13
        verdict["B12"] = "FAIL"
    if "--skip-benchmark" in argv:
        verdict["B13"] = "NOT RUN"
    else:
        bench = _guard("benchmark", lambda: run_benchmark(out, rounds), result, "benchmark")
        verdict["B13"] = "REPORTED" if bench.get("ok") and env_ok else "FAIL"
    result["verdict"] = verdict
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (out / f"validation-{stamp}.json").write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    lines = [f"# Validação N0.4-B — {stamp}", ""]
    if not env_ok:
        lines += [f"**FALHA: ambiente/commit não identificado ({env.get('error', 'commit ausente')}). "
                  "Esta validação não pode ser aceita.**", ""]
    lines += [f"Commit `{commit}` · base A `{BASE_COMMIT[:8]}` · {platform.platform()} · Python {platform.python_version()}", "",
             "| Critério | Resultado | Testes |", "|---|---|---|"]
    lines.append(f"| ambiente | {verdict['ENV']} | — |")
    for c in B_CRITERIA:
        lines.append(f"| {c} | {verdict[c]} | {len(per_b[c]['tests'])} |")
    lines += ["", f"Testes de B: `{info_b.get('summary', info_b)}`", f"Testes de A (separados): `{info_a.get('summary', info_a)}` "
              f"— A01–A12 {'passam' if a_ok else 'FALHAM'}"]
    if "current" in reg:
        lines += ["", f"Regressão atual: `{reg['current']['summary']}`",
                  f"Linha de base (commit `{BASE_COMMIT[:8]}`, mesmo ambiente): `{reg['baseline']['summary']}`",
                  f"Skips (atual): {reg['current']['skip_reasons']}", f"Skips (base): {reg['baseline']['skip_reasons']}"]
    if reg.get("problems") or reg.get("error"):
        lines += [f"Problemas na regressão: {reg.get('problems') or reg.get('error')}"]
    lines += [f"Produção intocada: {chk.get('ok')} · fora de docs/ e experiments/nexus/: {chk.get('outside_allowed_paths', chk.get('error'))} "
              f"· testes de A alterados: {chk.get('a_tests_changed')} · código de A alterado: {chk.get('a_code_changed')}"]
    (out / f"validation-{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if all(v in ("PASS", "REPORTED") for v in verdict.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
