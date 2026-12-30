"""C02, C03, C04 — política fixa, descoberta multissalto e determinismo."""

import json

import pytest

from experiments.nexus.graph_core import Graph
from experiments.nexus.graph_core.fixture import build_catalog_graph
from experiments.nexus.selective_activation import activation as sa
from experiments.nexus.selective_activation.fixtures import build_lab_graph

from sa_helpers import as_json, build, cand, logical, snapshot, strengths


# --- C02: valores calculados à mão -------------------------------------------------------------------


def test_c02_domain_seed_matches_hand_calculation():
    g = build_catalog_graph()
    r = sa.discover(g, "t", ["domain:arquivos"])
    # domínio -> capacidades: belongs_to destino->origem 75%; conceito: provides_context_to destino->origem 80%
    assert strengths(r) == {"domain:arquivos": 1000, "concept:pasta_autorizada": 800,
                            "cap:buscar_arquivos": 750, "cap:info_arquivo": 750, "cap:ler_arquivo": 750,
                            "cap:listar_pasta": 750, "cap:maiores_arquivos": 750}
    assert r["termination"] == "exhausted" and r["partial"] is False


def test_c02_dependency_and_upward_belongs_to_with_floor_division():
    g = build_catalog_graph()
    r = sa.discover(g, "t", ["cap:interpretar_documentos"])
    s = strengths(r)
    assert s["cap:ler_arquivo"] == 850                      # depends_on origem->destino 85%
    assert s["domain:conhecimento"] == 500                  # belongs_to origem->destino 50%
    assert s["domain:arquivos"] == 425                      # 850 * 50 // 100
    assert s["concept:pasta_autorizada"] == 340             # 425 * 80 // 100
    assert s["cap:listar_pasta"] == 318                     # 425 * 75 // 100 = 318.75 -> 318 (piso)
    assert cand(r)[:2] == [("cap:interpretar_documentos", 1000), ("cap:ler_arquivo", 850)]


def test_c02_no_implicit_reverse_links():
    g = build_catalog_graph()
    # depends_on nunca percorre destino->origem
    assert "cap:interpretar_documentos" not in strengths(sa.discover(g, "t", ["cap:ler_arquivo"]))
    # provides_context_to nunca percorre origem->destino: conceito não chega ao domínio que ele contextualiza
    assert strengths(sa.discover(g, "t", ["concept:pasta_autorizada"])) == {"concept:pasta_autorizada": 1000}


def test_c02_rejected_directions_are_counted_as_evaluated_edges():
    g = build_catalog_graph()
    r = sa.discover(g, "t", ["concept:pasta_autorizada"])
    assert r["counts"]["evaluated_edges"] == 1 and r["pruning"]["direction"] == 1
    assert r["unresolved"] is True and r["candidates"] == []


def test_c02_threshold_is_inclusive_and_prunes_below():
    g = build_catalog_graph()
    kept = sa.discover(g, "t", [("cap:interpretar_documentos", 236)])    # 236*85//100 = 200 (>= 200)
    assert strengths(kept)["cap:ler_arquivo"] == 200
    pruned = sa.discover(g, "t", [("cap:interpretar_documentos", 235)])  # 235*85//100 = 199 (< 200)
    assert "cap:ler_arquivo" not in strengths(pruned)
    assert pruned["pruning"]["threshold"] >= 1


def test_c02_seed_below_floor_is_pruned_and_reported_not_silently_dropped():
    g = build_catalog_graph()
    r = sa.discover(g, "t", [("cap:ler_arquivo", 199)])
    assert r["activated"] == [] and r["pruning"]["threshold"] == 1 and r["unresolved"] is True


def test_c02_strict_attenuation_no_amplification_in_cycles():
    g = build(
        [("a", "capability"), ("b", "capability"), ("c", "capability")],
        [("a", "depends_on", "b"), ("b", "depends_on", "c"), ("c", "depends_on", "a"), ("b", "depends_on", "a")],
    )
    r = sa.discover(g, "t", [("a", 700)])
    s = strengths(r)
    assert s["a"] == 700 and s["b"] == 595 and s["c"] == 505     # 700*85//100; 595*85//100
    assert all(v <= 700 for v in s.values())
    for step in (st for v in r["activated"] for st in v["trace"]["steps"]):
        assert step["percent"] in (50, 75, 85, 80)               # só atenuação, nenhum ganho


def test_c02_trace_reports_direction_and_provenance():
    g = build_catalog_graph()
    r = sa.discover(g, "t", ["cap:interpretar_documentos"])
    ler = next(v for v in r["activated"] if v["node_id"] == "cap:ler_arquivo")
    assert ler["depth"] == 1 and ler["trace"]["seed"] == "cap:interpretar_documentos"
    assert ler["trace"]["steps"] == [{
        "from": "cap:interpretar_documentos", "to": "cap:ler_arquivo", "direction": "forward", "percent": 85,
        "strength": 850, "edge": {"source": "cap:interpretar_documentos", "relation": "depends_on",
                                  "target": "cap:ler_arquivo", "provenance": "fixture"}}]
    d = next(v for v in r["activated"] if v["node_id"] == "domain:arquivos")
    assert [(s["direction"], s["edge"]["relation"]) for s in d["trace"]["steps"]] == [
        ("forward", "depends_on"), ("forward", "belongs_to")]
    low = next(v for v in r["activated"] if v["node_id"] == "cap:listar_pasta")
    assert low["trace"]["steps"][-1]["direction"] == "reverse"          # domínio -> capacidade


def test_c02_declared_and_fixture_provenance_both_participate():
    g = build([("a", "capability"), ("b", "capability")], [("a", "depends_on", "b")])  # declared
    assert strengths(sa.discover(g, "t", ["a"]))["b"] == 850
    g2 = Graph()
    g2.add_node("a", "capability", "a", resource_ref=("capability", "a"))
    g2.add_node("b", "capability", "b", resource_ref=("capability", "b"))
    g2.add_edge("a", "b", "depends_on", "fixture")
    r = sa.discover(g2, "t", ["a"])
    assert strengths(r)["b"] == 850 and r["activated"][1]["trace"]["steps"][0]["edge"]["provenance"] == "fixture"


# --- C03: descoberta multissalto -----------------------------------------------------------------------


def test_c03_multihop_reaches_two_dependencies_in_chain():
    g = build_lab_graph()
    s = strengths(sa.discover(g, "t", ["cap:email_send"]))
    assert s["cap:template_fill"] == 850 and s["cap:invoice_lookup"] == 722   # 850*85//100
    one = strengths(sa.discover(g, "t", ["cap:email_send"], sa.ONE_HOP_CONFIG))
    assert "cap:invoice_lookup" not in one and one["cap:template_fill"] == 850


def test_c03_domains_and_concepts_carry_activation_but_are_not_candidates():
    g = build_lab_graph()
    r = sa.discover(g, "t", ["cap:invoice_create"])
    kinds = {v["node_id"]: v["kind"] for v in r["activated"]}
    assert kinds["domain:billing"] == "domain" and kinds["concept:customer_data"] == "concept"
    assert all(c["node_id"].startswith("cap:") for c in r["candidates"])


def test_c03_same_label_nodes_stay_distinct():
    g = build_lab_graph()
    labels = [n.label for n in g.nodes("capability")]
    assert labels.count("Lookup") == 3
    s = strengths(sa.discover(g, "t", ["cap:invoice_lookup"]))
    assert "cap:supplier_lookup" not in s and "cap:archive_lookup" not in s  # mesmo rótulo != relação


def test_c03_disconnected_component_is_never_reached():
    g = build_lab_graph()
    cfg = sa.Config(max_depth=4, min_strength=1, max_expansions=128, max_edge_evaluations=512)
    s = strengths(sa.discover(g, "t", ["cap:invoice_create", "domain:shared", "cap:report_build"], config=cfg))
    assert not any("archive" in k or k == "concept:retention" for k in s)
    assert {"cap:archive_lookup", "cap:archive_restore"} <= set(strengths(sa.discover(g, "t", ["domain:archive"])))


def test_c03_multiple_seeds_keep_maximum_not_sum():
    g = build_lab_graph()
    s = strengths(sa.discover(g, "t", ["cap:invoice_create", "cap:email_send"]))
    # invoice_lookup: 850 via invoice_create; 722 via template_fill. Máximo, nunca 1572
    assert s["cap:invoice_lookup"] == 850


def test_c03_state_is_depth_aware_weak_shallow_arrival_still_expands():
    g = build([(n, "capability") for n in ("s2", "a", "b", "x", "s1", "y")],
              [("s2", "depends_on", "a"), ("a", "depends_on", "b"), ("b", "depends_on", "x"),
               ("s1", "depends_on", "x"), ("x", "depends_on", "y")])
    r = sa.discover(g, "t", [("s2", 1000), ("s1", 300)])
    s = strengths(r)
    assert s["a"] == 850 and s["b"] == 722 and s["x"] == 613     # melhor chegada a x: profundidade 3
    # x também chega raso (255 a profundidade 1) e ainda tem saltos para y; um rastreio só por nó o perderia
    assert s["y"] == 216
    y = next(v for v in r["activated"] if v["node_id"] == "y")
    assert [st["from"] for st in y["trace"]["steps"]] == ["s1", "x"]


def test_c03_cycles_terminate_within_bounds():
    g = build_lab_graph()
    r = sa.discover(g, "t", ["cap:export_csv"])     # ciclo de 3
    s = strengths(r)
    assert s["cap:export_csv"] == 1000 and s["cap:summary_text"] == 850 and s["cap:chart_render"] == 722
    assert r["termination"] == "exhausted"


# --- C04: determinismo ---------------------------------------------------------------------------------


def test_c04_reversed_insertion_order_gives_identical_results_and_traces():
    nodes = [(n, "capability") for n in ("a", "b", "c", "t", "d")]
    edges = [("a", "depends_on", "b"), ("a", "depends_on", "c"), ("b", "depends_on", "t"),
             ("c", "depends_on", "t"), ("t", "depends_on", "d")]
    r1 = sa.discover(build(nodes, edges), "t", ["a"])
    r2 = sa.discover(build(nodes, edges, reverse=True), "t", ["a"])
    assert as_json(logical(r1)) == as_json(logical(r2))


def test_c04_equal_strength_routes_pick_canonical_route():
    g = build([(n, "capability") for n in ("a", "b", "c", "t")],
              [("a", "depends_on", "b"), ("a", "depends_on", "c"), ("b", "depends_on", "t"), ("c", "depends_on", "t")])
    t = next(v for v in sa.discover(g, "t", ["a"])["activated"] if v["node_id"] == "t")
    assert t["strength"] == 722 and [s["from"] for s in t["trace"]["steps"]] == ["a", "b"]  # via b < via c


@pytest.mark.parametrize("builder, seeds", [(build_catalog_graph, ["cap:interpretar_documentos"]),
                                            (build_lab_graph, ["cap:report_build", "domain:inventory"])])
def test_c04_trace_matches_actual_edges_directions_and_scores(builder, seeds):
    g = builder()
    r = sa.discover(g, "t", seeds)
    seed_strength = {s["node_id"]: s["strength"] for s in r["seeds"]}
    for v in r["activated"]:
        cur = seed_strength[v["trace"]["seed"]]
        at = v["trace"]["seed"]
        for step in v["trace"]["steps"]:
            e = step["edge"]
            real = g.get_edge(e["source"], e["relation"], e["target"])
            assert real.provenance == e["provenance"]
            assert step["from"] == at
            assert (step["direction"] == "forward") == (e["source"] == at)
            at = e["target"] if step["direction"] == "forward" else e["source"]
            assert at == step["to"]
            cur = cur * step["percent"] // 100
            assert cur == step["strength"]
        assert at == v["node_id"] and cur == v["strength"] and len(v["trace"]["steps"]) == v["depth"]


def test_c04_ranking_is_score_then_node_id_and_repeatable():
    g = build_lab_graph()
    runs = [as_json(sa.discover(g, "t", ["domain:billing"])) for _ in range(3)]
    assert len(set(runs)) == 1
    c = cand(sa.discover(g, "t", ["domain:billing"]))
    assert c == sorted(c, key=lambda x: (-x[1], x[0]))


def test_c04_result_has_no_timestamps_or_timings():
    text = json.dumps(sa.discover(build_catalog_graph(), "t", ["domain:arquivos"]))
    for word in ("time", "latency", "ns", "date"):
        assert f'"{word}' not in text
