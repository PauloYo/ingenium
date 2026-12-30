"""Ajustes da revisão arquitetural (REV-B01, REV-B02, REV-B04). Sem mudar B01–B13."""

import importlib.util
import json

import pytest

from management_helpers import PKG, err, new, ok, snap


# --- REV-B01: linha vazia na API ---------------------------------------------


@pytest.mark.parametrize("text", ["", " ", "   ", "\t", "\r\n", "\u00a0 "])
def test_b09_api_blank_line_is_explicit_error_not_exception(text):
    m = new()
    ok(m.execute("node.add", {"node_id": "a", "kind": "concept", "label": "A"}))
    before = snap(m)
    err(m.execute_line(text), "empty_line")
    assert m.execute_line(text)["command"] is None
    assert snap(m) == before
    ok(m.execute_line('node.show {"node_id":"a"}'))  # continua funcionando


def test_b09_api_non_str_line_is_rejected():
    m = new()
    for bad in (None, 5, b"graph.summary", ["graph.summary"]):
        err(m.execute_line(bad), "invalid_arguments")


# --- REV-B02: chamadas estruturadas malformadas ------------------------------

MALFORMED = [
    ("node.show", {1: 0, "extra": 1}),
    ("node.show", {1: "a"}),
    ("node.show", {None: "a", "node_id": "a"}),
    ("node.show", {("t",): 1}),
    ("node.show", {b"node_id": "a"}),
    ("node.show", [("node_id", "a")]),
    ("node.show", "node_id"),
    ("node.show", 5),
    ("node.add", {"node_id": "x", "kind": "concept", "label": "l", "metadata": {1: "v"}}),
    ("node.add", {"node_id": "x", "kind": "concept", "label": "l", "metadata": {"k": None}}),
    ("node.add", {"node_id": "x", "kind": "concept", "label": "l", "resource_ref": {1: 2, "key": "k"}}),
    ("node.update", {"node_id": "a", "resource_ref": {"namespace": "ns", "key": 3}}),
    ("activation.set", {"activity_id": "t", "node_id": "a", "intensity": float("nan")}),
    ("activation.set", {"activity_id": "t", "node_id": "a", "intensity": float("inf")}),
    ("activation.set", {"activity_id": "t", "node_id": "a", "intensity": 10**400}),
    ("activation.set", {"activity_id": "t", "node_id": "a", "intensity": -(10**400)}),
    (None, {}), (5, {}), (["node.show"], {}), ({"x": 1}, {}), ("node.show\x00", {"node_id": "a"}),
]


@pytest.mark.parametrize("name,args", MALFORMED)
def test_b09_malformed_structured_calls_return_envelope_and_keep_graph(name, args):
    m = new()
    ok(m.execute("node.add", {"node_id": "a", "kind": "concept", "label": "A"}))
    ok(m.execute("activation.set", {"activity_id": "t", "node_id": "a", "intensity": 0.5}))
    before = json.dumps(snap(m))
    env = m.execute(name, args)  # nunca levanta
    assert env["ok"] is False and env["error"]["code"] in (
        "invalid_arguments", "invalid_input", "unknown_command", "not_found"), env
    assert json.dumps(snap(m)) == before
    assert ok(m.execute("node.show", {"node_id": "a"}))["node"]["label"] == "A"  # continua


def test_b09_non_string_keys_are_invalid_arguments():
    m = new()
    err(m.execute("node.show", {1: 0, "extra": 1}), "invalid_arguments")
    err(m.execute("graph.summary", {1: 1}), "invalid_arguments")


# --- REV-B04: falha do ambiente Git bloqueia a validação ----------------------


def _load_validate():
    spec = importlib.util.spec_from_file_location("graph_management_validate", PKG / "validate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _stub(mod, monkeypatch):
    per = {c: {"tests": ["t"], "passed": 1, "failed": 0} for c in mod.B_CRITERIA}
    per_a = {c: {"tests": ["t"], "passed": 1, "failed": 0} for c in mod.A_CRITERIA}
    info = {"ok": True, "summary": "stub", "problems": [], "tests_run": 1}
    monkeypatch.setattr(mod, "run_tests", lambda d, p, c: (per, info) if p == "b" else (per_a, info))
    monkeypatch.setattr(mod, "production_and_a_check", lambda: {"ok": True})
    monkeypatch.setattr(mod, "run_regression", lambda: {"ok": True, "current": {"summary": "s", "skip_reasons": []},
                                                        "baseline": {"summary": "s", "skip_reasons": []}})
    monkeypatch.setattr(mod, "run_benchmark", lambda out, rounds: {"ok": True, "problems": []})


def test_b12_validation_fails_when_environment_cannot_be_identified(tmp_path, monkeypatch, capsys):
    mod = _load_validate()
    _stub(mod, monkeypatch)

    def broken():
        raise mod.StepError("git indisponível")

    monkeypatch.setattr(mod, "identify_environment", broken)
    code = mod.main(["--out", str(tmp_path)])
    result = json.loads(next(tmp_path.glob("validation-*.json")).read_text(encoding="utf-8"))
    report = next(tmp_path.glob("validation-*.md")).read_text(encoding="utf-8")
    assert code == 1
    assert result["verdict"]["ENV"] == "FAIL" and result["verdict"]["B12"] == "FAIL" and result["verdict"]["B13"] == "FAIL"
    assert "FALHA: ambiente/commit não identificado" in report and "git indisponível" in report


def test_b12_validation_passes_with_identified_environment(tmp_path, monkeypatch):
    mod = _load_validate()
    _stub(mod, monkeypatch)
    monkeypatch.setattr(mod, "identify_environment", lambda: {"ok": True, "commit": "abc", "python": "p", "platform": "x"})
    code = mod.main(["--out", str(tmp_path)])
    result = json.loads(next(tmp_path.glob("validation-*.json")).read_text(encoding="utf-8"))
    assert code == 0 and result["verdict"]["ENV"] == "PASS" and result["verdict"]["B13"] == "REPORTED"
