"""C12 — benchmark descritivo grafo × lista plana (protocolo congelado antes da primeira medição).

Protocolo (não ajustar depois de ver resultados sem registrar um novo protocolo):

* tamanhos: 11, 50, 100 e 500 descritores ELEGÍVEIS (capacidades com ``resource_ref`` inerte) mais nós de
  apoio (``max(1, n//10)`` domínios e conceitos); semente fixa ``SEED``;
* topologia: cada capacidade pertence a um domínio sorteado (hubs médios de ~10 capacidades); com
  probabilidade 1/2 depende de outra capacidade sorteada; cada conceito dá contexto a ``min(2, domínios)``
  domínios. Densidade, grau máximo e nº de arestas reais são publicados;
* consultas: ``QUERIES`` consultas fixas por tamanho, de 1 a 3 sementes sorteadas entre todos os nós;
  o mesmo conjunto serve a todos os braços;
* braços: ``one_hop_graph`` (profundidade 1), ``multihop_graph`` e ``multihop_flat`` (mesmo algoritmo, lista
  plana varrida inteira a cada expansão). Ordem dos braços girada a cada repetição;
* latência: ``WARMUP`` repetições descartadas e ``REPETITIONS`` medidas do conjunto completo de consultas
  (``time.perf_counter_ns``, coleta de lixo desligada); construção da fixture e dos índices fica fora;
* preparação: frio (primeira construção do processo, por tamanho) e quente (mediana de ``REPETITIONS``);
* memória aproximada: ``tracemalloc`` (bytes ainda referenciados) na construção de CADA estrutura isolada
  a partir dos mesmos descritores: grafo (nós, arestas e índices) × dados planos (nós, arestas e dicionário de
  nós, sem índices de adjacência); a diferença é TOTAL (o Graph também valida/copia metadata e mantém outras
  estruturas), não uma atribuição causal exclusiva ao índice; o mesmo vale para a preparação;
* varredura plana: UMA passagem pela lista por expansão (coleta entradas e saídas juntas); versão 2, ver RELATORIO.md;
* trabalho: arestas avaliadas (lógicas), materializadas e varridas fisicamente, e tamanho da saída em bytes.

Descritivo: sem limiar, sem alegação de economia de tokens ou de ganho de inteligência, e nenhuma conclusão
a partir de uma diferença isolada de tempo.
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
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from experiments.nexus.graph_core import Edge, Graph, Node, ResourceRef  # noqa: E402
from experiments.nexus.selective_activation import activation as sa  # noqa: E402

SEED = 20261230
SIZES = (11, 50, 100, 500)
QUERIES = 20
WARMUP = 3
REPETITIONS = 30
ACTIVITY = "bench"
ARM_NAMES = ("one_hop_graph", "multihop_graph", "multihop_flat")


def generate(n: int, seed: int = SEED) -> tuple[list[dict], list[tuple[str, str, str]], list[list[str]]]:
    """Descritores, arestas (origem, tipo, destino) e consultas, totalmente determinados por (n, seed)."""
    rng = random.Random(f"{seed}:{n}")
    n_support = max(1, n // 10)
    nodes: list[dict] = []
    for i in range(n_support):
        nodes.append({"node_id": f"d{i:04d}", "kind": "domain", "label": f"Domain {i}", "resource_ref": None})
    for i in range(n_support):
        nodes.append({"node_id": f"k{i:04d}", "kind": "concept", "label": f"Concept {i}", "resource_ref": None})
    for i in range(n):
        nodes.append({"node_id": f"c{i:04d}", "kind": "capability", "label": f"Capability {i}",
                      "resource_ref": ("capability", f"synthetic_{i}")})
    edges: list[tuple[str, str, str]] = []
    for i in range(n):
        edges.append((f"c{i:04d}", "belongs_to", f"d{rng.randrange(n_support):04d}"))
        if n > 1 and rng.random() < 0.5:
            j = rng.choice([x for x in range(n) if x != i])
            edges.append((f"c{i:04d}", "depends_on", f"c{j:04d}"))
    for i in range(n_support):
        for d in rng.sample(range(n_support), min(2, n_support)):
            edges.append((f"k{i:04d}", "provides_context_to", f"d{d:04d}"))
    edges = sorted(set(edges))
    ids = [d["node_id"] for d in nodes]
    queries = [rng.sample(ids, rng.randint(1, 3)) for _ in range(QUERIES)]
    return nodes, edges, queries


def fingerprint(nodes, edges, queries) -> str:
    blob = json.dumps([nodes, edges, queries], sort_keys=True, ensure_ascii=True).encode()
    return hashlib.sha256(blob).hexdigest()


def build_graph(nodes: list[dict], edges: list[tuple[str, str, str]]) -> Graph:
    g = Graph()
    for d in nodes:
        g.add_node(d["node_id"], d["kind"], d["label"], resource_ref=d["resource_ref"])
    for s, t, d in edges:
        g.add_edge(s, d, t, "fixture")
    return g


def build_flat(nodes: list[dict], edges: list[tuple[str, str, str]]) -> sa.FlatAdjacency:
    """Dados planos independentes de qualquer Graph: nós em dicionário e lista de arestas, sem índices."""
    ns = [Node(d["node_id"], d["kind"], d["label"], "", {}, None if d["resource_ref"] is None else ResourceRef(*d["resource_ref"]))
          for d in nodes]
    es = [Edge(s, d, t, "fixture") for s, t, d in edges]
    return sa.FlatAdjacency(nodes=ns, edges=es)


def _stats(raw: list[float]) -> dict:
    q = statistics.quantiles(raw, n=4)
    return {"median": statistics.median(raw), "q1": q[0], "q3": q[2], "min": min(raw), "max": max(raw),
            "stdev": statistics.stdev(raw), "raw": raw}


def _timed(fn) -> int:
    gc.collect()
    gc.disable()
    try:
        t0 = time.perf_counter_ns()
        fn()
        return time.perf_counter_ns() - t0
    finally:
        gc.enable()


def _memory(nodes, edges) -> dict:
    gc.collect()
    tracemalloc.start()
    base = tracemalloc.get_traced_memory()[0]
    flat = build_flat(nodes, edges)
    flat_bytes = tracemalloc.get_traced_memory()[0] - base
    del flat
    gc.collect()
    base = tracemalloc.get_traced_memory()[0]
    g = build_graph(nodes, edges)
    graph_bytes = tracemalloc.get_traced_memory()[0] - base
    tracemalloc.stop()
    del g
    return {"graph_bytes": graph_bytes, "flat_bytes": flat_bytes, "graph_minus_flat_bytes": graph_bytes - flat_bytes,
            "method": "tracemalloc (bytes ainda referenciados), cada estrutura construída isoladamente dos mesmos descritores",
            "caveat": ("a diferença é TOTAL entre as duas construções: o Graph valida e copia metadata, mantém tabelas de nós, "
                       "índices de saída/entrada e de ativação; o plano constrói Node/Edge direto. Não é atribuível só ao índice.")}


def run_size(n: int, repetitions: int = REPETITIONS, warmup: int = WARMUP) -> dict:
    nodes, edges, queries = generate(n)
    fp = fingerprint(nodes, edges, queries)
    prep_cold = {"graph_ns": _timed(lambda: build_graph(nodes, edges)), "flat_ns": _timed(lambda: build_flat(nodes, edges))}
    prep_warm = {"graph_ns": _stats([_timed(lambda: build_graph(nodes, edges)) for _ in range(repetitions)]),
                 "flat_ns": _stats([_timed(lambda: build_flat(nodes, edges)) for _ in range(repetitions)])}
    g = build_graph(nodes, edges)
    flat = build_flat(nodes, edges)
    degrees = [len(g.outgoing(x.node_id)) + len(g.incoming(x.node_id)) for x in g.nodes()]
    arms = {
        "one_hop_graph": lambda q: sa.discover(g, ACTIVITY, q, sa.ONE_HOP_CONFIG),
        "multihop_graph": lambda q: sa.discover(g, ACTIVITY, q),
        "multihop_flat": lambda q: sa.discover(g, ACTIVITY, q, adjacency=flat),
    }
    # Conteúdo determinista: trabalho, tamanho da saída e equivalência lógica grafo × plano (fora da medição).
    work: dict[str, dict] = {}
    logical: dict[str, list[str]] = {}
    for name, fn in arms.items():
        results = [fn(q) for q in queries]
        logical[name] = [json.dumps({k: v for k, v in r.items() if k != "physical"}, sort_keys=True) for r in results]
        work[name] = {
            "mean_evaluated_edges": statistics.fmean(r["counts"]["evaluated_edges"] for r in results),
            "mean_materialized_edges": statistics.fmean(r["counts"]["materialized_edges"] for r in results),
            "mean_scanned_edges_physical": statistics.fmean(r["physical"]["scanned_edges"] for r in results),
            "mean_expanded_states": statistics.fmean(r["counts"]["expanded_states"] for r in results),
            "mean_output_bytes": statistics.fmean(len(json.dumps(r)) for r in results),
            "mean_candidates_bytes": statistics.fmean(len(json.dumps(r["candidates"])) for r in results),
            "partial_queries": sum(r["partial"] for r in results), "unresolved_queries": sum(r["unresolved"] for r in results),
        }
    identical = logical["multihop_graph"] == logical["multihop_flat"]
    # Latência: ordem dos braços girada a cada repetição; cada repetição executa o conjunto completo de consultas.
    raw: dict[str, list[float]] = {name: [] for name in arms}
    names = list(arms)
    for rep in range(warmup + repetitions):
        order = names[rep % len(names):] + names[:rep % len(names)]
        for name in order:
            fn = arms[name]
            dt = _timed(lambda: [fn(q) for q in queries])
            if rep >= warmup:
                raw[name].append(dt / len(queries))
    latency = {name: _stats(vals) for name, vals in raw.items()}
    ratio = [f / m for f, m in zip(raw["multihop_flat"], raw["multihop_graph"])]
    return {
        "requested_eligible": n, "actual_nodes": len(g), "actual_edges": g.edge_count,
        "eligible_capabilities": sum(1 for x in g.nodes("capability")), "max_degree": max(degrees),
        "mean_degree": statistics.fmean(degrees), "edge_density": g.edge_count / (len(g) * (len(g) - 1)),
        "queries": len(queries), "query_set": queries, "seed": SEED, "fingerprint": fp, "logical_identical_graph_vs_flat": identical,
        "preparation": {"cold": prep_cold, "warm": prep_warm}, "latency_ns_per_query": latency,
        "flat_over_graph_ratio": _stats(ratio), "work": work, "memory": _memory(nodes, edges),
    }


def environment() -> dict:
    here = Path(__file__).resolve().parent

    def git(*args):
        try:
            return subprocess.run(["git", *args], capture_output=True, text=True, timeout=10, cwd=here).stdout.strip()
        except Exception:  # noqa: BLE001 - informativo
            return "unavailable"
    src = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in sorted(here.glob("*.py"))}
    return {"python": sys.version, "implementation": platform.python_implementation(), "platform": platform.platform(),
            "machine": platform.machine(), "processor": platform.processor(), "git_commit": git("rev-parse", "HEAD"),
            "git_dirty": bool(git("status", "--porcelain", "--", ".")), "source_sha256_prefix": src}


def run(sizes=SIZES, repetitions: int = REPETITIONS, warmup: int = WARMUP) -> dict:
    return {
        "protocol": {"seed": SEED, "queries": QUERIES, "warmup": warmup, "repetitions": repetitions, "sizes": list(sizes),
                     "clock": "time.perf_counter_ns", "gc": "disabled during timing", "arms": list(ARM_NAMES),
                     "config": {k: getattr(sa.DEFAULT_CONFIG, k) for k in sa.CONFIG_BOUNDS}},
        "environment": environment(),
        "results": [run_size(n, repetitions, warmup) for n in sizes],
    }


def to_markdown(rep: dict) -> str:
    env = rep["environment"]
    lines = ["# C12 — benchmark grafo × lista plana (descritivo)", "",
             f"Python `{env['python'].splitlines()[0]}` · `{env['platform']}` · commit `{env['git_commit']}` "
             f"(árvore suja: {env['git_dirty']}) · semente {rep['protocol']['seed']} · {rep['protocol']['queries']} consultas · "
             f"{rep['protocol']['repetitions']} repetições (+{rep['protocol']['warmup']} de aquecimento) com ordem dos braços girada.", "",
             "Tempos em µs **por consulta** (mediana; Q1–Q3; mín–máx entre repetições). Sem limiar, sem alegação de economia de tokens "
             "nem de ganho de inteligência; diferenças de tempo isoladas não sustentam conclusão.", ""]
    for r in rep["results"]:
        lines += [f"## N = {r['requested_eligible']} elegíveis ({r['actual_nodes']} nós, {r['actual_edges']} arestas)", "",
                  f"Grau médio {r['mean_degree']:.2f}, máximo {r['max_degree']}; densidade {r['edge_density']:.4f}; impressão `{r['fingerprint'][:16]}`; "
                  f"grafo × plano logicamente idênticos: **{r['logical_identical_graph_vs_flat']}**.", "",
                  "| Braço | mediana | Q1–Q3 | mín–máx | aval. | matér. | varridas fís. | expandidos | saída (B) | parciais |", "|---|---|---|---|---|---|---|---|---|---|"]
        for name in rep["protocol"]["arms"]:
            s, w = r["latency_ns_per_query"][name], r["work"][name]
            lines.append(f"| {name} | {s['median'] / 1000:.1f} | {s['q1'] / 1000:.1f}–{s['q3'] / 1000:.1f} | {s['min'] / 1000:.1f}–{s['max'] / 1000:.1f} | "
                         f"{w['mean_evaluated_edges']:.1f} | {w['mean_materialized_edges']:.1f} | {w['mean_scanned_edges_physical']:.0f} | "
                         f"{w['mean_expanded_states']:.1f} | {w['mean_output_bytes']:.0f} | {w['partial_queries']} |")
        q = r["flat_over_graph_ratio"]
        p, m = r["preparation"], r["memory"]
        lines += ["", f"Razão plano/grafo (multissalto, por repetição): mediana {q['median']:.2f} (Q1–Q3 {q['q1']:.2f}–{q['q3']:.2f}, mín–máx {q['min']:.2f}–{q['max']:.2f}).",
                  f"Preparação (µs): grafo frio {p['cold']['graph_ns'] / 1000:.0f}, quente {p['warm']['graph_ns']['median'] / 1000:.0f}; "
                  f"plano frio {p['cold']['flat_ns'] / 1000:.0f}, quente {p['warm']['flat_ns']['median'] / 1000:.0f}.",
                  f"Memória aproximada (KiB): grafo {m['graph_bytes'] / 1024:.1f}; dados planos {m['flat_bytes'] / 1024:.1f}; "
                  f"diferença total grafo − plano ≈ {m['graph_minus_flat_bytes'] / 1024:.1f} (inclui validação/cópia de metadata, tabelas de nós e índices; "
                  "não é atribuível só ao índice).", ""]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    out = Path(argv[0]) if argv else Path(__file__).resolve().parent / "results"
    out.mkdir(parents=True, exist_ok=True)
    rep = run()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (out / f"benchmark-{stamp}.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    md = to_markdown(rep)
    (out / f"benchmark-{stamp}.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
