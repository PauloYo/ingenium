"""Auxiliares dos testes da Entrega C (grafos pequenos com valores calculados à mão)."""

import json

from experiments.nexus.graph_core import Graph


def cap(g: Graph, node_id: str, domain: str | None = None) -> None:
    g.add_node(node_id, "capability", node_id, resource_ref=("capability", node_id))
    if domain:
        g.add_edge(node_id, domain, "belongs_to", "fixture")


def build(nodes: list[tuple[str, str]], edges: list[tuple[str, str, str]], reverse: bool = False) -> Graph:
    """nodes: (id, kind) — capability recebe resource_ref; edges: (origem, tipo, destino) 'declared'."""
    g = Graph()
    for node_id, kind in (reversed(nodes) if reverse else nodes):
        g.add_node(node_id, kind, node_id, resource_ref=("capability", node_id) if kind == "capability" else None)
    for s, t, d in (reversed(edges) if reverse else edges):
        g.add_edge(s, d, t, "declared")
    return g


def snapshot(g: Graph):
    return (g.nodes(), g.edges(), g.activities(), tuple(g.activations(a) for a in g.activities()))


def logical(result: dict) -> dict:
    """Conteúdo lógico: tudo menos as contagens físicas do braço."""
    return {k: v for k, v in result.items() if k != "physical"}


def strengths(result: dict) -> dict[str, int]:
    return {v["node_id"]: v["strength"] for v in result["activated"]}


def cand(result: dict) -> list[tuple[str, int]]:
    return [(c["node_id"], c["strength"]) for c in result["candidates"]]


def as_json(result: dict) -> str:
    return json.dumps(result, sort_keys=True)
