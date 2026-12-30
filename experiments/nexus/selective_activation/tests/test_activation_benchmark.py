"""C12 — o benchmark é reprodutível, descritivo e não declara ganho (smoke com poucas repetições)."""

import json

from experiments.nexus.selective_activation import benchmark as bm


def test_c12_generator_is_deterministic_and_documents_real_counts():
    a, b = bm.generate(50), bm.generate(50)
    assert a == b and bm.fingerprint(*a) == bm.fingerprint(*b)
    nodes, edges, queries = a
    assert sum(1 for d in nodes if d["kind"] == "capability") == 50 and len(nodes) == 60
    assert len(queries) == bm.QUERIES and all(1 <= len(q) <= 3 for q in queries)
    assert bm.fingerprint(*bm.generate(100)) != bm.fingerprint(*a)


def test_c12_smoke_run_has_both_representations_and_identical_logic():
    rep = bm.run(sizes=(11, 50), repetitions=3, warmup=1)
    assert [r["requested_eligible"] for r in rep["results"]] == [11, 50]
    for r in rep["results"]:
        assert r["logical_identical_graph_vs_flat"] is True
        assert set(r["latency_ns_per_query"]) == set(bm.ARM_NAMES)
        assert r["work"]["multihop_flat"]["mean_scanned_edges_physical"] > 0 == r["work"]["multihop_graph"]["mean_scanned_edges_physical"]
        assert r["work"]["multihop_flat"]["mean_evaluated_edges"] == r["work"]["multihop_graph"]["mean_evaluated_edges"]
        assert r["memory"]["graph_bytes"] > 0 and r["memory"]["flat_bytes"] > 0
        assert r["preparation"]["cold"]["graph_ns"] > 0
    md = bm.to_markdown(rep)
    assert "token" in md and "isolad" in md                      # ressalvas explícitas
    assert json.dumps(rep)


def test_c12_protocol_matches_the_contract():
    assert bm.SIZES == (11, 50, 100, 500) and bm.REPETITIONS >= 30 and bm.WARMUP >= 1
