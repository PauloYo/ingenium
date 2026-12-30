"""Demonstração determinista (N0.4-C): ``python -m experiments.nexus.selective_activation``.

Roda sobre a fixture de A, em memória: caminho direto, descoberta, publicação numa atividade nova e
inspeção/limpeza pela gestão (B). Saída ASCII, uma linha JSON por passo, idêntica em qualquer SO.
Não chama modelo, rede nem lê/executa recursos.
"""

from __future__ import annotations

import json

from ..graph_core.fixture import build_catalog_graph
from ..graph_management.management import Management
from . import activation as sa


def lines() -> list[str]:
    g = build_catalog_graph()
    m = Management(g)
    out: list[dict] = []
    out.append({"step": "direct", "result": sa.select(g, "demo", known=["cap:ler_arquivo", "cap:listar_pasta"])})
    r = sa.select(g, "demo", seeds=["cap:interpretar_documentos"])
    out.append({"step": "discover", "result": r})
    out.append({"step": "publish", "result": sa.publish(g, r)})
    out.append({"step": "inspect", "result": m.execute("activation.list", {"activity_id": "demo"})})
    out.append({"step": "publish_again_refused", "result": _refused(g, r)})
    out.append({"step": "clear", "result": m.execute("activity.clear", {"activity_id": "demo"})})
    out.append({"step": "unresolved", "result": sa.select(g, "demo", seeds=["concept:pasta_autorizada"])})
    return [json.dumps(item, ensure_ascii=True, separators=(",", ":")) for item in out]


def _refused(g, r) -> dict:
    try:
        sa.publish(g, r)
    except Exception as exc:  # noqa: BLE001 - a demo mostra o erro explícito
        return {"error": type(exc).__name__}
    return {"error": None}


def main() -> int:
    print("\n".join(lines()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
