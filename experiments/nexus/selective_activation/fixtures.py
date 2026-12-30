"""Topologias congeladas da pré-registração (N0.4-C). Dados inertes: nada é lido ou executado.

* ``FX``: a fixture de 17 nós da Entrega A (``graph_core.fixture``), sem alterações.
* ``LAB``: topologia sintética do laboratório com domínios múltiplos, links enganosos, ciclos,
  nós de mesmo rótulo, um hub denso e uma região desconectada.

Qualquer alteração aqui muda ``graph_fingerprint`` e quebra o teste de congelamento
(ver PREREGISTRATION.md, histórico de mudanças).
"""

from __future__ import annotations

import hashlib
import json

from ..graph_core import Graph
from ..graph_core.fixture import build_catalog_graph

LAB_DOMAINS = {
    "billing": "Billing", "inventory": "Inventory", "reporting": "Reporting",
    "messaging": "Messaging", "archive": "Archive", "shared": "Shared services",
}
LAB_CONCEPTS = {
    "customer_data": "Customer data", "read_only": "Read only", "audit_trail": "Audit trail",
    "confidential": "Confidential", "retention": "Retention",
}
# capacidade -> (domínio, rótulo)
LAB_CAPABILITIES = {
    "invoice_create": ("billing", "Create invoice"),
    "invoice_lookup": ("billing", "Lookup"),
    "payment_status": ("billing", "Payment status"),
    "tax_calc": ("billing", "Tax calculation"),
    "stock_query": ("inventory", "Stock query"),
    "stock_adjust": ("inventory", "Stock adjustment"),
    "supplier_lookup": ("inventory", "Lookup"),
    "report_build": ("reporting", "Build report"),
    "chart_render": ("reporting", "Render chart"),
    "export_csv": ("reporting", "Export CSV"),
    "summary_text": ("reporting", "Summary text"),
    "email_send": ("messaging", "Send email"),
    "email_search": ("messaging", "Search email"),
    "template_fill": ("messaging", "Fill template"),
    "archive_lookup": ("archive", "Lookup"),
    "archive_restore": ("archive", "Restore archive"),
    "shared_audit": ("shared", "Audit shared services"),
}
HUB_SIZE = 40  # shared_001 .. shared_040, todos em domain:shared

LAB_DEPENDS_ON = [  # (origem, destino), proveniência "declared"
    ("invoice_create", "tax_calc"), ("invoice_create", "invoice_lookup"),
    ("email_send", "template_fill"), ("template_fill", "invoice_lookup"),
    ("report_build", "stock_query"), ("report_build", "payment_status"),
    ("stock_adjust", "stock_query"),
    ("stock_query", "supplier_lookup"), ("supplier_lookup", "stock_query"),            # ciclo de 2
    ("summary_text", "chart_render"), ("chart_render", "export_csv"), ("export_csv", "summary_text"),  # ciclo de 3
    ("email_search", "supplier_lookup"),  # link legado/enganoso (ver PREREGISTRATION.md)
]
LAB_PROVIDES_CONTEXT_TO = [  # (conceito, domínio), proveniência "fixture"
    ("customer_data", "billing"), ("customer_data", "messaging"),
    ("read_only", "reporting"), ("read_only", "inventory"),
    ("audit_trail", "billing"), ("audit_trail", "shared"),
    ("confidential", "billing"), ("confidential", "messaging"), ("confidential", "reporting"),
    ("confidential", "inventory"), ("confidential", "shared"),
    ("retention", "archive"),
]


def build_fx_graph() -> Graph:
    """A fixture da Entrega A (17 nós), sem alterações."""
    return build_catalog_graph()


def build_lab_graph() -> Graph:
    g = Graph()
    for d, label in LAB_DOMAINS.items():
        g.add_node(f"domain:{d}", "domain", label)
    for c, label in LAB_CONCEPTS.items():
        g.add_node(f"concept:{c}", "concept", label)
    caps = dict(LAB_CAPABILITIES)
    for i in range(1, HUB_SIZE + 1):
        caps[f"shared_{i:03d}"] = ("shared", f"Shared service {i:03d}")
    for name, (domain, label) in caps.items():
        extra = {"legacy": "depends_on supplier_lookup is stale"} if name == "email_search" else {}
        g.add_node(f"cap:{name}", "capability", label, metadata={"origem": "lab", **extra},
                   resource_ref=("capability", name))
        g.add_edge(f"cap:{name}", f"domain:{domain}", "belongs_to", "fixture")
    for s, t in LAB_DEPENDS_ON:
        g.add_edge(f"cap:{s}", f"cap:{t}", "depends_on", "declared")
    for c, d in LAB_PROVIDES_CONTEXT_TO:
        g.add_edge(f"concept:{c}", f"domain:{d}", "provides_context_to", "fixture")
    return g


GRAPHS = {"FX": build_fx_graph, "LAB": build_lab_graph}


def graph_fingerprint(g: Graph) -> str:
    """SHA-256 do conteúdo canônico (nós e arestas ordenados; sem ativações)."""
    payload = {
        "nodes": [[n.node_id, n.kind, n.label, n.description, sorted(n.metadata.items()),
                   None if n.resource_ref is None else [n.resource_ref.namespace, n.resource_ref.key]]
                  for n in g.nodes()],
        "edges": [[e.source_id, e.relation_type, e.target_id, e.provenance] for e in g.edges()],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
