"""C07 — cálculo somente leitura; publicação explícita em atividade nova; limpeza só da atividade."""

import copy

import pytest

from experiments.nexus.graph_core import ConflictError, InvalidInputError, NotFoundError
from experiments.nexus.graph_core.fixture import build_catalog_graph
from experiments.nexus.graph_management.management import Management
from experiments.nexus.selective_activation import activation as sa

from sa_helpers import snapshot


def graph_with_other_activity():
    g = build_catalog_graph()
    g.set_activation("outra", "cap:listar_pasta", 0.4)
    g.set_activation("outra", "domain:arquivos", 0.9)
    return g


def test_c07_calculation_is_read_only():
    g = graph_with_other_activity()
    before = snapshot(g)
    for fn in (lambda: sa.discover(g, "nova", ["domain:arquivos"]), lambda: sa.select_known(g, "nova", ["cap:ler_arquivo"]),
               lambda: sa.discover(g, "outra", ["domain:arquivos"])):  # até com o nome de uma atividade existente
        fn()
    assert snapshot(g) == before


def test_c07_publish_writes_only_the_fresh_activity_through_graph_core():
    g = graph_with_other_activity()
    r = sa.discover(g, "nova", ["domain:arquivos"])
    nodes_edges = (g.nodes(), g.edges())
    other = g.activations("outra")
    out = sa.publish(g, r)
    assert out == {"activity_id": "nova", "published": 7}
    assert dict(g.activations("nova")) == {v["node_id"]: v["intensity"] for v in r["activated"]}
    assert g.get_activation("nova", "cap:listar_pasta") == 0.75 and g.get_activation("nova", "domain:arquivos") == 1.0
    assert (g.nodes(), g.edges()) == nodes_edges and g.activations("outra") == other
    assert g.activities() == ("nova", "outra")


def test_c07_publish_rejects_existing_activity_without_changes():
    g = graph_with_other_activity()
    r = sa.discover(g, "outra", ["domain:arquivos"])
    before = snapshot(g)
    with pytest.raises(ConflictError):
        sa.publish(g, r)
    assert snapshot(g) == before


def test_c07_publish_rejects_partial_unresolved_and_empty_results():
    g = build_catalog_graph()
    partial = sa.discover(g, "p", ["domain:arquivos"], sa.Config(max_expansions=1))
    assert partial["partial"] is True
    unresolved = sa.discover(g, "u", ["concept:pasta_autorizada"])
    empty = sa.discover(g, "e", [])
    before = snapshot(g)
    for r in (partial, unresolved, empty):
        with pytest.raises(InvalidInputError):
            sa.publish(g, r)
    assert snapshot(g) == before


def _tampered(g, mutate):
    r = copy.deepcopy(sa.discover(g, "nova", ["domain:arquivos"]))
    mutate(r)
    return r


@pytest.mark.parametrize("mutate", [
    lambda r: r["activated"][-1].update(node_id="cap:inexistente"),          # nó inexistente (último da lista)
    lambda r: r["activated"][-1].update(strength=0),
    lambda r: r["activated"][-1].update(strength=1001),
    lambda r: r["activated"][-1].update(strength=True),
    lambda r: r["activated"][-1].update(intensity=0.5),                       # inconsistente com a força
    lambda r: r["activated"].append(dict(r["activated"][0])),                 # nó repetido
    lambda r: r.update(activity_id="a b"),
    lambda r: r.update(mode="outro"),
    lambda r: r.update(partial=1),                                            # só False exato passa
    lambda r: r.update(activated="x"),
    lambda r: r["activated"].append("lixo"),
])
def test_c07_invalid_results_are_validated_before_any_write(mutate):
    g = graph_with_other_activity()
    r = _tampered(g, mutate)
    before = snapshot(g)
    with pytest.raises((InvalidInputError, NotFoundError)):
        sa.publish(g, r)
    assert snapshot(g) == before


def test_c07_publish_rejects_non_mapping():
    with pytest.raises(InvalidInputError):
        sa.publish(build_catalog_graph(), "resultado")  # type: ignore[arg-type]


def test_c07_write_failure_leaves_no_partial_publication(monkeypatch):
    g = graph_with_other_activity()
    r = sa.discover(g, "nova", ["domain:arquivos"])
    before = snapshot(g)
    real, calls = g.set_activation, []

    def flaky(activity_id, node_id, intensity):
        calls.append(node_id)
        if len(calls) == 4:
            raise RuntimeError("falha simulada")
        return real(activity_id, node_id, intensity)

    monkeypatch.setattr(g, "set_activation", flaky)
    with pytest.raises(RuntimeError):
        sa.publish(g, r)
    assert len(calls) == 4 and snapshot(g) == before                         # atividade nova limpa por inteiro


def test_c07_clearing_through_management_removes_only_that_activity():
    g = graph_with_other_activity()
    sa.publish(g, sa.discover(g, "nova", ["domain:arquivos"]))
    other = g.activations("outra")
    topology = (g.nodes(), g.edges())
    env = Management(g).execute("activity.clear", {"activity_id": "nova"})
    assert env["ok"] is True and env["result"]["removed_records"] == 7
    assert g.activities() == ("outra",) and g.activations("outra") == other and (g.nodes(), g.edges()) == topology


def test_c07_direct_result_can_be_published_too():
    g = build_catalog_graph()
    sa.publish(g, sa.select_known(g, "d", ["cap:ler_arquivo"]))
    assert g.get_activation("d", "cap:ler_arquivo") == 1.0


def test_c07_forged_minimal_envelope_is_rejected():
    g = build_catalog_graph()
    forged = {"activity_id": "fake", "mode": "discovery", "partial": False, "unresolved": False,
              "activated": [{"node_id": "domain:arquivos", "strength": 1000, "intensity": 1.0}]}
    before = snapshot(g)
    with pytest.raises(InvalidInputError):
        sa.publish(g, forged)
    assert snapshot(g) == before and g.activities() == ()


@pytest.mark.parametrize("mutate", [
    lambda r: r["activated"][0].update(strength=1000, intensity=True),         # True == 1.0, mas não é float
    lambda r: r.update(candidates=[]),
    lambda r: r.pop("candidates"),
    lambda r: r["candidates"][0].update(strength=1),                            # candidato × ativado inconsistente
    lambda r: r["candidates"].reverse(),                                       # ranking fora de ordem
    lambda r: r["candidates"].pop(),                                           # menos candidatos que os elegíveis ativados
    lambda r: r["candidates"][0].update(resource_ref="capability:outra"),
    lambda r: r["candidates"][0].update(node_id="domain:arquivos"),            # candidato não elegível
    lambda r: r.update(termination="expansion_budget"),                        # término incoerente com partial=False
    lambda r: r.update(eligible_reached=99),
    lambda r: r.update(config={"top_k": 5}),                                   # config malformada
    lambda r: r["config"].update(top_k=1),                                     # K menor que os candidatos listados
    lambda r: r.update(unresolved=0),
])
def test_c07_inconsistent_results_are_rejected_before_any_write(mutate):
    g = graph_with_other_activity()
    r = _tampered(g, mutate)
    before = snapshot(g)
    with pytest.raises((InvalidInputError, NotFoundError)):
        sa.publish(g, r)
    assert snapshot(g) == before


def test_c07_direct_result_must_have_full_strength_everywhere():
    g = build_catalog_graph()
    r = sa.select_known(g, "d", ["cap:ler_arquivo"])
    r["activated"][0].update(strength=500, intensity=0.5)
    r["candidates"][0].update(strength=500)
    with pytest.raises(InvalidInputError):
        sa.publish(g, r)


def test_c07_topology_changes_between_calculation_and_publication_are_refused():
    g = build_catalog_graph()
    r = sa.discover(g, "nova", ["cap:interpretar_documentos"])
    # referência removida: o candidato deixa de ser elegível
    g.update_node("cap:ler_arquivo", resource_ref=None)
    before = snapshot(g)
    with pytest.raises(InvalidInputError):
        sa.publish(g, r)
    assert snapshot(g) == before
    # referência trocada
    g.update_node("cap:ler_arquivo", resource_ref=("capability", "outra"))
    before = snapshot(g)
    with pytest.raises(InvalidInputError):
        sa.publish(g, r)
    assert snapshot(g) == before


def test_c07_node_removed_before_publication_is_refused_without_writes():
    g = build_catalog_graph()
    g.add_node("cap:temp", "capability", "Temp", resource_ref=("capability", "temp"))
    r = sa.discover(g, "nova", ["cap:temp"])
    g.remove_node("cap:temp")
    before = snapshot(g)
    with pytest.raises(NotFoundError):
        sa.publish(g, r)
    assert snapshot(g) == before and g.activities() == ()
