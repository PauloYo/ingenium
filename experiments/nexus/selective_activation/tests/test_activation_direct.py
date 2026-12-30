"""C01 — caminho direto por IDs conhecidos; entrada vazia; sem modelo nem semente inferida."""

import pytest

from experiments.nexus.graph_core import Graph, InvalidInputError, NotFoundError
from experiments.nexus.graph_core.fixture import build_catalog_graph
from experiments.nexus.selective_activation import activation as sa

from sa_helpers import as_json, build, cand, snapshot


def test_c01_known_ids_return_directly_without_traversal():
    g = build_catalog_graph()
    before = snapshot(g)
    r = sa.select(g, "t", known=["cap:ler_arquivo", "cap:listar_pasta"])
    assert r["mode"] == "direct" and r["termination"] == "direct_lookup"
    assert cand(r) == [("cap:ler_arquivo", 1000), ("cap:listar_pasta", 1000)]  # força 1000, ordem por ID
    assert r["counts"] == {"visited_states": 0, "expanded_states": 0, "evaluated_edges": 0, "materialized_edges": 0}
    assert [v["node_id"] for v in r["activated"]] == ["cap:ler_arquivo", "cap:listar_pasta"]  # sem vizinhos
    assert r["partial"] is False and r["unresolved"] is False and r["physical"]["scanned_edges"] == 0
    assert snapshot(g) == before


def test_c01_direct_never_expands_neighbours_even_when_dependencies_exist():
    g = build_catalog_graph()  # interpretar_documentos depends_on ler_arquivo
    r = sa.select_known(g, "t", ["cap:interpretar_documentos"])
    assert [c["node_id"] for c in r["candidates"]] == ["cap:interpretar_documentos"]


@pytest.mark.parametrize("known, exc", [
    (["cap:nao_existe"], NotFoundError),
    (["domain:arquivos"], InvalidInputError),                       # existe, mas não é capacidade
    (["concept:somente_leitura"], InvalidInputError),
    (["cap:ler_arquivo", "cap:ler_arquivo"], InvalidInputError),    # duplicado
    ([f"cap:x{i}" for i in range(6)], InvalidInputError),           # excesso: nada é descartado em silêncio
    ("cap:ler_arquivo", InvalidInputError),                          # texto, não lista
    ([3], InvalidInputError),
    ([None], InvalidInputError),
])
def test_c01_invalid_known_rejected_without_fallback(known, exc):
    g = build_catalog_graph()
    before = snapshot(g)
    with pytest.raises(exc):
        sa.select(g, "t", known=known)
    assert snapshot(g) == before


def test_c01_one_invalid_target_rejects_whole_request_no_partial_result():
    g = build_catalog_graph()
    with pytest.raises(NotFoundError):
        sa.select(g, "t", known=["cap:ler_arquivo", "cap:inexistente"])


def test_c01_capability_without_resource_ref_is_not_eligible():
    g = Graph()
    g.add_node("cap:x", "capability", "X")  # sem resource_ref
    with pytest.raises(InvalidInputError):
        sa.select_known(g, "t", ["cap:x"])


def test_c01_empty_inputs_are_unresolved_with_no_default_invented():
    g = build_catalog_graph()
    for kwargs in ({"known": []}, {"seeds": []}):
        r = sa.select(g, "t", **kwargs)
        assert r["unresolved"] is True and r["termination"] == "empty_input"
        assert r["candidates"] == [] and r["activated"] == [] and r["partial"] is False
        assert r["counts"]["visited_states"] == 0 and r["counts"]["evaluated_edges"] == 0


def test_c01_exactly_one_input_kind_is_required():
    g = build_catalog_graph()
    with pytest.raises(InvalidInputError):
        sa.select(g, "t")
    with pytest.raises(InvalidInputError):
        sa.select(g, "t", known=["cap:ler_arquivo"], seeds=["domain:arquivos"])


def test_c01_no_inference_unknown_label_text_is_not_resolved_to_a_node():
    g = build_catalog_graph()  # o rótulo "ler arquivo" existe como texto, mas só IDs são aceitos
    with pytest.raises(NotFoundError):
        sa.select(g, "t", seeds=["ler arquivo"])
    with pytest.raises(NotFoundError):
        sa.select(g, "t", known=["ler_arquivo"])


def test_c01_result_is_json_compatible_and_deterministic():
    g = build_catalog_graph()
    a = sa.select(g, "t", known=["cap:ler_arquivo"])
    b = sa.select(g, "t", known=["cap:ler_arquivo"])
    assert as_json(a) == as_json(b)


def test_c01_direct_k_never_truncates_known_requirements():
    g = build_catalog_graph()
    ids = ["cap:ler_arquivo", "cap:listar_pasta", "cap:buscar_arquivos", "cap:info_arquivo", "cap:maiores_arquivos"]
    for k in (1, 2, 5):
        r = sa.select_known(g, "t", ids[:2], sa.Config(top_k=k))
        assert [c["node_id"] for c in r["candidates"]] == ["cap:ler_arquivo", "cap:listar_pasta"]
        assert r["eligible_reached"] == 2 and r["counts"]["evaluated_edges"] == 0 and r["partial"] is False
    r = sa.select(g, "t", known=ids, config=sa.Config(top_k=1))
    assert len(r["candidates"]) == 5 and r["eligible_reached"] == 5
    # a descoberta continua limitada por K
    assert len(sa.discover(g, "t", ["domain:arquivos"], sa.Config(top_k=1))["candidates"]) == 1
