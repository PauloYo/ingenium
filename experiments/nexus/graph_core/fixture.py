"""Fixture controlada: 4 domínios e 11 capacidades inertes análogas ao registro da Synesis.

Não é um segundo catálogo de produção: nada aqui é importado de ``src/`` e as
referências ``capability:<nome>`` são apenas texto (o registro real nunca é consultado).
"""

from __future__ import annotations

from .graph import Graph

DOMAINS = {
    "diagnostico": "Diagnóstico do computador",
    "arquivos": "Arquivos e pastas",
    "conhecimento": "Interpretação de documentos",
    "desenvolvimento": "Projetos de software",
}

# nome da capacidade -> domínio (mesma partição do registro da Synesis, congelada em 2026-12-29)
CAPABILITIES = {
    "consultar_memoria": "diagnostico",
    "consultar_disco": "diagnostico",
    "listar_pasta": "arquivos",
    "buscar_arquivos": "arquivos",
    "maiores_arquivos": "arquivos",
    "info_arquivo": "arquivos",
    "ler_arquivo": "arquivos",
    "interpretar_documentos": "conhecimento",
    "analisar_projeto": "desenvolvimento",
    "consultar_git": "desenvolvimento",
    "localizar_codigo": "desenvolvimento",
}

CONCEPTS = {
    "somente_leitura": "Operações que não alteram nada",
    "pasta_autorizada": "Escopo de acesso a arquivos",
}

# Relações ilustrativas declaradas na fixture (não inferidas do registro).
DEPENDS_ON = [
    ("interpretar_documentos", "ler_arquivo"),
    ("localizar_codigo", "listar_pasta"),
    ("analisar_projeto", "listar_pasta"),
]
PROVIDES_CONTEXT_TO = [
    ("pasta_autorizada", "arquivos"),
    ("somente_leitura", "desenvolvimento"),
]


def build_catalog_graph() -> Graph:
    """Constrói o grafo da fixture (4 domínios + 11 capacidades + 2 conceitos)."""
    g = Graph()
    for domain_id, label in DOMAINS.items():
        g.add_node(f"domain:{domain_id}", "domain", label)
    for name, domain in CAPABILITIES.items():
        g.add_node(
            f"cap:{name}", "capability", name.replace("_", " "),
            metadata={"origem": "fixture"}, resource_ref=("capability", name),
        )
        g.add_edge(f"cap:{name}", f"domain:{domain}", "belongs_to", "fixture")
    for concept_id, label in CONCEPTS.items():
        g.add_node(f"concept:{concept_id}", "concept", label)
    for src, dst in DEPENDS_ON:
        g.add_edge(f"cap:{src}", f"cap:{dst}", "depends_on", "fixture")
    for src, dst in PROVIDES_CONTEXT_TO:
        g.add_edge(f"concept:{src}", f"domain:{dst}", "provides_context_to", "fixture")
    return g
