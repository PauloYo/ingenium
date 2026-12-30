"""Ativação seletiva por propagação limitada em relações tipadas (Nexus N0.4-C).

Política congelada em docs/NEXUS-N0-C-SELECTIVE-ACTIVATION.md ("Candidate policy"); percentuais e
limites são hipóteses não calibradas, não decisões de produção. Só biblioteca padrão e a API pública
do Graph Core (A). Nada aqui chama modelo, lê arquivo, resolve ``resource_ref`` ou executa algo:
semente e alvos conhecidos vêm do chamador; ``resource_ref`` e topologia permanecem inertes.

Funções públicas:

* ``select``: ponto de entrada; exatamente um de ``known`` (IDs de alvos) ou ``seeds``;
* ``select_known``: caminho direto, sem travessia nem expansão de vizinhos;
* ``discover``: propagação limitada a partir de sementes explícitas;
* ``publish``: publicação explícita e atômica do resultado numa atividade NOVA do Graph Core.

O cálculo é somente leitura (nunca altera o grafo) e determinista. O resultado é um ``dict`` compatível
com JSON; contagens de trabalho físico (específicas do braço) ficam em ``result["physical"]``, fora do
conteúdo lógico, e não há tempos nem datas.
"""

from __future__ import annotations

import heapq
from dataclasses import asdict, dataclass
from typing import Any, Iterable, Mapping, Sequence

from ..graph_core import (
    ConflictError,
    Edge,
    Graph,
    InvalidInputError,
    Node,
    NotFoundError,
)

SCALE = 1000                 # força 1000 = intensidade 1.0 na escala do Graph Core
MAX_SEEDS = 5
MAX_DIRECT_TARGETS = 5
DEFAULT_SEED_STRENGTH = 1000

# Tabela de atenuação (% mantido por salto): relação -> (origem→destino, destino→origem).
# None = nunca percorre nessa direção. Reversos de depends_on/provides_context_to NÃO são implícitos.
ATTENUATION: Mapping[str, tuple[int | None, int | None]] = {
    "belongs_to": (50, 75),
    "depends_on": (85, None),
    "provides_context_to": (None, 80),
}
FORWARD, REVERSE = "forward", "reverse"

# Limites de configuração aceitos (contrato): (mín, máx).
CONFIG_BOUNDS = {
    "max_depth": (0, 4), "min_strength": (1, 1000), "max_expansions": (1, 128),
    "max_edge_evaluations": (1, 512), "top_k": (1, 5),
}


@dataclass(frozen=True, slots=True)
class Config:
    """Operação padrão congelada. Valores fora de ``CONFIG_BOUNDS`` ou não-inteiros são recusados."""

    max_depth: int = 3
    min_strength: int = 200        # inclusivo
    max_expansions: int = 32
    max_edge_evaluations: int = 128
    top_k: int = 5

    def __post_init__(self) -> None:
        for name, (lo, hi) in CONFIG_BOUNDS.items():
            value = getattr(self, name)
            if type(value) is not int:  # bool e float recusados
                raise InvalidInputError(f"{name} deve ser int, recebido {type(value).__name__}")
            if not lo <= value <= hi:
                raise InvalidInputError(f"{name} fora de [{lo}, {hi}]: {value}")


DEFAULT_CONFIG = Config()
ONE_HOP_CONFIG = Config(max_depth=1)  # braço "one-hop selector": mesma política, no máximo 1 salto


# --- Adjacência: dois modos de obter as arestas incidentes de um nó --------------------------------


def _canonical(edges_out: Iterable[Edge], edges_in: Iterable[Edge]) -> list[tuple[Edge, str]]:
    """Ordem canônica: saídas por (tipo, destino) e depois entradas por (tipo, origem), com a direção."""
    out = sorted(edges_out, key=lambda e: (e.relation_type, e.target_id))
    inc = sorted(edges_in, key=lambda e: (e.relation_type, e.source_id))
    seen: set[tuple[str, str, str]] = set()
    result: list[tuple[Edge, str]] = []
    for edge, direction in [(e, FORWARD) for e in out] + [(e, REVERSE) for e in inc]:
        if edge.key not in seen:  # a mesma aresta incidente não é avaliada duas vezes numa expansão
            seen.add(edge.key)
            result.append((edge, direction))
    return result


class GraphAdjacency:
    """Adjacência pela API pública do Graph Core (índices de A). Materializa todas as arestas do nó."""

    name = "graph"

    def __init__(self, graph: Graph) -> None:
        self._graph = graph

    def node(self, node_id: str) -> Node:
        return self._graph.get_node(node_id)

    def incident(self, node_id: str) -> tuple[list[tuple[Edge, str]], dict[str, int]]:
        out, inc = self._graph.outgoing(node_id), self._graph.incoming(node_id)
        return _canonical(out, inc), {"materialized": len(out) + len(inc), "scanned_edges": 0}


class FlatAdjacency:
    """Mesma política sobre uma lista plana de arestas: cada consulta varre a lista inteira (sem índices)."""

    name = "flat"

    def __init__(self, graph: Graph | None = None, edges: Sequence[Edge] | None = None, *,
                 nodes: Iterable[Node] | None = None) -> None:
        """De um grafo (``graph``) ou de partes soltas (``nodes`` + ``edges``), sem nenhum índice."""
        if graph is not None:
            node_iter, edge_iter = graph.nodes(), (graph.edges() if edges is None else edges)
        else:
            node_iter, edge_iter = (nodes or ()), (edges or ())
        self._nodes = {n.node_id: n for n in node_iter}
        self._edges = tuple(edge_iter)

    @property
    def edge_count(self) -> int:
        return len(self._edges)

    def node(self, node_id: str) -> Node:
        node = self._nodes.get(node_id)
        if node is None:
            raise NotFoundError(f"nó inexistente: {node_id!r}")
        return node

    def incident(self, node_id: str) -> tuple[list[tuple[Edge, str]], dict[str, int]]:
        out: list[Edge] = []
        inc: list[Edge] = []
        for e in self._edges:  # UMA passagem coleta saídas e entradas: scanned_edges = len(lista), por expansão
            if e.source_id == node_id:
                out.append(e)
            if e.target_id == node_id:
                inc.append(e)
        return _canonical(out, inc), {"materialized": len(out) + len(inc), "scanned_edges": len(self._edges)}


# --- Validação ---------------------------------------------------------------------------------------


def _check_str_id(value: object, what: str) -> str:
    if type(value) is not str:
        raise InvalidInputError(f"{what} deve ser str, recebido {type(value).__name__}")
    return value


def _check_activity(graph: Graph, activity_id: object) -> str:
    _check_str_id(activity_id, "activity_id")
    graph.activations(activity_id)  # valida o ID pelas regras de A (somente leitura)
    return activity_id  # type: ignore[return-value]


def _is_eligible(node: Node) -> bool:
    return node.kind == "capability" and node.resource_ref is not None


def _parse_seeds(adj: Any, seeds: object) -> list[tuple[str, int]]:
    if isinstance(seeds, (str, bytes, Mapping)) or not isinstance(seeds, Sequence):
        raise InvalidInputError("seeds deve ser uma lista de IDs ou de pares (id, força)")
    if len(seeds) > MAX_SEEDS:
        raise InvalidInputError(f"no máximo {MAX_SEEDS} sementes (recebidas {len(seeds)})")
    parsed: list[tuple[str, int]] = []
    seen: set[str] = set()
    for item in seeds:
        if type(item) is str:
            node_id, strength = item, DEFAULT_SEED_STRENGTH
        elif isinstance(item, Sequence) and not isinstance(item, (str, bytes)) and len(item) == 2:
            node_id, strength = item
        elif isinstance(item, Mapping) and set(item) <= {"node_id", "strength"} and "node_id" in item:
            node_id, strength = item["node_id"], item.get("strength", DEFAULT_SEED_STRENGTH)
        else:
            raise InvalidInputError("semente deve ser um ID, um par (id, força) ou {node_id, strength}")
        _check_str_id(node_id, "ID de semente")
        if type(strength) is not int or not 1 <= strength <= SCALE:
            raise InvalidInputError(f"força de semente deve ser int em [1, {SCALE}]: {strength!r}")
        if node_id in seen:
            raise InvalidInputError(f"semente duplicada: {node_id}")
        seen.add(node_id)
        adj.node(node_id)  # NotFoundError se inexistente
        parsed.append((node_id, strength))
    return parsed


# --- Resultado ---------------------------------------------------------------------------------------


def _node_view(node: Node, strength: int, depth: int, trace: dict) -> dict[str, Any]:
    return {"node_id": node.node_id, "kind": node.kind, "strength": strength, "intensity": strength / SCALE,
            "depth": depth, "eligible": _is_eligible(node), "trace": trace}


def _finish(activity_id: str, mode: str, cfg: Config, seeds: list[tuple[str, int]], views: list[dict],
            counts: dict, pruning: dict, termination: str, partial: bool, physical: dict) -> dict[str, Any]:
    activated = sorted(views, key=lambda v: (-v["strength"], v["node_id"]))
    eligible = [v for v in activated if v["eligible"]]
    # K só limita a DESCOBERTA; no caminho direto todo alvo conhecido e válido é devolvido (no máx. MAX_DIRECT_TARGETS).
    limit = MAX_DIRECT_TARGETS if mode == "direct" else cfg.top_k
    candidates = [{"rank": i + 1, "node_id": v["node_id"], "strength": v["strength"], "intensity": v["intensity"],
                   "resource_ref": str(v["resource_ref"])} for i, v in enumerate(eligible[:limit])]
    for v in activated:
        v.pop("resource_ref", None)
    return {
        "activity_id": activity_id, "mode": mode, "config": asdict(cfg),
        "seeds": [{"node_id": n, "strength": s} for n, s in seeds],
        "activated": activated, "candidates": candidates, "eligible_reached": len(eligible),
        "counts": counts, "pruning": pruning, "termination": termination,
        "partial": partial, "unresolved": not eligible, "physical": physical,
    }


def _empty_counts() -> dict[str, int]:
    return {"visited_states": 0, "expanded_states": 0, "evaluated_edges": 0, "materialized_edges": 0}


def _empty_pruning() -> dict[str, int]:
    return {"threshold": 0, "direction": 0, "hop_limit": 0, "dominated_or_stale": 0}


# --- Caminho direto ------------------------------------------------------------------------------------


def select_known(graph: Graph, activity_id: str, known: object, config: Config | None = None,
                 adjacency: Any = None) -> dict[str, Any]:
    """Alvos conhecidos pelo chamador: valida e devolve direto. Sem travessia, sem vizinhos, sem fallback."""
    adj = adjacency or GraphAdjacency(graph)
    cfg = _check_config(config)
    _check_activity(graph, activity_id)
    if isinstance(known, (str, bytes, Mapping)) or not isinstance(known, Sequence):
        raise InvalidInputError("known deve ser uma lista de IDs")
    if len(known) > MAX_DIRECT_TARGETS:
        raise InvalidInputError(f"no máximo {MAX_DIRECT_TARGETS} alvos conhecidos (recebidos {len(known)}); nada é descartado")
    seen: set[str] = set()
    nodes: list[Node] = []
    for node_id in known:
        _check_str_id(node_id, "ID de alvo")
        if node_id in seen:
            raise InvalidInputError(f"alvo duplicado: {node_id}")
        seen.add(node_id)
        node = adj.node(node_id)
        if not _is_eligible(node):
            raise InvalidInputError(f"alvo não elegível (precisa ser capability com resource_ref): {node_id}")
        nodes.append(node)
    views = []
    for node in nodes:
        v = _node_view(node, SCALE, 0, {"seed": node.node_id, "steps": []})
        v["resource_ref"] = node.resource_ref
        views.append(v)
    pairs = [(n.node_id, SCALE) for n in nodes]
    termination = "direct_lookup" if nodes else "empty_input"
    return _finish(activity_id, "direct", cfg, pairs, views, _empty_counts(), _empty_pruning(), termination, False,
                   {"adjacency": adj.name, "scanned_edges": 0})


def _check_config(config: object) -> Config:
    if config is None:
        return DEFAULT_CONFIG
    if type(config) is not Config:
        raise InvalidInputError("config deve ser um Config")
    Config(**asdict(config))  # revalida (um Config construído por caminhos exóticos não passa sem checagem)
    return config


# --- Propagação ------------------------------------------------------------------------------------------


def discover(graph: Graph, activity_id: str, seeds: object, config: Config | None = None,
             adjacency: Any = None) -> dict[str, Any]:
    """Propagação limitada a partir de sementes explícitas. Somente leitura; determinista."""
    adj = adjacency or GraphAdjacency(graph)
    cfg = _check_config(config)
    _check_activity(graph, activity_id)
    parsed = _parse_seeds(adj, seeds)
    counts, pruning = _empty_counts(), _empty_pruning()
    physical = {"adjacency": adj.name, "scanned_edges": 0}
    if not parsed:
        return _finish(activity_id, "discovery", cfg, parsed, [], counts, pruning, "empty_input", False, physical)

    # best[(nó, profundidade)] = (força, chave da rota, rota); a fronteira é um heap com entradas possivelmente obsoletas.
    best: dict[tuple[str, int], tuple[int, tuple, list[dict]]] = {}
    heap: list[tuple[int, int, str, tuple]] = []

    def offer(node_id: str, depth: int, strength: int, route: list[dict]) -> None:
        key = tuple((s["edge"]["source"], s["edge"]["relation"], s["edge"]["target"], s["direction"]) for s in route)
        current = best.get((node_id, depth))
        if current is None or strength > current[0] or (strength == current[0] and key < current[1]):
            best[(node_id, depth)] = (strength, key, route)
            heapq.heappush(heap, (-strength, depth, node_id, key))

    for node_id, strength in parsed:
        if strength < cfg.min_strength:
            pruning["threshold"] += 1
        else:
            offer(node_id, 0, strength, [])

    reported: dict[str, dict] = {}
    min_depth_popped: dict[str, int] = {}
    halted: str | None = None
    while heap:
        neg, depth, node_id, key = heapq.heappop(heap)
        strength = -neg
        state = best.get((node_id, depth))
        if state is None or state[0] != strength or state[1] != key:
            pruning["dominated_or_stale"] += 1  # entrada obsoleta (melhor chegada já registrada)
            continue
        if min_depth_popped.get(node_id, depth + 1) <= depth:
            pruning["dominated_or_stale"] += 1  # estado inferior: já visitado com força ≥ e mais saltos restantes
            continue
        min_depth_popped[node_id] = depth
        counts["visited_states"] += 1
        route = state[2]
        node = adj.node(node_id)
        view = _node_view(node, strength, depth, {"seed": route[0]["from"] if route else node_id, "steps": route})
        view["resource_ref"] = node.resource_ref
        if node_id not in reported:  # a primeira retirada de um nó é a de maior força (depois menor profundidade/rota)
            reported[node_id] = view
        if halted is not None:
            continue  # orçamento esgotado: o restante da fronteira é pontuado, não expandido
        if depth >= cfg.max_depth:
            pruning["hop_limit"] += 1
            continue
        if counts["expanded_states"] >= cfg.max_expansions:
            halted = "expansion_budget"
            continue
        counts["expanded_states"] += 1
        incident, work = adj.incident(node_id)
        counts["materialized_edges"] += work["materialized"]
        physical["scanned_edges"] += work["scanned_edges"]
        for edge, direction in incident:
            if counts["evaluated_edges"] >= cfg.max_edge_evaluations:
                halted = "edge_budget"
                break
            counts["evaluated_edges"] += 1
            percent = ATTENUATION[edge.relation_type][0 if direction == FORWARD else 1]
            if percent is None:
                pruning["direction"] += 1
                continue
            new_strength = strength * percent // 100
            if new_strength < cfg.min_strength:
                pruning["threshold"] += 1
                continue
            other = edge.target_id if direction == FORWARD else edge.source_id
            step = {"from": node_id, "to": other, "direction": direction, "percent": percent,
                    "strength": new_strength,
                    "edge": {"source": edge.source_id, "relation": edge.relation_type, "target": edge.target_id,
                             "provenance": edge.provenance}}
            offer(other, depth + 1, new_strength, route + [step])

    views = list(reported.values())
    return _finish(activity_id, "discovery", cfg, parsed, views, counts, pruning, halted or "exhausted",
                   halted is not None, physical)


def select(graph: Graph, activity_id: str, *, known: object = None, seeds: object = None,
           config: Config | None = None, adjacency: Any = None) -> dict[str, Any]:
    """Exatamente um de ``known`` (caminho direto) ou ``seeds`` (descoberta). Nada é inferido."""
    if (known is None) == (seeds is None):
        raise InvalidInputError("informe exatamente um entre known e seeds")
    if known is not None:
        return select_known(graph, activity_id, known, config, adjacency)
    return discover(graph, activity_id, seeds, config, adjacency)


# --- Publicação explícita -----------------------------------------------------------------------------------


def _validate_publishable(graph: Graph, result: object) -> tuple[str, list[tuple[str, int]]]:
    """Valida o envelope por inteiro contra o grafo ATUAL; não confia em flags nem em elegibilidade declarada.

    Pressuposto documentado: a topologia e os ``resource_ref`` não mudam entre o cálculo e a publicação; se
    mudarem, a publicação é recusada (nó removido, não elegível ou referência diferente). Sem persistência,
    sem cadeia de confiança e sem autorização de execução: é só consistência estrutural.
    """
    if not isinstance(result, Mapping):
        raise InvalidInputError("resultado deve ser um mapeamento")
    activity_id = _check_activity(graph, result.get("activity_id"))
    mode = result.get("mode")
    if mode not in ("discovery", "direct"):
        raise InvalidInputError("resultado com modo inválido")
    if result.get("partial") is not False:
        raise InvalidInputError("resultado parcial (truncado por orçamento) não pode ser publicado")
    if result.get("unresolved") is not False:
        raise InvalidInputError("resultado sem candidato elegível não é publicado")
    if result.get("termination") != ("direct_lookup" if mode == "direct" else "exhausted"):
        raise InvalidInputError("término incompatível com um resultado completo")
    config = result.get("config")
    if not isinstance(config, Mapping) or set(config) != set(CONFIG_BOUNDS):
        raise InvalidInputError("config ausente ou malformada")
    cfg = Config(**dict(config))  # revalida tipos e limites
    activated = result.get("activated")
    if not isinstance(activated, Sequence) or isinstance(activated, (str, bytes)) or not activated:
        raise InvalidInputError("resultado sem nós ativados")
    records: dict[str, int] = {}
    eligible_now: list[tuple[int, str]] = []
    for item in activated:
        if not isinstance(item, Mapping):
            raise InvalidInputError("nó ativado malformado")
        node_id, strength, intensity = item.get("node_id"), item.get("strength"), item.get("intensity")
        _check_str_id(node_id, "node_id")
        if node_id in records:
            raise InvalidInputError(f"nó repetido no resultado: {node_id}")
        node = graph.get_node(node_id)  # NotFoundError: nó removido/inexistente
        if type(strength) is not int or not 1 <= strength <= SCALE:
            raise InvalidInputError(f"força inválida para {node_id}: {strength!r}")
        if type(intensity) is not float or intensity != strength / SCALE:  # bool/int nunca passam por float
            raise InvalidInputError(f"intensidade inválida ou inconsistente com a força para {node_id}")
        records[node_id] = strength
        if _is_eligible(node):
            eligible_now.append((strength, node_id))
    limit = MAX_DIRECT_TARGETS if mode == "direct" else cfg.top_k
    expected = [(nid, st) for st, nid in sorted(eligible_now, key=lambda x: (-x[0], x[1]))][:limit]
    candidates = result.get("candidates")
    if not isinstance(candidates, Sequence) or isinstance(candidates, (str, bytes)) or not candidates:
        raise InvalidInputError("resultado sem candidatos")
    got: list[tuple[str, int]] = []
    for rank, c in enumerate(candidates, start=1):
        if not isinstance(c, Mapping) or c.get("rank") != rank or type(c.get("rank")) is not int:
            raise InvalidInputError("candidato malformado ou fora de ordem")
        node_id, strength = c.get("node_id"), c.get("strength")
        node = graph.get_node(_check_str_id(node_id, "node_id do candidato"))
        if not _is_eligible(node):
            raise InvalidInputError(f"candidato não é mais elegível: {node_id}")
        if c.get("resource_ref") != str(node.resource_ref):
            raise InvalidInputError(f"referência do candidato mudou desde o cálculo: {node_id}")
        if records.get(node_id) != strength:
            raise InvalidInputError(f"candidato inconsistente com os ativados: {node_id}")
        got.append((node_id, strength))
    if got != expected:
        raise InvalidInputError("candidatos não correspondem aos ativados elegíveis (ranking ou K)")
    reached = result.get("eligible_reached")
    if type(reached) is not int or reached != len(eligible_now):
        raise InvalidInputError("eligible_reached inconsistente com os ativados")
    if mode == "direct" and any(v != SCALE for v in records.values()):
        raise InvalidInputError("resultado direto deve ter força 1000 em todos os alvos")
    if graph.activations(activity_id):
        raise ConflictError(f"a atividade {activity_id} já tem registros; publique numa atividade nova")
    return activity_id, list(records.items())


def publish(graph: Graph, result: object) -> dict[str, Any]:
    """Publica o campo de ativação proposto numa atividade NOVA, usando só ``set_activation`` de A.

    Valida estrutura, candidatos, forças, elegibilidade atual e flags (``_validate_publishable``) ANTES de
    escrever. Recusa resultado parcial, sem candidato ou forjado, e atividade com registros existentes. Se uma
    escrita falhar, a atividade (nova) é limpa por inteiro. Outras atividades e a topologia nunca são tocadas.
    """
    activity_id, records = _validate_publishable(graph, result)
    try:
        for node_id, strength in records:
            graph.set_activation(activity_id, node_id, strength / SCALE)
    except Exception:
        graph.clear_activity(activity_id)  # atividade era nova: limpar por inteiro desfaz a publicação parcial
        raise
    return {"activity_id": activity_id, "published": len(records)}
