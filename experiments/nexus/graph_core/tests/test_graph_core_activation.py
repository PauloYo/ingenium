"""A09–A11: ativação por atividade e falhas honestas."""

import math
from decimal import Decimal
from fractions import Fraction

import pytest

from graph_core import Graph, InvalidInputError, NotFoundError
from graph_core.fixture import build_catalog_graph
from graph_core_helpers import snapshot

NODE = "cap:ler_arquivo"
OTHER = "cap:consultar_git"


def test_a09_default_inactive_and_valid_values():
    g = build_catalog_graph()
    assert g.get_activation("act", NODE) == 0.0 and not g.is_active("act", NODE)
    assert g.activities() == ()  # consultar não cria registro
    for value, active in [(0, False), (0.0, False), (0.25, True), (1, True), (1.0, True), (0, False)]:
        g.set_activation("act", NODE, value)
        assert g.get_activation("act", NODE) == float(value)
        assert g.is_active("act", NODE) is active
    assert g.activations("act") == () and g.activities() == ()  # zero = sem registro


def test_a09_invalid_values_rejected_without_change():
    g = build_catalog_graph()
    g.set_activation("act", NODE, 0.5)
    before = snapshot(g)
    invalid = [-0.0001, -1, 1.0000001, 2, 1e308, math.nan, math.inf, -math.inf, True, False,
               "0.5", None, [0.5], Decimal("0.5"), Fraction(1, 2), 1 + 0j, b"1"]
    for bad in invalid:
        with pytest.raises(InvalidInputError):
            g.set_activation("act", NODE, bad)  # type: ignore[arg-type]
    assert snapshot(g) == before and g.get_activation("act", NODE) == 0.5


def test_a09_huge_integers_rejected_as_invalid_input():
    # Antes da correção REV-A02 estes levantavam OverflowError (int não cabe em float).
    g = build_catalog_graph()
    g.set_activation("act", NODE, 0.5)
    before = snapshot(g)
    for bad in [10**400, -(10**400), 2**1024, -(2**1024), 10**10000, 2**63, -(2**63), 2, -1]:
        with pytest.raises(InvalidInputError):
            g.set_activation("act", NODE, bad)
    assert snapshot(g) == before
    for ok in (0, 1):  # limites inteiros continuam válidos
        g.set_activation("act", NODE, ok)


def test_a09_invalid_activity_id_rejected():
    g = build_catalog_graph()
    for bad in ["", "a b", None, 3, "x" * 65]:
        with pytest.raises(InvalidInputError):
            g.set_activation(bad, NODE, 0.5)  # type: ignore[arg-type]
    assert g.activities() == ()


def test_a10_activities_are_independent_and_structure_is_untouched():
    g = build_catalog_graph()
    structure = (g.nodes(), g.edges())
    g.set_activation("one", NODE, 0.3)
    g.set_activation("two", NODE, 0.9)
    g.set_activation("two", OTHER, 1)
    assert (g.get_activation("one", NODE), g.get_activation("two", NODE)) == (0.3, 0.9)
    g.set_activation("one", NODE, 0.6)  # alterar uma não altera a outra
    assert g.get_activation("two", NODE) == 0.9
    g.clear_activation("one", NODE)
    assert g.get_activation("one", NODE) == 0.0 and g.get_activation("two", NODE) == 0.9
    assert g.activities() == ("two",)
    assert g.clear_activity("two") == 2
    assert g.activities() == () and g.get_activation("two", OTHER) == 0.0
    assert g.clear_activity("two") == 0  # idempotente
    assert (g.nodes(), g.edges()) == structure  # grafo estrutural idêntico


def test_a10_clear_activity_cleans_all_records_and_unblocks_removal():
    g = Graph()
    for i in "ab":
        g.add_node(i, "concept", i)
    g.set_activation("x", "a", 0.1)
    g.set_activation("y", "a", 0.2)
    g.set_activation("x", "b", 0.3)
    g.clear_activity("x")
    assert g.activations("x") == () and g.activations("y") == (("a", 0.2),)
    g.remove_node("b")  # b só tinha registro em x
    g.clear_activation("y", "a")
    g.remove_node("a")
    assert len(g) == 0 and g.activities() == ()


def test_a11_unknown_and_malformed_operations_fail_honestly_and_atomically():
    g = build_catalog_graph()
    g.set_activation("act", NODE, 0.5)
    before = snapshot(g)
    cases = [
        (g.set_activation, ("act", "inexistente", 0.5), NotFoundError),
        (g.get_activation, ("act", "inexistente"), NotFoundError),
        (g.is_active, ("act", "inexistente"), NotFoundError),
        (g.clear_activation, ("act", "inexistente"), NotFoundError),
        (g.outgoing, ("inexistente",), NotFoundError),
        (g.incoming, ("inexistente",), NotFoundError),
        (g.remove_node, ("inexistente",), NotFoundError),
        (g.remove_edge, (NODE, "depends_on", "inexistente"), NotFoundError),
        (g.get_edge, (NODE, "depends_on", "inexistente"), NotFoundError),
        (g.get_edge, (None, None, None), NotFoundError),
        (g.nodes, ("inventado",), InvalidInputError),
        (g.activations, (5,), InvalidInputError),
        (g.clear_activity, (None,), InvalidInputError),
        (g.set_activation, ("act", NODE), TypeError),  # argumento faltando
        (g.add_node, ("novo",), TypeError),
    ]
    for fn, args, exc in cases:
        with pytest.raises(exc):
            fn(*args)  # type: ignore[arg-type]
    assert snapshot(g) == before
    assert not g.has_node("inexistente") and not g.has_node("novo")
