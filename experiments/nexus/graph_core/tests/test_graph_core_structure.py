"""A01–A04: nós, identidade, metadata e referências inertes."""

import copy

import pytest

from graph_core import (
    DuplicateError, Graph, InvalidInputError, LIMITS, NotFoundError, ResourceRef,
)
from graph_core.fixture import CAPABILITIES, DOMAINS, build_catalog_graph
from graph_core_helpers import snapshot


def test_a01_empty_graph_and_add_list_get_nodes():
    g = Graph()
    assert len(g) == 0 and g.nodes() == () and g.edges() == () and g.activities() == ()
    d = g.add_node("d1", "domain", "Domínio")
    c = g.add_node("c1", "capability", "Cap", "descrição", {"k": "v"}, ("capability", "consultar_disco"))
    k = g.add_node("k1", "concept", "Conceito")
    assert g.get_node("d1") is d and g.get_node("c1") == c
    assert c.resource_ref == ResourceRef("capability", "consultar_disco")
    assert d.resource_ref is None and k.resource_ref is None  # nó conceitual sem recurso
    assert [n.node_id for n in g.nodes()] == ["c1", "d1", "k1"]  # ordem determinista por id
    assert [n.node_id for n in g.nodes("capability")] == ["c1"]
    assert g.has_node("d1") and not g.has_node("zzz")
    # identidade estável após qualquer outra operação
    g.add_node("a0", "domain", "Outro")
    assert g.get_node("c1") is c


def test_a01_fixture_four_domains_eleven_capabilities():
    g = build_catalog_graph()
    assert len(g.nodes("domain")) == len(DOMAINS) == 4
    assert len(g.nodes("capability")) == len(CAPABILITIES) == 11
    assert all(n.resource_ref and n.resource_ref.namespace == "capability" for n in g.nodes("capability"))
    assert build_catalog_graph().edges() == g.edges()  # reprodutível


def test_a02_same_label_distinct_ids_coexist():
    g = Graph()
    g.add_node("x1", "concept", "Igual")
    g.add_node("x2", "concept", "Igual")
    g.add_node("X1", "concept", "Igual")  # sensível a maiúsculas
    assert [n.node_id for n in g.nodes()] == ["X1", "x1", "x2"]


def test_a02_duplicate_and_invalid_ids_rejected_without_change():
    g = build_catalog_graph()
    before = snapshot(g)
    with pytest.raises(DuplicateError):
        g.add_node("cap:ler_arquivo", "capability", "Outra")
    bad_ids = ["", " ", "a b", "-a", ".a", "a/b", "a\n", "é", "x" * (LIMITS["id_max_len"] + 1), None, 5, b"a", ["a"]]
    for bad in bad_ids:
        with pytest.raises(InvalidInputError):
            g.add_node(bad, "domain", "L")
    with pytest.raises(InvalidInputError):
        g.add_node("ok", "kind-inexistente", "L")
    with pytest.raises(InvalidInputError):
        g.add_node("ok", "domain", "")  # label vazio
    with pytest.raises(InvalidInputError):
        g.add_node("ok", "domain", "x" * (LIMITS["label_max_len"] + 1))
    with pytest.raises(InvalidInputError):
        g.add_node("ok", "domain", "L", "d" * (LIMITS["description_max_len"] + 1))
    assert snapshot(g) == before and not g.has_node("ok")
    g.add_node("x" * LIMITS["id_max_len"], "domain", "limite exato")  # limite aceito


def test_a02_str_subclass_ids_rejected():
    class Sneaky(str):
        def __eq__(self, other):
            return True

        __hash__ = str.__hash__

    with pytest.raises(InvalidInputError):
        Graph().add_node(Sneaky("a"), "domain", "L")


def test_a02_id_is_not_derived_from_label_and_stable_across_use():
    g = Graph()
    n = g.add_node("n1", "concept", "Rótulo")
    g.set_activation("act", "n1", 0.5)
    assert g.get_node("n1").node_id == n.node_id == "n1"


def test_a03_metadata_aliasing_cannot_mutate_stored_state():
    g = Graph()
    meta = {"a": "1"}
    g.add_node("n", "concept", "L", metadata=meta)
    meta["a"] = "mudou"
    meta["b"] = "novo"
    assert dict(g.get_node("n").metadata) == {"a": "1"}
    returned = g.get_node("n").metadata
    with pytest.raises(TypeError):
        returned["a"] = "x"  # type: ignore[index]
    with pytest.raises(TypeError):
        del returned["a"]  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        returned.update({"z": "1"})  # type: ignore[attr-defined]
    assert dict(returned.copy()) == {"a": "1"}
    returned.copy()["a"] = "x"  # cópia independente
    assert dict(g.get_node("n").metadata) == {"a": "1"}
    nodes = list(g.nodes())
    nodes.clear()
    assert len(g.nodes()) == 1
    with pytest.raises(Exception):
        g.get_node("n").label = "x"  # type: ignore[misc]  # dataclass congelada


def test_a03_returned_edge_and_activation_collections_are_copies():
    g = build_catalog_graph()
    g.set_activation("a1", "cap:ler_arquivo", 0.4)
    acts = list(g.activations("a1"))
    acts.append(("x", 1.0))
    outs = list(g.outgoing("cap:ler_arquivo"))
    outs.clear()
    assert g.activations("a1") == (("cap:ler_arquivo", 0.4),)
    assert len(g.outgoing("cap:ler_arquivo")) == 1
    assert isinstance(g.nodes(), tuple) and isinstance(g.edges(), tuple)


def test_a03_invalid_metadata_rejected_atomically():
    g = Graph()
    cases = [
        [("a", "b")],
        {1: "x"}, {"a": 1}, {"a": None}, {"": "x"},
        {"k" * (LIMITS["metadata_key_max_len"] + 1): "x"},
        {"a": "v" * (LIMITS["metadata_value_max_len"] + 1)},
        {f"k{i}": "v" for i in range(LIMITS["metadata_max_entries"] + 1)},
        {"a": "linha\nquebrada"},
        "texto",
    ]
    for bad in cases:
        with pytest.raises(InvalidInputError):
            g.add_node("n", "concept", "L", metadata=bad)  # type: ignore[arg-type]
    assert len(g) == 0
    g.add_node("n", "concept", "L", metadata={f"k{i}": "v" for i in range(LIMITS["metadata_max_entries"])})


def test_a03_metadata_deepcopy_and_equality_are_safe():
    g = Graph()
    n = g.add_node("n", "concept", "L", metadata={"a": "1"})
    assert copy.copy(dict(n.metadata)) == {"a": "1"}
    assert n.metadata == {"a": "1"}


def test_a04_reference_is_inert_data():
    g = Graph()
    cases = [
        ("capability", "consultar_disco"),
        ("file", "/etc/passwd"),
        ("exec", "__import__('os').system('echo pwned')"),
        ("url", "https://example.invalid/x"),
        ("shell", "rm -rf /"),
    ]
    for i, (ns, key) in enumerate(cases):
        n = g.add_node(f"r{i}", "capability", "L", resource_ref=(ns, key))
        assert n.resource_ref == ResourceRef(ns, key)
        assert not callable(n.resource_ref)
        assert str(n.resource_ref) == f"{ns}:{key}"


def test_a04_invalid_references_rejected():
    g = Graph()
    for bad in [("", "k"), ("Cap", "k"), ("1x", "k"), ("a b", "k"), ("ns", ""), ("ns", "k" * 129),
                ("ns", 5), (5, "k"), ("ns", "a\x00b"), "capability:x", ("a", "b", "c"), len, object()]:
        with pytest.raises(InvalidInputError):
            g.add_node("n", "capability", "L", resource_ref=bad)  # type: ignore[arg-type]
    assert len(g) == 0


def test_a04_unknown_node_lookup_does_not_invent():
    g = Graph()
    for bad in ["nope", "", None, 3, ["x"]]:
        with pytest.raises(NotFoundError):
            g.get_node(bad)  # type: ignore[arg-type]
    assert len(g) == 0
