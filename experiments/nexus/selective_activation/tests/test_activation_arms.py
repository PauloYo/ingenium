"""C08 — braços de comparação com entradas equivalentes; grafo × lista plana idênticos logicamente."""

import json

import pytest

from experiments.nexus.selective_activation import activation as sa
from experiments.nexus.selective_activation.fixtures import GRAPHS
from experiments.nexus.selective_activation.scenarios import DIRECT_CHECKS, SCENARIOS

from sa_helpers import as_json, logical, strengths

IDS = [s["id"] for s in SCENARIOS]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=IDS)
def test_c08_graph_and_flat_multihop_are_logically_identical(scenario):
    g = GRAPHS[scenario["graph"]]()
    a = sa.discover(g, "t", scenario["seeds"])
    b = sa.discover(g, "t", scenario["seeds"], adjacency=sa.FlatAdjacency(g))
    assert as_json(logical(a)) == as_json(logical(b))          # ranking, traços, contagens lógicas, decisões
    assert a["physical"]["adjacency"] == "graph" and b["physical"]["adjacency"] == "flat"


@pytest.mark.parametrize("scenario", SCENARIOS, ids=IDS)
def test_c08_flat_order_of_edge_list_does_not_matter(scenario):
    g = GRAPHS[scenario["graph"]]()
    shuffled = sa.FlatAdjacency(g, list(reversed(g.edges())))
    assert as_json(logical(sa.discover(g, "t", scenario["seeds"], adjacency=shuffled))) == as_json(
        logical(sa.discover(g, "t", scenario["seeds"])))


@pytest.mark.parametrize("scenario", SCENARIOS, ids=IDS)
def test_c08_physical_work_is_counted_separately_from_logical_budget(scenario):
    g = GRAPHS[scenario["graph"]]()
    flat = sa.FlatAdjacency(g)
    a = sa.discover(g, "t", scenario["seeds"])
    b = sa.discover(g, "t", scenario["seeds"], adjacency=flat)
    assert a["physical"]["scanned_edges"] == 0
    assert b["physical"]["scanned_edges"] == flat.edge_count * b["counts"]["expanded_states"]
    assert a["counts"]["evaluated_edges"] == b["counts"]["evaluated_edges"]


def test_c08_budget_cut_is_identical_in_both_representations():
    g = GRAPHS["LAB"]()
    for cfg in (sa.Config(max_edge_evaluations=10), sa.Config(max_expansions=3)):
        a = sa.discover(g, "t", ["domain:shared", "domain:billing"], cfg)
        b = sa.discover(g, "t", ["domain:shared", "domain:billing"], cfg, adjacency=sa.FlatAdjacency(g))
        assert a["partial"] is True and as_json(logical(a)) == as_json(logical(b))


@pytest.mark.parametrize("scenario", SCENARIOS, ids=IDS)
def test_c08_one_hop_arm_uses_same_inputs_policy_and_cap(scenario):
    g = GRAPHS[scenario["graph"]]()
    multi = sa.discover(g, "t", scenario["seeds"])
    one = sa.discover(g, "t", scenario["seeds"], sa.ONE_HOP_CONFIG)
    assert one["config"] == {**multi["config"], "max_depth": 1}
    assert len(one["candidates"]) <= one["config"]["top_k"]
    assert all(v["depth"] <= 1 for v in one["activated"])
    ms = strengths(multi)
    for node_id, s in strengths(one).items():                 # mesma política: nunca mais forte que o multissalto
        assert s <= ms[node_id]


@pytest.mark.parametrize("check", DIRECT_CHECKS, ids=[c["id"] for c in DIRECT_CHECKS])
def test_c08_direct_arm_is_separate_and_exact(check):
    g = GRAPHS[check["graph"]]()
    r = sa.select_known(g, "t", check["known"])
    assert sorted(c["node_id"] for c in r["candidates"]) == sorted(check["expected"])
    assert r["counts"]["evaluated_edges"] == 0


def test_c08_full_catalogue_reference_is_the_set_of_eligible_nodes():
    from experiments.nexus.selective_activation.evaluate import full_catalogue
    g = GRAPHS["LAB"]()
    ids = full_catalogue(g)
    assert ids == sorted(n.node_id for n in g.nodes("capability") if n.resource_ref is not None)
    assert len(ids) == 17 + 40
    assert json.dumps(ids)
