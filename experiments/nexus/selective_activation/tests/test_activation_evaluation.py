"""C09 — pré-registro congelado, métricas definidas e todo caso/falha relatado."""

import json
import re
from pathlib import Path

from experiments.nexus.selective_activation import evaluate as ev
from experiments.nexus.selective_activation.fixtures import GRAPHS, graph_fingerprint
from experiments.nexus.selective_activation.scenarios import DIRECT_CHECKS, SCENARIOS, scenarios_fingerprint

PREREG = Path(__file__).resolve().parents[1] / "PREREGISTRATION.md"


def test_c09_frozen_hashes_match_preregistration_document():
    text = PREREG.read_text(encoding="utf-8")
    for name, build in GRAPHS.items():
        assert graph_fingerprint(build()) in text, f"fixture {name} mudou depois do pré-registro"
    assert scenarios_fingerprint() in text, "cenários mudaram depois do pré-registro"


def test_c09_preregistration_has_history_and_policy_not_tuned():
    text = PREREG.read_text(encoding="utf-8")
    assert "## Histórico de mudanças" in text and "2026-12-30 | Criação" in text
    assert [(k, v) for k, v in ev.sa.ATTENUATION.items()] == [
        ("belongs_to", (50, 75)), ("depends_on", (85, None)), ("provides_context_to", (None, 80))]
    d = ev.sa.DEFAULT_CONFIG
    assert (d.max_depth, d.min_strength, d.max_expansions, d.max_edge_evaluations, d.top_k) == (3, 200, 32, 128, 5)


def test_c09_scenario_set_meets_the_contract():
    dev = [s for s in SCENARIOS if s["split"] == "dev"]
    res = [s for s in SCENARIOS if s["split"] == "reserved"]
    assert len(SCENARIOS) >= 12 and len(dev) == 6 and len(res) == 6 and len(DIRECT_CHECKS) >= 2
    tags = {t for s in SCENARIOS for t in s["tags"]}
    assert {"one_hop", "multihop", "incorrect_seed", "missing_seed", "misleading_path", "ambiguous_seeds", "cycle",
            "hub", "budget", "no_relevant", "cross_domain"} <= tags
    for s in SCENARIOS:
        assert s["rationale"] and s["task"] and len(s["gold"]) <= 5
        g = GRAPHS[s["graph"]]()
        assert all(g.get_node(i).kind == "capability" for i in s["gold"])


def test_c09_metrics_define_empty_cases_explicitly():
    m = ev.metrics([], [])
    assert m["precision"] is None and m["recall"] is None and m["correct_no_result"] is True and m["exact_set"] is True
    m = ev.metrics(["a"], [])
    assert m["precision"] == 0.0 and m["recall"] is None and m["fp"] == 1 and m["correct_no_result"] is False
    m = ev.metrics([], ["a"])
    assert m["precision"] is None and m["recall"] == 0.0 and m["fn"] == 1
    m = ev.metrics(["a", "b"], ["b", "c"])
    assert (m["tp"], m["fp"], m["fn"]) == (1, 1, 1) and m["precision"] == 0.5 and m["recall"] == 0.5 and not m["exact_set"]


def test_c09_aggregate_counts_na_instead_of_dropping_cases():
    rows = [{"id": "x", **ev.metrics([], []), "unresolved": True, "partial": False},
            {"id": "y", **ev.metrics(["a"], ["a"]), "unresolved": False, "partial": False}]
    a = ev.aggregate(rows)
    assert a["cases"] == 2 and a["macro_precision_na"] == 1 and a["macro_recall_na"] == 1 and a["macro_recall"] == 1.0
    assert a["correct_no_result_cases"] == 1 and a["failure_cases"] == []


def test_c09_report_covers_every_case_arm_and_both_splits():
    rep = ev.evaluate()
    assert [c["id"] for c in rep["cases"]] == [s["id"] for s in SCENARIOS]
    for c in rep["cases"]:
        assert set(c["arms"]) == set(ev.ARMS)
    assert rep["summary"]["dev"]["multihop_graph"]["cases"] == 6 and rep["summary"]["reserved"]["multihop_graph"]["cases"] == 6
    assert rep["graph_flat_all_identical"] is True
    md = ev.to_markdown(rep)
    for s in SCENARIOS:
        assert re.search(rf"\| {s['id']} \|", md)
    assert "Falhas e parcialidades" in md and "N/A" in md
    assert json.dumps(rep)                                    # compatível com JSON


def test_c09_report_content_is_deterministic():
    assert json.dumps(ev.evaluate(), sort_keys=True) == json.dumps(ev.evaluate(), sort_keys=True)


def test_c09_full_catalogue_arm_is_reference_with_size_and_coverage():
    rep = ev.evaluate()
    row = next(c for c in rep["cases"] if c["id"] == "R03")["arms"]["full_catalogue"]
    assert row["mode"] == "reference" and row["catalogue_size"] == 57 and row["coverage"] == 1.0 and row["work"] is None
