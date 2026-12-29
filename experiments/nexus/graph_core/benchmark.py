"""A14 — benchmark descritivo do Graph Core (protocolo congelado antes da primeira medição).

Protocolo (não ajustar depois de ver os resultados sem registrar um novo protocolo):

* tamanhos: 11, 50, 100 e 500 descritores sintéticos; semente fixa ``SEED``;
* composição: 10% domínios (mín. 1), 10% conceitos (mín. 1), o resto capacidades com
  ``resource_ref`` inerte; cada nó emite ``OUT_DEGREE`` arestas para destinos distintos
  (tipo sorteado), logo arestas = N * min(OUT_DEGREE, N-1);
* cargas: construção; ``get_node`` de todos os nós (ordem embaralhada fixa); ``outgoing``
  e ``incoming`` de todos os nós; ``set_activation``, ``get_activation`` de todos os nós numa
  atividade e ``clear_activity``;
* ``WARMUP`` repetições descartadas e ``REPETITIONS`` repetições medidas por carga, com
  ``time.perf_counter_ns`` e coleta de lixo desligada durante a medição;
* mediana, mín., máx., quartis e desvio-padrão sobre os tempos brutos (também gravados);
* memória aproximada: ``tracemalloc`` (bytes alocados e ainda referenciados após construir),
  numa passada separada, pois o tracemalloc distorce o tempo;
* referência informativa: catálogo plano (dict id -> tupla) com os mesmos descritores.
  Serve só para dimensionar o custo do grafo num catálogo pequeno; não é um critério.

Sem limiar de latência e sem alegação de economia de tokens: a Entrega A só mede o grafo.
"""

from __future__ import annotations

import gc
import hashlib
import json
import platform
import random
import statistics
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path

if __package__ in (None, ""):  # execução direta: python benchmark.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from graph_core import RELATION_TYPES, Graph  # noqa: E402

SEED = 20261229
SIZES = (11, 50, 100, 500)
OUT_DEGREE = 3
WARMUP = 3
REPETITIONS = 30
ACTIVITY = "bench"
_TYPES = sorted(RELATION_TYPES)


def generate(n: int, seed: int = SEED) -> tuple[list[dict], list[tuple[str, str, str]]]:
    """Descritores e arestas sintéticos, totalmente determinados por (n, seed)."""
    rng = random.Random(f"{seed}:{n}")
    n_domain, n_concept = max(1, n // 10), max(1, n // 10)
    nodes = []
    for i in range(n):
        if i < n_domain:
            kind, ref = "domain", None
        elif i < n_domain + n_concept:
            kind, ref = "concept", None
        else:
            kind, ref = "capability", ("capability", f"synthetic_{i}")
        nodes.append({"node_id": f"n{i:04d}", "kind": kind, "label": f"Node {i}",
                      "description": f"Synthetic descriptor {i}", "metadata": {"seq": str(i)},
                      "resource_ref": ref})
    edges = []
    for i in range(n):
        targets = rng.sample([j for j in range(n) if j != i], min(OUT_DEGREE, n - 1))
        edges += [(f"n{i:04d}", f"n{j:04d}", rng.choice(_TYPES)) for j in targets]
    return nodes, edges


def fingerprint(nodes: list[dict], edges: list[tuple[str, str, str]]) -> str:
    blob = json.dumps([nodes, edges], sort_keys=True, ensure_ascii=True).encode()
    return hashlib.sha256(blob).hexdigest()


def build(nodes: list[dict], edges: list[tuple[str, str, str]]) -> Graph:
    g = Graph()
    for d in nodes:
        g.add_node(**d)
    for s, t, r in edges:
        g.add_edge(s, t, r, "fixture")
    return g


def _stats(raw_ns: list[int], ops: int) -> dict:
    q = statistics.quantiles(raw_ns, n=4)
    med = statistics.median(raw_ns)
    return {
        "operations_per_repetition": ops,
        "median_ns_total": med,
        "median_ns_per_op": med / ops,
        "min_ns_total": min(raw_ns), "max_ns_total": max(raw_ns),
        "q1_ns_total": q[0], "q3_ns_total": q[2],
        "stdev_ns_total": statistics.stdev(raw_ns),
        "raw_ns_total": raw_ns,
    }


def _measure(fn, setup=None) -> list[int]:
    """Roda ``fn`` WARMUP+REPETITIONS vezes; ``setup`` (fora da medição) devolve o argumento."""
    raw = []
    for rep in range(WARMUP + REPETITIONS):
        arg = setup() if setup else None
        gc.collect()
        gc.disable()
        try:
            t0 = time.perf_counter_ns()
            fn(arg) if setup else fn()
            dt = time.perf_counter_ns() - t0
        finally:
            gc.enable()
        if rep >= WARMUP:
            raw.append(dt)
    return raw


def _memory(nodes, edges) -> dict:
    gc.collect()
    tracemalloc.start()
    base = tracemalloc.get_traced_memory()[0]
    flat = {d["node_id"]: (d["kind"], d["label"], d["description"], tuple(d["metadata"].items()), d["resource_ref"])
            for d in nodes}
    flat_bytes = tracemalloc.get_traced_memory()[0] - base
    del flat
    gc.collect()
    base = tracemalloc.get_traced_memory()[0]
    g = build(nodes, edges)
    graph_bytes = tracemalloc.get_traced_memory()[0] - base
    mid = tracemalloc.get_traced_memory()[0]
    for d in nodes:
        g.set_activation(ACTIVITY, d["node_id"], 0.5)
    activation_bytes = tracemalloc.get_traced_memory()[0] - mid
    tracemalloc.stop()
    return {"flat_catalog_bytes": flat_bytes, "graph_bytes": graph_bytes,
            "graph_bytes_per_node": graph_bytes / len(nodes),
            "activation_bytes_all_nodes": activation_bytes, "method": "tracemalloc (bytes ainda referenciados)"}


def run_size(n: int) -> dict:
    nodes, edges = generate(n)
    ids = [d["node_id"] for d in nodes]
    order = ids[:]
    random.Random(f"{SEED}:{n}:order").shuffle(order)
    g = build(nodes, edges)
    flat = {d["node_id"]: d for d in nodes}
    res: dict = {"requested_nodes": n, "actual_nodes": len(g), "actual_edges": g.edge_count,
                 "fingerprint": fingerprint(nodes, edges), "workloads": {}}
    w = res["workloads"]
    w["construct_graph"] = _stats(_measure(lambda: build(nodes, edges)), len(nodes) + len(edges))
    w["construct_flat_catalog_reference"] = _stats(
        _measure(lambda: {d["node_id"]: (d["kind"], d["label"], d["description"], d["resource_ref"]) for d in nodes}), len(nodes))
    w["get_node"] = _stats(_measure(lambda: [g.get_node(i) for i in order]), n)
    w["get_flat_catalog_reference"] = _stats(_measure(lambda: [flat[i] for i in order]), n)
    w["outgoing_one_hop"] = _stats(_measure(lambda: [g.outgoing(i) for i in order]), n)
    w["incoming_one_hop"] = _stats(_measure(lambda: [g.incoming(i) for i in order]), n)
    fresh = lambda: build(nodes, edges)  # noqa: E731
    w["set_activation"] = _stats(_measure(lambda gg: [gg.set_activation(ACTIVITY, i, 0.5) for i in order], setup=fresh), n)

    def prepared():
        gg = build(nodes, edges)
        for i in ids:
            gg.set_activation(ACTIVITY, i, 0.5)
        return gg

    w["get_activation"] = _stats(_measure(lambda gg: [gg.get_activation(ACTIVITY, i) for i in order], setup=prepared), n)
    w["clear_activity"] = _stats(_measure(lambda gg: gg.clear_activity(ACTIVITY), setup=prepared), n)
    res["memory"] = _memory(nodes, edges)
    return res


def environment() -> dict:
    def git(*args):
        try:
            return subprocess.run(["git", *args], capture_output=True, text=True, timeout=10,
                                  cwd=Path(__file__).resolve().parent).stdout.strip()
        except Exception:  # noqa: BLE001 - informativo
            return "unavailable"
    src = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
           for p in sorted(Path(__file__).resolve().parent.glob("*.py"))}
    return {"python": sys.version, "implementation": platform.python_implementation(),
            "platform": platform.platform(), "machine": platform.machine(),
            "processor": platform.processor(), "git_commit": git("rev-parse", "HEAD"),
            "git_dirty": bool(git("status", "--porcelain", "--", ".")), "source_sha256_prefix": src}


def run(sizes=SIZES) -> dict:
    return {
        "protocol": {"seed": SEED, "out_degree": OUT_DEGREE, "warmup": WARMUP, "repetitions": REPETITIONS,
                     "sizes": list(sizes), "clock": "time.perf_counter_ns", "gc": "disabled during timing",
                     "relation_types": _TYPES},
        "environment": environment(),
        "results": [run_size(n) for n in sizes],
    }


def to_markdown(report: dict) -> str:
    lines = ["# A14 — benchmark do Graph Core (descritivo)", "",
             f"Python: `{report['environment']['python'].splitlines()[0]}` · `{report['environment']['platform']}`",
             f"Commit: `{report['environment']['git_commit']}` · semente {report['protocol']['seed']} · "
             f"{report['protocol']['repetitions']} repetições (+{report['protocol']['warmup']} de aquecimento)", "",
             "Tempos em microssegundos **por operação** (mediana; quartis Q1–Q3 entre parênteses). Sem limiar nem alegação de ganho.", "",
             "| Carga | " + " | ".join(f"N={r['requested_nodes']} ({r['actual_edges']} arestas)" for r in report["results"]) + " |",
             "|---|" + "---|" * len(report["results"])]
    for name in report["results"][0]["workloads"]:
        cells = []
        for r in report["results"]:
            s = r["workloads"][name]
            ops = s["operations_per_repetition"]
            cells.append(f"{s['median_ns_per_op'] / 1000:.2f} ({s['q1_ns_total'] / ops / 1000:.2f}–{s['q3_ns_total'] / ops / 1000:.2f})")
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    lines += ["", "Memória aproximada (tracemalloc, KiB):", "",
              "| N | catálogo plano | grafo | grafo/nó (B) | ativação (todos os nós) |", "|---|---|---|---|---|"]
    for r in report["results"]:
        m = r["memory"]
        lines.append(f"| {r['requested_nodes']} | {m['flat_catalog_bytes'] / 1024:.1f} | {m['graph_bytes'] / 1024:.1f} | "
                     f"{m['graph_bytes_per_node']:.0f} | {m['activation_bytes_all_nodes'] / 1024:.1f} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    out = Path(argv[0]) if argv else Path(__file__).resolve().parent / "results"
    out.mkdir(parents=True, exist_ok=True)
    report = run()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (out / f"benchmark-{stamp}.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    (out / f"benchmark-{stamp}.md").write_text(to_markdown(report), encoding="utf-8")
    print(to_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
