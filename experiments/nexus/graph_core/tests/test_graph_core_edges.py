"""A05–A08: arestas, ciclos, remoção e erros sem efeito colateral."""

import pytest

from graph_core import (
    ConflictError, DuplicateError, Graph, InvalidInputError, NotFoundError, RELATION_TYPES,
)
from graph_core.fixture import build_catalog_graph
from graph_core_helpers import snapshot


def trio():
    g = Graph()
    for i in "abc":
        g.add_node(i, "concept", i.upper())
    return g


def test_a05_typed_directed_edges_and_neighborhood():
    g = trio()
    e = g.add_edge("a", "b", "depends_on")
    assert (e.source_id, e.target_id, e.relation_type, e.provenance) == ("a", "b", "depends_on", "declared")
    g.add_edge("a", "b", "belongs_to")  # outro tipo, mesmo par
    g.add_edge("a", "c", "provides_context_to", "fixture")
    g.add_edge("c", "b", "depends_on")
    assert [(x.relation_type, x.target_id) for x in g.outgoing("a")] == [
        ("belongs_to", "b"), ("depends_on", "b"), ("provides_context_to", "c")]
    assert [x.target_id for x in g.outgoing("a", "depends_on")] == ["b"]
    assert [(x.source_id, x.relation_type) for x in g.incoming("b")] == [
        ("a", "belongs_to"), ("a", "depends_on"), ("c", "depends_on")]
    assert [x.source_id for x in g.incoming("b", "depends_on")] == ["a", "c"]
    assert g.incoming("a") == () and g.outgoing("b") == ()
    assert g.get_edge("a", "depends_on", "b") == e
    assert g.edge_count == 4 and len(g.edges()) == 4
    assert g.edges() == tuple(sorted(g.edges(), key=lambda x: x.key))  # ordem determinista
    with pytest.raises(NotFoundError):
        g.get_edge("b", "depends_on", "a")  # direcionada


def test_a05_fixture_neighborhood():
    g = build_catalog_graph()
    members = [e.source_id for e in g.incoming("domain:arquivos", "belongs_to")]
    assert len(members) == 5 and members == sorted(members)
    assert [e.target_id for e in g.outgoing("cap:ler_arquivo", "belongs_to")] == ["domain:arquivos"]
    assert all(set(e.relation_type for e in g.outgoing(n.node_id)) <= RELATION_TYPES for n in g.nodes())


def test_a06_invalid_edges_rejected_without_side_effects():
    g = trio()
    g.add_edge("a", "b", "depends_on")
    before = snapshot(g)
    for args, exc in [
        (("a", "zzz", "depends_on"), NotFoundError),
        (("zzz", "a", "depends_on"), NotFoundError),
        (("a", "b", "depends_on"), DuplicateError),
        (("a", "a", "depends_on"), InvalidInputError),
        (("a", "b", "inventado"), InvalidInputError),
        (("a", "b", None), InvalidInputError),
        (("a", "b", ["depends_on"]), InvalidInputError),
        (("a", "c", "depends_on", "inferred"), InvalidInputError),
        ((None, "b", "depends_on"), NotFoundError),
    ]:
        with pytest.raises(exc):
            g.add_edge(*args)  # type: ignore[arg-type]
    assert snapshot(g) == before and g.edge_count == 1
    assert g.incoming("b")[0].source_id == "a" and g.incoming("c") == ()  # índice reverso intacto
    with pytest.raises(InvalidInputError):
        g.outgoing("a", "inventado")


def test_a07_cycle_is_representable_and_one_hop_terminates():
    g = trio()
    g.add_edge("a", "b", "depends_on")
    g.add_edge("b", "c", "depends_on")
    g.add_edge("c", "a", "depends_on")  # ciclo de 3
    g.add_edge("b", "a", "provides_context_to")  # ciclo de 2 (tipos distintos)
    g.add_edge("a", "b", "provides_context_to")
    assert [e.target_id for e in g.outgoing("a", "depends_on")] == ["b"]
    assert [e.source_id for e in g.incoming("a", "depends_on")] == ["c"]
    # nenhuma aresta transitiva ou hierarquia é inferida
    assert g.edge_count == 5
    with pytest.raises(NotFoundError):
        g.get_edge("a", "depends_on", "c")
    assert g.outgoing("a", "belongs_to") == ()
    # ativar um nó não propaga a vizinhos
    g.set_activation("act", "a", 1)
    assert g.activations("act") == (("a", 1.0),)


def test_a08_remove_edge_and_guarded_node_removal():
    g = trio()
    g.add_edge("a", "b", "depends_on")
    g.add_edge("a", "b", "belongs_to")
    g.remove_edge("a", "depends_on", "b")
    assert [e.relation_type for e in g.outgoing("a")] == ["belongs_to"]
    assert g.incoming("b")[0].relation_type == "belongs_to"
    with pytest.raises(NotFoundError):
        g.remove_edge("a", "depends_on", "b")
    before = snapshot(g)
    for n in "ab":  # origem e destino de aresta existente
        with pytest.raises(ConflictError):
            g.remove_node(n)
    assert snapshot(g) == before
    g.remove_edge("a", "belongs_to", "b")
    g.set_activation("act", "a", 0.2)
    with pytest.raises(ConflictError):
        g.remove_node("a")  # ativação registrada
    g.remove_node("b")
    g.clear_activation("act", "a")
    g.remove_node("a")
    assert [n.node_id for n in g.nodes()] == ["c"]
    with pytest.raises(NotFoundError):
        g.remove_node("a")
    g.add_node("a", "concept", "recriado")  # id liberado após remoção explícita
    assert g.activations("act") == ()


def test_a08_removal_never_cascades_to_other_nodes_or_state():
    g = build_catalog_graph()
    g.set_activation("t", "cap:ler_arquivo", 0.9)
    n_before = len(g)
    for e in g.incoming("cap:ler_arquivo") + g.outgoing("cap:ler_arquivo"):
        g.remove_edge(e.source_id, e.relation_type, e.target_id)
    g.clear_activity("t")
    g.remove_node("cap:ler_arquivo")
    assert len(g) == n_before - 1
    assert g.has_node("domain:arquivos") and g.has_node("cap:interpretar_documentos")
