"""B01–B08: contrato de gestão na fronteira estruturada (sem subprocesso, exceto B01)."""

import copy
import json

import pytest

from experiments.nexus.graph_core.fixture import build_catalog_graph
from experiments.nexus.graph_management.management import Management
from management_helpers import err, fixture_mgmt, line, new, ok, run_cli, snap

DOMAIN = '{"node_id":"domain:dev","kind":"domain","label":"Developer"}'
CAP = ('{"node_id":"cap:git","kind":"capability","label":"Git",'
       '"resource_ref":{"namespace":"capability","key":"consultar_git"}}')
EDGE = '{"source_id":"cap:git","target_id":"domain:dev","relation_type":"belongs_to"}'


def seeded() -> Management:
    m = new()
    ok(line(m, "node.add " + DOMAIN))
    ok(line(m, "node.add " + CAP))
    ok(line(m, "edge.add " + EDGE))
    ok(line(m, 'activation.set {"activity_id":"demo","node_id":"cap:git","intensity":0.7}'))
    return m


# --- B01 ---------------------------------------------------------------------


def test_b01_empty_startup_and_summary():
    code, out, _ = run_cli("graph.summary\ngraph.snapshot\n")
    assert code == 0
    assert out[0]["result"] == {"nodes": 0, "edges": 0, "activities": 0, "activation_records": 0}
    assert out[1]["result"] == {"nodes": [], "edges": [], "activities": []}


def test_b01_fixture_has_a_counts_and_content():
    code, out, _ = run_cli("graph.summary\n", "--fixture")
    assert code == 0
    # 4 domínios + 11 capacidades + 2 conceitos; 11 belongs_to + 3 depends_on + 2 provides_context_to
    assert out[0]["result"] == {"nodes": 17, "edges": 16, "activities": 0, "activation_records": 0}
    code, out, _ = run_cli('node.list {"kind":"domain"}\nnode.list {"kind":"capability"}\n', "--fixture")
    assert [out[0]["result"]["count"], out[1]["result"]["count"]] == [4, 11]
    # mesmo conteúdo que a fixture da Entrega A, sem catálogo duplicado
    assert snap(fixture_mgmt())["nodes"] == snap(Management(build_catalog_graph()))["nodes"]
    assert snap(fixture_mgmt())["edges"][0]["provenance"] == "fixture"


def test_b01_commands_share_one_graph_and_restart_is_empty():
    code, out, _ = run_cli("node.add " + DOMAIN + "\nnode.list\n")
    assert code == 0 and out[1]["result"]["count"] == 1
    code, out, _ = run_cli("node.list\n")  # novo processo: memória perdida
    assert out[0]["result"]["count"] == 0


# --- B02 ---------------------------------------------------------------------


def test_b02_add_show_list_and_kinds():
    m = new()
    node = ok(line(m, "node.add " + CAP))["node"]
    assert node == {"node_id": "cap:git", "kind": "capability", "label": "Git", "description": "",
                    "metadata": {}, "resource_ref": {"namespace": "capability", "key": "consultar_git"}}
    assert ok(line(m, 'node.show {"node_id":"cap:git"}'))["node"] == node
    ok(line(m, "node.add " + DOMAIN))
    assert [n["node_id"] for n in ok(m.execute("node.list"))["nodes"]] == ["cap:git", "domain:dev"]
    assert ok(m.execute("node.list", {"kind": "domain"}))["count"] == 1
    err(m.execute("node.list", {"kind": "alien"}), "invalid_input")


def test_b02_same_label_distinct_ids():
    m = new()
    ok(m.execute("node.add", {"node_id": "a", "kind": "concept", "label": "Igual"}))
    ok(m.execute("node.add", {"node_id": "b", "kind": "concept", "label": "Igual"}))
    assert ok(m.execute("graph.summary"))["nodes"] == 2


@pytest.mark.parametrize("args,code", [
    ({"node_id": "cap:git", "kind": "capability", "label": "outro"}, "duplicate"),
    ({"node_id": "bad id", "kind": "capability", "label": "x"}, "invalid_input"),
    ({"node_id": "n", "kind": "alien", "label": "x"}, "invalid_input"),
    ({"node_id": "n", "kind": "concept", "label": ""}, "invalid_input"),
    ({"node_id": "n", "kind": "concept", "label": "x" * 81}, "invalid_input"),
    ({"node_id": "n", "kind": "concept", "label": "x", "metadata": {"k": 1}}, "invalid_input"),
    ({"node_id": "n", "kind": "concept", "label": "x", "resource_ref": {"namespace": "Bad NS", "key": "k"}}, "invalid_input"),
    ({"node_id": "n", "kind": "concept", "label": "x", "resource_ref": {"namespace": "ns"}}, "invalid_arguments"),
])
def test_b02_duplicate_and_invalid_fail_without_mutation(args, code):
    m = seeded()
    before = snap(m)
    err(m.execute("node.add", args), code)
    assert snap(m) == before


# --- B03 ---------------------------------------------------------------------


def test_b03_partial_update_preserves_everything_else():
    m = seeded()
    before = snap(m)
    node = ok(m.execute("node.update", {"node_id": "cap:git", "label": "Git local"}))["node"]
    assert node["label"] == "Git local" and node["kind"] == "capability"
    assert node["resource_ref"] == {"namespace": "capability", "key": "consultar_git"}
    after = snap(m)
    assert after["edges"] == before["edges"] and after["activities"] == before["activities"]
    changed = [n for n in after["nodes"] if n not in before["nodes"]]
    assert [n["node_id"] for n in changed] == ["cap:git"]
    ok(m.execute("node.update", {"node_id": "cap:git", "description": "Consulta Git", "metadata": {"a": "1"}}))
    ok(m.execute("node.update", {"node_id": "cap:git", "resource_ref": {"namespace": "capability", "key": "outro"}}))
    n = ok(m.execute("node.show", {"node_id": "cap:git"}))["node"]
    assert (n["label"], n["description"], n["metadata"], n["resource_ref"]["key"]) == ("Git local", "Consulta Git", {"a": "1"}, "outro")
    assert ok(m.execute("node.neighbors", {"node_id": "cap:git", "direction": "outgoing"}))["count"] == 1
    assert ok(m.execute("activation.show", {"activity_id": "demo", "node_id": "cap:git"}))["intensity"] == 0.7


def test_b03_explicit_clearing():
    m = seeded()
    ok(m.execute("node.update", {"node_id": "cap:git", "metadata": {"a": "1"}}))
    n = ok(m.execute("node.update", {"node_id": "cap:git", "metadata": {}, "resource_ref": None, "description": ""}))["node"]
    assert n["metadata"] == {} and n["resource_ref"] is None and n["description"] == ""


# --- B04 ---------------------------------------------------------------------


@pytest.mark.parametrize("args,code", [
    ({"node_id": "cap:git"}, "invalid_arguments"),                      # patch vazio
    ({"node_id": "ghost", "label": "x"}, "not_found"),
    ({"node_id": "cap:git", "kind": "domain"}, "invalid_arguments"),    # kind imutável
    ({"node_id": "cap:git", "new_id": "x", "label": "x"}, "invalid_arguments"),
    ({"node_id": "cap:git", "label": ""}, "invalid_input"),
    ({"node_id": "cap:git", "label": 5}, "invalid_arguments"),
    ({"node_id": "cap:git", "metadata": {"k": 1}}, "invalid_input"),
    ({"node_id": "cap:git", "metadata": []}, "invalid_arguments"),
    ({"node_id": "cap:git", "resource_ref": "capability:x"}, "invalid_arguments"),
])
def test_b04_rejected_updates_leave_graph_unchanged(args, code):
    m = seeded()
    before = snap(m)
    err(m.execute("node.update", args), code)
    assert snap(m) == before


def test_b04_mixed_valid_and_invalid_is_atomic():
    m = seeded()
    before = snap(m)
    err(m.execute("node.update", {"node_id": "cap:git", "label": "Novo", "description": "d" * 201}), "invalid_input")
    err(m.execute("node.update", {"node_id": "cap:git", "label": "Novo", "metadata": {"k": 1}}), "invalid_input")
    err(m.execute("node.update", {"node_id": "cap:git", "label": "Novo", "kind": "domain"}), "invalid_arguments")
    assert snap(m) == before


def test_b04_no_aliasing_between_results_inputs_and_core():
    m = seeded()
    meta = {"a": "1"}
    ok(m.execute("node.update", {"node_id": "cap:git", "metadata": meta}))
    meta["a"] = "mutado"  # entrada alterada depois
    first = snap(m)
    assert first["nodes"][0]["metadata"] == {"a": "1"}
    reference = copy.deepcopy(first)
    first["nodes"][0]["metadata"]["a"] = "x"  # resultado alterado depois
    first["nodes"][0]["label"] = "x"
    first["edges"].clear()
    first["activities"].clear()
    node = ok(m.execute("node.show", {"node_id": "cap:git"}))["node"]
    node["metadata"]["a"] = "y"
    assert snap(m) == reference


# --- B05 ---------------------------------------------------------------------


def test_b05_edges_and_one_hop_inspection():
    m = seeded()
    e = ok(line(m, "edge.show " + EDGE))["edge"]
    assert e == {"source_id": "cap:git", "target_id": "domain:dev", "relation_type": "belongs_to", "provenance": "declared"}
    ok(m.execute("edge.add", {"source_id": "cap:git", "target_id": "domain:dev", "relation_type": "depends_on"}))
    assert ok(m.execute("edge.list"))["count"] == 2  # tipos distintos para o mesmo par
    out = ok(m.execute("node.neighbors", {"node_id": "cap:git", "direction": "outgoing"}))
    assert [x["relation_type"] for x in out["edges"]] == ["belongs_to", "depends_on"]
    only = ok(m.execute("node.neighbors", {"node_id": "cap:git", "direction": "outgoing", "relation_type": "depends_on"}))
    assert only["count"] == 1
    inc = ok(m.execute("node.neighbors", {"node_id": "domain:dev", "direction": "incoming"}))
    assert inc["count"] == 2 and {x["source_id"] for x in inc["edges"]} == {"cap:git"}
    assert ok(m.execute("node.neighbors", {"node_id": "domain:dev", "direction": "outgoing"}))["count"] == 0
    err(m.execute("node.neighbors", {"node_id": "domain:dev", "direction": "sideways"}), "invalid_input")
    ok(line(m, "edge.remove " + EDGE))
    err(line(m, "edge.show " + EDGE), "not_found")
    assert ok(m.execute("graph.summary"))["edges"] == 1


def test_b05_cycles_are_kept_and_not_traversed():
    m = new()
    for i in "ab":
        ok(m.execute("node.add", {"node_id": i, "kind": "concept", "label": i}))
    ok(m.execute("edge.add", {"source_id": "a", "target_id": "b", "relation_type": "depends_on"}))
    ok(m.execute("edge.add", {"source_id": "b", "target_id": "a", "relation_type": "depends_on"}))
    out = ok(m.execute("node.neighbors", {"node_id": "a", "direction": "outgoing"}))
    assert [x["target_id"] for x in out["edges"]] == ["b"]  # um salto, sem recursão
    assert ok(m.execute("edge.list"))["count"] == 2


# --- B06 ---------------------------------------------------------------------


def test_b06_invalid_edges_and_conflicting_removals():
    m = seeded()
    before = snap(m)
    err(line(m, "edge.add " + EDGE), "duplicate")
    err(m.execute("edge.add", {"source_id": "cap:git", "target_id": "ghost", "relation_type": "depends_on"}), "not_found")
    err(m.execute("edge.add", {"source_id": "ghost", "target_id": "cap:git", "relation_type": "depends_on"}), "not_found")
    err(m.execute("edge.add", {"source_id": "cap:git", "target_id": "cap:git", "relation_type": "depends_on"}), "invalid_input")
    err(m.execute("edge.add", {"source_id": "cap:git", "target_id": "domain:dev", "relation_type": "likes"}), "invalid_input")
    err(m.execute("edge.add", {"source_id": "cap:git", "target_id": "domain:dev", "relation_type": "depends_on", "provenance": "inferred"}), "invalid_input")
    err(m.execute("node.remove", {"node_id": "domain:dev"}), "conflict")  # conectado
    err(m.execute("node.remove", {"node_id": "cap:git"}), "conflict")
    assert snap(m) == before


def test_b06_explicit_cleanup_succeeds_and_nothing_cascades():
    m = seeded()
    ok(line(m, "edge.remove " + EDGE))
    err(m.execute("node.remove", {"node_id": "cap:git"}), "conflict")  # ainda ativo
    ok(m.execute("node.remove", {"node_id": "domain:dev"}))
    assert ok(m.execute("graph.summary"))["nodes"] == 1  # cap:git não foi removido junto
    ok(m.execute("activity.clear", {"activity_id": "demo"}))
    ok(m.execute("node.remove", {"node_id": "cap:git"}))
    err(m.execute("node.remove", {"node_id": "cap:git"}), "not_found")
    assert ok(m.execute("graph.summary"))["nodes"] == 0


# --- B07 ---------------------------------------------------------------------


def test_b07_activation_set_show_list_clear_and_boundaries():
    m = seeded()
    for value in (0, 0.0, 0.25, 1, 1.0):
        view = ok(m.execute("activation.set", {"activity_id": "t", "node_id": "cap:git", "intensity": value}))
        assert view["intensity"] == float(value) and view["active"] is (value != 0)
    assert ok(m.execute("activation.list", {"activity_id": "t"}))["count"] == 1
    ok(m.execute("activation.set", {"activity_id": "t", "node_id": "cap:git", "intensity": 0}))
    assert ok(m.execute("activation.list", {"activity_id": "t"}))["records"] == []
    ok(m.execute("activation.set", {"activity_id": "t", "node_id": "cap:git", "intensity": 0.5}))
    view = ok(m.execute("activation.clear", {"activity_id": "t", "node_id": "cap:git"}))
    assert view == {"activity_id": "t", "node_id": "cap:git", "intensity": 0.0, "active": False}
    ok(m.execute("activation.clear", {"activity_id": "t", "node_id": "cap:git"}))  # idempotente


@pytest.mark.parametrize("value", [-0.1, 1.0000001, 2, -1, True, False, "0.5", None, [0.5]])
def test_b07_wrong_values_fail(value):
    m = seeded()
    before = snap(m)
    env = m.execute("activation.set", {"activity_id": "t", "node_id": "cap:git", "intensity": value})
    assert env["ok"] is False and env["error"]["code"] in ("invalid_input", "invalid_arguments")
    assert snap(m) == before


def test_b07_activities_are_independent_and_nothing_propagates():
    m = seeded()
    ok(m.execute("node.add", {"node_id": "other", "kind": "concept", "label": "o"}))
    ok(m.execute("activation.set", {"activity_id": "t2", "node_id": "domain:dev", "intensity": 1}))
    ok(m.execute("activation.set", {"activity_id": "t2", "node_id": "cap:git", "intensity": 0.2}))
    assert ok(m.execute("activity.list"))["activities"] == [
        {"activity_id": "demo", "records": 1}, {"activity_id": "t2", "records": 2}]
    structure = (snap(m)["nodes"], snap(m)["edges"])
    assert ok(m.execute("activity.clear", {"activity_id": "t2"}))["removed_records"] == 2
    assert ok(m.execute("activation.show", {"activity_id": "demo", "node_id": "cap:git"}))["intensity"] == 0.7
    assert (snap(m)["nodes"], snap(m)["edges"]) == structure
    # nenhum vizinho foi ativado automaticamente
    assert ok(m.execute("activation.show", {"activity_id": "demo", "node_id": "domain:dev"}))["active"] is False
    ok(m.execute("node.neighbors", {"node_id": "cap:git", "direction": "outgoing"}))
    assert ok(m.execute("activation.list", {"activity_id": "demo"}))["count"] == 1
    err(m.execute("activation.show", {"activity_id": "demo", "node_id": "ghost"}), "not_found")
    err(m.execute("activity.clear", {"activity_id": "bad id"}), "invalid_input")


# --- B08 ---------------------------------------------------------------------


def test_b08_summary_and_snapshot_agree_and_are_stable():
    m = seeded()
    ok(m.execute("activation.set", {"activity_id": "z", "node_id": "domain:dev", "intensity": 1}))
    s1, s2 = snap(m), snap(m)
    assert s1 == s2 and json.dumps(s1) == json.dumps(s2)
    summary = ok(m.execute("graph.summary"))
    assert summary == {"nodes": len(s1["nodes"]), "edges": len(s1["edges"]),
                       "activities": len(s1["activities"]),
                       "activation_records": sum(len(a["records"]) for a in s1["activities"])}
    assert summary == {"nodes": 2, "edges": 1, "activities": 2, "activation_records": 2}
    assert list(s1) == ["nodes", "edges", "activities"]
    assert list(s1["nodes"][0]) == ["node_id", "kind", "label", "description", "metadata", "resource_ref"]
    assert "active" not in json.dumps(s1)  # estado derivado não é armazenado nem serializado


def test_b08_equivalent_insertion_order_gives_identical_snapshot():
    a, b = new(), new()
    nodes = [{"node_id": i, "kind": "concept", "label": i, "metadata": {"y": "2", "x": "1"}} for i in "cab"]
    for n in nodes:
        ok(a.execute("node.add", n))
    for n in reversed(nodes):
        ok(b.execute("node.add", {**n, "metadata": {"x": "1", "y": "2"}}))
    for m, order in ((a, ("c", "a")), (b, ("a", "c"))):
        ok(m.execute("edge.add", {"source_id": order[0], "target_id": "b", "relation_type": "depends_on"}))
        ok(m.execute("edge.add", {"source_id": order[1], "target_id": "b", "relation_type": "depends_on"}))
    ok(a.execute("activation.set", {"activity_id": "q", "node_id": "a", "intensity": 1}))
    ok(a.execute("activation.set", {"activity_id": "p", "node_id": "b", "intensity": 1}))
    ok(b.execute("activation.set", {"activity_id": "p", "node_id": "b", "intensity": 1}))
    ok(b.execute("activation.set", {"activity_id": "q", "node_id": "a", "intensity": 1}))
    assert json.dumps(snap(a)) == json.dumps(snap(b))


def test_b08_read_commands_never_mutate():
    m = seeded()
    before = json.dumps(snap(m))
    for cmd, args in [("help", {}), ("node.show", {"node_id": "cap:git"}), ("node.list", {}), ("edge.list", {}),
                      ("edge.show", {"source_id": "cap:git", "target_id": "domain:dev", "relation_type": "belongs_to"}),
                      ("node.neighbors", {"node_id": "cap:git", "direction": "incoming"}),
                      ("activation.show", {"activity_id": "demo", "node_id": "cap:git"}),
                      ("activation.list", {"activity_id": "demo"}), ("activity.list", {}),
                      ("graph.summary", {}), ("graph.snapshot", {})]:
        ok(m.execute(cmd, args))
    assert json.dumps(snap(m)) == before


# --- mudança mínima no Graph Core (update_node) -------------------------------


def test_b03_core_update_node_unset_vs_none_and_identity():
    from experiments.nexus.graph_core import UNSET, Graph, InvalidInputError
    g = Graph()
    g.add_node("n", "concept", "L", "d", {"a": "1"}, ("ns", "k"))
    g.add_node("m", "concept", "M")
    g.add_edge("n", "m", "depends_on")
    g.set_activation("t", "n", 0.4)
    with pytest.raises(InvalidInputError):
        g.update_node("n")
    assert g.update_node("n", label="L1", description=UNSET).description == "d"  # UNSET = não informado
    assert g.update_node("n", resource_ref=None).resource_ref is None  # None = limpar
    assert g.update_node("n", metadata=None).metadata == {}
    n = g.update_node("n", label="L2")
    assert (n.node_id, n.kind) == ("n", "concept")
    assert g.get_node("n") is n and g.edge_count == 1 and g.get_activation("t", "n") == 0.4
    with pytest.raises(TypeError):
        g.update_node("n", kind="domain")  # kind não é parâmetro: imutável por construção
