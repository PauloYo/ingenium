from graph_core import Graph


def snapshot(g: Graph):
    """Estado observável completo do grafo, para provar que uma operação falha sem efeito."""
    return (g.nodes(), g.edges(), g.activities(), tuple(g.activations(a) for a in g.activities()))
