"""C05 e C06 — limites nas fronteiras, hubs, parcialidade e validação sem mutação."""

import pytest

from experiments.nexus.graph_core import Graph, InvalidInputError, NotFoundError
from experiments.nexus.graph_core.fixture import build_catalog_graph
from experiments.nexus.selective_activation import activation as sa

from sa_helpers import build, cand, snapshot, strengths


def chain(n: int) -> Graph:
    """c0 -depends_on-> c1 -> ... -> c{n-1}: força 1000, 850, 722, 613, 521, 442, ..."""
    return build([(f"c{i}", "capability") for i in range(n)],
                 [(f"c{i}", "depends_on", f"c{i+1}") for i in range(n - 1)])


def star(leaves: int) -> Graph:
    g = Graph()
    g.add_node("hub", "domain", "Hub")
    for i in range(leaves):
        g.add_node(f"l{i:03d}", "capability", f"l{i}", resource_ref=("capability", f"l{i}"))
        g.add_edge(f"l{i:03d}", "hub", "belongs_to", "fixture")
    return g


# --- C05 ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("depth, expected", [(0, {"c0": 1000}), (1, {"c0": 1000, "c1": 850}),
                                            (2, {"c0": 1000, "c1": 850, "c2": 722}),
                                            (3, {"c0": 1000, "c1": 850, "c2": 722, "c3": 613})])
def test_c05_hop_limit_boundaries_and_pruning_count(depth, expected):
    r = sa.discover(chain(8), "t", ["c0"], sa.Config(max_depth=depth, min_strength=1))
    assert strengths(r) == expected
    assert r["pruning"]["hop_limit"] == 1 and r["partial"] is False  # limite de saltos não é falha nem parcial


def test_c05_threshold_boundary_on_chain():
    g = chain(8)  # 1000, 850, 722, 613, 521, 442, 375, 318, ...
    r = sa.discover(g, "t", ["c0"], sa.Config(max_depth=4, min_strength=521))
    assert strengths(r)["c4"] == 521 and r["pruning"]["threshold"] == 0  # c5=442 só seria gerado a profundidade 5
    r = sa.discover(g, "t", ["c0"], sa.Config(max_depth=4, min_strength=522))
    assert "c4" not in strengths(r) and r["pruning"]["threshold"] == 1


def test_c05_top_k_limits_candidates_not_traversal():
    g = build_catalog_graph()
    full = sa.discover(g, "t", ["domain:arquivos"], sa.Config(top_k=5))
    one = sa.discover(g, "t", ["domain:arquivos"], sa.Config(top_k=1))
    assert len(full["candidates"]) == 5 and len(one["candidates"]) == 1
    assert one["counts"] == full["counts"] and one["eligible_reached"] == 5
    assert cand(one) == cand(full)[:1]


@pytest.mark.parametrize("budget, partial", [(2, True), (3, False)])
def test_c05_expansion_budget_boundary(budget, partial):
    # c0 -> c1 -> c2 (c2 sem saída): 3 expansões completam; 2 deixam trabalho pendente
    r = sa.discover(chain(3), "t", ["c0"], sa.Config(max_expansions=budget))
    assert r["partial"] is partial
    assert r["termination"] == ("expansion_budget" if partial else "exhausted")
    assert r["counts"]["expanded_states"] == budget


@pytest.mark.parametrize("budget", [1, 2])
def test_c05_edge_budget_exact_fit_with_depth_one_is_complete(budget):
    # depth=1: só c0 é expandido e tem 1 aresta incidente; os orçamentos 1 e 2 bastam, ambos completos
    r = sa.discover(chain(3), "t", ["c0"], sa.Config(max_edge_evaluations=budget, max_depth=1))
    assert r["partial"] is False and r["termination"] == "exhausted" and r["counts"]["evaluated_edges"] == 1


@pytest.mark.parametrize("budget, partial", [(1, True), (2, True), (3, True), (4, False), (5, False)])
def test_c05_edge_budget_boundary_exact_with_full_depth(budget, partial):
    # c0 (1 aresta), c1 (2: entrada reversa rejeitada + saída), c2 (1): 4 avaliações no total
    r = sa.discover(chain(3), "t", ["c0"], sa.Config(max_edge_evaluations=budget))
    assert r["partial"] is partial
    assert r["termination"] == ("edge_budget" if partial else "exhausted")
    assert r["counts"]["evaluated_edges"] == min(budget, 4)
    if not partial:
        assert r["counts"]["materialized_edges"] == 4


def test_c05_partial_result_is_labelled_and_keeps_scored_states():
    r = sa.discover(chain(6), "t", ["c0"], sa.Config(max_expansions=2))
    assert r["partial"] is True and r["termination"] == "expansion_budget"
    s = strengths(r)
    assert s["c0"] == 1000 and s["c1"] == 850 and s["c2"] == 722   # c2 pontuado, não expandido
    assert "c3" not in s


def test_c05_hub_reports_materialization_and_cuts_off_honestly():
    g = star(60)
    r = sa.discover(g, "t", ["hub"], sa.Config(max_expansions=10, max_edge_evaluations=128))
    assert r["counts"]["materialized_edges"] >= 60                   # o hub materializa todas as suas arestas
    assert r["counts"]["evaluated_edges"] >= 60
    assert r["partial"] is True and r["termination"] == "expansion_budget"
    assert r["eligible_reached"] == 60                                # os 60 foram pontuados, só 9 expandidos
    edge_cut = sa.discover(g, "t", ["hub"], sa.Config(max_edge_evaluations=40))
    assert edge_cut["partial"] is True and edge_cut["termination"] == "edge_budget"
    assert edge_cut["counts"]["evaluated_edges"] == 40 and edge_cut["counts"]["materialized_edges"] == 60
    assert edge_cut["eligible_reached"] == 40                         # avaliado ≠ materializado


def test_c05_no_silent_fallback_after_budget_cut():
    r = sa.discover(star(60), "t", ["hub"], sa.Config(max_edge_evaluations=5))
    assert r["partial"] is True and r["config"]["max_edge_evaluations"] == 5  # sem escalar o orçamento nem repetir


@pytest.mark.parametrize("field, value", [("max_depth", -1), ("max_depth", 5), ("min_strength", 0),
                                          ("min_strength", 1001), ("max_expansions", 0), ("max_expansions", 129),
                                          ("max_edge_evaluations", 0), ("max_edge_evaluations", 513),
                                          ("top_k", 0), ("top_k", 6)])
def test_c05_config_bounds_enforced_at_both_edges(field, value):
    with pytest.raises(InvalidInputError):
        sa.Config(**{field: value})


def test_c05_config_boundary_values_accepted():
    sa.Config(max_depth=0, min_strength=1, max_expansions=1, max_edge_evaluations=1, top_k=1)
    sa.Config(max_depth=4, min_strength=1000, max_expansions=128, max_edge_evaluations=512, top_k=5)


# --- C06 ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("seeds, exc", [
    (["nao_existe"], NotFoundError),
    ([("domain:arquivos", 0)], InvalidInputError),
    ([("domain:arquivos", 1001)], InvalidInputError),
    ([("domain:arquivos", True)], InvalidInputError),
    ([("domain:arquivos", 500.0)], InvalidInputError),
    ([("domain:arquivos", "500")], InvalidInputError),
    (["domain:arquivos", "domain:arquivos"], InvalidInputError),
    ([f"cap:{i}" for i in range(6)], InvalidInputError),
    ([42], InvalidInputError),
    ([None], InvalidInputError),
    ([("domain:arquivos",)], InvalidInputError),
    ([{"node_id": "domain:arquivos", "extra": 1}], InvalidInputError),
    ("domain:arquivos", InvalidInputError),
    ({"domain:arquivos": 1000}, InvalidInputError),
])
def test_c06_invalid_seeds_fail_explicitly_without_mutation(seeds, exc):
    g = build_catalog_graph()
    g.set_activation("outra", "cap:ler_arquivo", 0.5)
    before = snapshot(g)
    with pytest.raises(exc):
        sa.discover(g, "t", seeds)
    assert snapshot(g) == before


def test_c06_seed_forms_accepted():
    g = build_catalog_graph()
    a = sa.discover(g, "t", ["domain:arquivos"])
    b = sa.discover(g, "t", [("domain:arquivos", 1000)])
    c = sa.discover(g, "t", [{"node_id": "domain:arquivos"}])
    d = sa.discover(g, "t", [["domain:arquivos", 1000]])
    assert a == b == c == d


@pytest.mark.parametrize("activity", ["", " ", "a b", "-x", 3, None, "x" * 65])
def test_c06_invalid_activity_id(activity):
    with pytest.raises(InvalidInputError):
        sa.discover(build_catalog_graph(), activity, ["domain:arquivos"])
    with pytest.raises(InvalidInputError):
        sa.select_known(build_catalog_graph(), activity, ["cap:ler_arquivo"])


def test_c06_config_must_be_a_config():
    g = build_catalog_graph()
    for bad in ({"top_k": 1}, 5, "default"):
        with pytest.raises(InvalidInputError):
            sa.discover(g, "t", ["domain:arquivos"], bad)  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [True, 3.0, "3", None])
def test_c06_config_types_are_strict(value):
    with pytest.raises(InvalidInputError):
        sa.Config(max_depth=value)  # type: ignore[arg-type]


def test_c06_unavailable_relevant_resource_is_not_invented():
    g = build_catalog_graph()
    r = sa.discover(g, "t", ["domain:conhecimento", "concept:somente_leitura"], sa.Config(top_k=1))
    ids = {c["node_id"] for c in r["candidates"]}
    assert ids <= {"cap:interpretar_documentos"}                  # só o que o grafo realmente tem
    empty = sa.discover(g, "t", ["concept:pasta_autorizada"])
    assert empty["unresolved"] is True and empty["candidates"] == []
