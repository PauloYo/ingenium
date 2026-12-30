"""Avaliação de relevância dos braços sobre os cenários pré-registrados (N0.4-C, C09).

Uso (da raiz do repositório): ``python -m experiments.nexus.selective_activation.evaluate [DIR]``.
Grava ``evaluation-<data>.json`` e ``.md`` em DIR (padrão: ``results/``). O CONTEÚDO do relatório é
determinista (sem tempos); só o nome do arquivo leva carimbo de data. Os casos reservados são
executados apenas aqui, na rodada final; nada é ajustado depois (ver PREREGISTRATION.md).

Braços: ``one_hop`` (mesma política, profundidade ≤ 1), ``multihop_graph`` (candidata),
``multihop_flat`` (mesmo algoritmo sobre lista plana), ``full_catalogue`` (referência sem ranking,
não é concorrente) e, separadamente, a busca direta por IDs conhecidos.
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..graph_core import Graph
from . import activation as sa
from .fixtures import GRAPHS, graph_fingerprint
from .scenarios import DIRECT_CHECKS, SCENARIOS, scenarios_fingerprint

ARMS = ("one_hop", "multihop_graph", "multihop_flat", "full_catalogue")
ACTIVITY = "eval"


def full_catalogue(graph: Graph) -> list[str]:
    """Todos os IDs elegíveis (capability com resource_ref), sem ranking."""
    return sorted(n.node_id for n in graph.nodes("capability") if n.resource_ref is not None)


def metrics(returned: list[str], gold: list[str]) -> dict[str, Any]:
    """TP/FP/FN, precision@K e recall@K; N/A (None) quando o denominador é zero, nunca 0 nem exclusão."""
    ret, gld = set(returned), set(gold)
    tp, fp, fn = len(ret & gld), len(ret - gld), len(gld - ret)
    return {"returned": sorted(ret), "expected": sorted(gld), "tp": tp, "fp": fp, "fn": fn,
            "candidate_count": len(returned),
            "precision": tp / len(ret) if ret else None, "recall": tp / len(gld) if gld else None,
            "exact_set": ret == gld, "correct_no_result": not gld and not ret,
            "missing": sorted(gld - ret), "extra": sorted(ret - gld)}


def _run_arm(scenario: dict, graph: Graph, arm: str) -> dict[str, Any]:
    seeds = scenario["seeds"]
    if arm == "full_catalogue":
        ids = full_catalogue(graph)
        row = metrics(ids, scenario["gold"])
        row.update(mode="reference", unresolved=not ids, partial=False, work=None, catalogue_size=len(ids),
                   coverage=(len(set(scenario["gold"]) & set(ids)) / len(scenario["gold"])) if scenario["gold"] else None)
        return row
    if arm == "one_hop":
        r = sa.discover(graph, ACTIVITY, seeds, sa.ONE_HOP_CONFIG)
    elif arm == "multihop_graph":
        r = sa.discover(graph, ACTIVITY, seeds)
    else:
        r = sa.discover(graph, ACTIVITY, seeds, adjacency=sa.FlatAdjacency(graph))
    row = metrics([c["node_id"] for c in r["candidates"]], scenario["gold"])
    row.update(mode=r["mode"], unresolved=r["unresolved"], partial=r["partial"], termination=r["termination"],
               work={**r["counts"], "pruning": r["pruning"], "eligible_reached": r["eligible_reached"]},
               physical=r["physical"], _logical=json.dumps({k: v for k, v in r.items() if k != "physical"},
                                                           sort_keys=True))
    return row


def _mean(values: list[float]) -> tuple[float | None, int]:
    defined = [v for v in values if v is not None]
    return (sum(defined) / len(defined) if defined else None), len(values) - len(defined)


def aggregate(rows: list[dict]) -> dict[str, Any]:
    tp, fp, fn = (sum(r[k] for r in rows) for k in ("tp", "fp", "fn"))
    mp, np_ = _mean([r["precision"] for r in rows])
    mr, nr = _mean([r["recall"] for r in rows])
    return {"cases": len(rows), "tp": tp, "fp": fp, "fn": fn,
            "micro_precision": tp / (tp + fp) if tp + fp else None, "micro_recall": tp / (tp + fn) if tp + fn else None,
            "macro_precision": mp, "macro_precision_na": np_, "macro_recall": mr, "macro_recall_na": nr,
            "exact_set_cases": sum(r["exact_set"] for r in rows), "correct_no_result_cases": sum(r["correct_no_result"] for r in rows),
            "unresolved_cases": sum(r["unresolved"] for r in rows), "partial_cases": sum(r["partial"] for r in rows),
            "failure_cases": [r["id"] for r in rows if not r["exact_set"]]}


def evaluate() -> dict[str, Any]:
    graphs = {name: build() for name, build in GRAPHS.items()}
    cases: list[dict] = []
    for sc in SCENARIOS:
        g = graphs[sc["graph"]]
        arms = {arm: _run_arm(sc, g, arm) for arm in ARMS}
        identical = arms["multihop_graph"].pop("_logical") == arms["multihop_flat"].pop("_logical")
        arms["one_hop"].pop("_logical")
        cases.append({"id": sc["id"], "split": sc["split"], "graph": sc["graph"], "task": sc["task"],
                      "seeds": sc["seeds"], "tags": sc["tags"], "graph_flat_logically_identical": identical,
                      "arms": arms})
    summary: dict[str, Any] = {}
    for split in ("dev", "reserved"):
        summary[split] = {}
        for arm in ARMS:
            rows = [{"id": c["id"], **c["arms"][arm]} for c in cases if c["split"] == split]
            summary[split][arm] = aggregate(rows)
    direct = []
    for chk in DIRECT_CHECKS:
        r = sa.select_known(graphs[chk["graph"]], ACTIVITY, chk["known"])
        got = sorted(c["node_id"] for c in r["candidates"])
        direct.append({"id": chk["id"], "known": chk["known"], "returned": got, "expected": sorted(chk["expected"]),
                       "ok": got == sorted(chk["expected"]), "traversal": r["counts"]["evaluated_edges"],
                       "catalogue_size": len(full_catalogue(graphs[chk["graph"]]))})
    return {
        "protocol": {"k": sa.DEFAULT_CONFIG.top_k, "config": asdict(sa.DEFAULT_CONFIG),
                     "arms": list(ARMS), "attenuation": {k: list(v) for k, v in sa.ATTENUATION.items()}},
        "fixtures": {name: {"nodes": len(g), "edges": g.edge_count, "sha256": graph_fingerprint(g)} for name, g in graphs.items()},
        "scenarios_sha256": scenarios_fingerprint(),
        "cases": cases, "summary": summary, "direct": direct,
        "graph_flat_all_identical": all(c["graph_flat_logically_identical"] for c in cases),
    }


def _f(v: float | None) -> str:
    return "N/A" if v is None else f"{v:.2f}"


def to_markdown(rep: dict) -> str:
    lines = ["# C09 — avaliação de relevância (pré-registrada)", "",
             "Conteúdo determinista; sem tempos. Métricas por caso e agregadas, desenvolvimento e reservado separados. "
             "N/A = denominador zero (não vira zero nem é excluído). Sem limiar de melhoria: resultado negativo é válido.", "",
             f"Fixtures: " + "; ".join(f"{k} {v['nodes']} nós/{v['edges']} arestas `{v['sha256'][:12]}`" for k, v in rep["fixtures"].items())
             + f" · cenários `{rep['scenarios_sha256'][:12]}`", ""]
    for split in ("dev", "reserved"):
        lines += [f"## Agregado — {'desenvolvimento' if split == 'dev' else 'reservado'}", "",
                  "| Braço | casos | TP | FP | FN | precisão micro | recall micro | precisão macro (N/A) | recall macro (N/A) | exatos | sem resultado correto | irresolvidos | parciais |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for arm in ARMS:
            a = rep["summary"][split][arm]
            lines.append(f"| {arm} | {a['cases']} | {a['tp']} | {a['fp']} | {a['fn']} | {_f(a['micro_precision'])} | {_f(a['micro_recall'])} | "
                         f"{_f(a['macro_precision'])} ({a['macro_precision_na']}) | {_f(a['macro_recall'])} ({a['macro_recall_na']}) | "
                         f"{a['exact_set_cases']} | {a['correct_no_result_cases']} | {a['unresolved_cases']} | {a['partial_cases']} |")
        lines.append("")
    lines += ["`full_catalogue` é referência sem ranking (todos os elegíveis); não é concorrente nem prova custo de leitura equivalente.", "",
              "## Por caso", "", "| Caso | Divisão | Braço | Devolvidos | Esperados | TP/FP/FN | P@K | R@K | exato | irres. | parcial | avaliadas/materializadas |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in rep["cases"]:
        for arm in ARMS:
            r = c["arms"][arm]
            ret = f"{len(r['returned'])} (catálogo)" if arm == "full_catalogue" else ", ".join(i.split(":")[1] for i in r["returned"]) or "—"
            exp = ", ".join(i.split(":")[1] for i in r["expected"]) or "—"
            work = "—" if r["work"] is None else f"{r['work']['evaluated_edges']}/{r['work']['materialized_edges']}"
            lines.append(f"| {c['id']} | {c['split']} | {arm} | {ret} | {exp} | {r['tp']}/{r['fp']}/{r['fn']} | {_f(r['precision'])} | "
                         f"{_f(r['recall'])} | {'sim' if r['exact_set'] else 'não'} | {'sim' if r['unresolved'] else 'não'} | "
                         f"{'sim' if r['partial'] else 'não'} | {work} |")
    lines += ["", f"Grafo × lista plana logicamente idênticos em todos os cenários: **{rep['graph_flat_all_identical']}**.", "",
              "## Caminho direto (separado, não é oráculo)", "", "| Verificação | Alvos | Devolvidos | OK | Arestas avaliadas |", "|---|---|---|---|---|"]
    for d in rep["direct"]:
        lines.append(f"| {d['id']} | {', '.join(d['known'])} | {', '.join(d['returned'])} | {'sim' if d['ok'] else 'NÃO'} | {d['traversal']} |")
    lines += ["", "## Falhas e parcialidades (todas relatadas)", ""]
    for c in rep["cases"]:
        for arm in ("one_hop", "multihop_graph"):
            r = c["arms"][arm]
            if not r["exact_set"] or r["partial"]:
                lines.append(f"- {c['id']} / {arm}: faltaram {r['missing'] or '—'}; sobraram {r['extra'] or '—'}"
                             f"{'; PARCIAL (' + r['termination'] + ')' if r['partial'] else ''}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    out = Path(argv[0]) if argv else Path(__file__).resolve().parent / "results"
    out.mkdir(parents=True, exist_ok=True)
    rep = evaluate()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (out / f"evaluation-{stamp}.json").write_text(json.dumps(rep, indent=1, ensure_ascii=True), encoding="utf-8")
    md = to_markdown(rep)
    (out / f"evaluation-{stamp}.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
