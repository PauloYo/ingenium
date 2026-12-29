"""Grafo dirigido em memória, determinista e inspecionável (Nexus N0.4-A).

Três dimensões lógicas, não camadas físicas obrigatórias:

* estrutural: ``Node`` (id, kind, label, description, metadata) e ``Edge`` tipadas;
* funcional: ``ResourceRef`` opaca (namespace + key), nunca resolvida nem executada;
* dinâmica: intensidade de ativação por (activity_id, node_id), em [0, 1].

Contrato e critérios: docs/NEXUS-N0-A-GRAPH-CORE.md. Estas são escolhas do
experimento, não decisões finais de arquitetura.

Atomicidade: cada operação valida tudo antes de alterar qualquer estado; uma
operação inválida levanta exceção e deixa o grafo intacto.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .errors import ConflictError, DuplicateError, InvalidInputError, NotFoundError

# --- Vocabulários e limites (documentados no README) -------------------------

DEFAULT_KINDS: frozenset[str] = frozenset({"domain", "capability", "concept"})
RELATION_TYPES: frozenset[str] = frozenset({"belongs_to", "depends_on", "provides_context_to"})
PROVENANCES: frozenset[str] = frozenset({"declared", "fixture"})

LIMITS: Mapping[str, int] = MappingProxyType({
    "id_max_len": 64,
    "label_max_len": 80,
    "description_max_len": 200,
    "metadata_max_entries": 8,
    "metadata_key_max_len": 32,
    "metadata_value_max_len": 128,
    "ref_namespace_max_len": 32,
    "ref_key_max_len": 128,
})

# ID: começa com letra/dígito; depois letras, dígitos e _ . : -. Sem espaços, sem
# normalização, sensível a maiúsculas. `fullmatch` + `$` ancorado evita "\n" final.
_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:\-]*")
_NAMESPACE_RE = re.compile(r"[a-z][a-z0-9_]*")


def _is_str(value: object) -> bool:
    # Tipo exato: uma subclasse de str poderia sobrescrever __eq__/__hash__.
    return type(value) is str


def _check_id(value: object, what: str) -> str:
    if not _is_str(value):
        raise InvalidInputError(f"{what} deve ser str, recebido {type(value).__name__}")
    if not value or len(value) > LIMITS["id_max_len"] or _ID_RE.fullmatch(value) is None:
        raise InvalidInputError(
            f"{what} inválido: {value!r} (1..{LIMITS['id_max_len']} caracteres, "
            "começa com letra ou dígito; depois letras, dígitos, '_', '.', ':' ou '-')"
        )
    return value


def _check_text(value: object, what: str, max_len: int, allow_empty: bool) -> str:
    if not _is_str(value):
        raise InvalidInputError(f"{what} deve ser str, recebido {type(value).__name__}")
    if (not value and not allow_empty) or len(value) > max_len:
        raise InvalidInputError(f"{what} fora do limite (máx. {max_len} caracteres)")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise InvalidInputError(f"{what} contém caractere de controle")
    return value


# --- Valores imutáveis -------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ResourceRef:
    """Referência inerte a um recurso real: namespace + key. Não dá acesso a nada."""

    namespace: str
    key: str

    def __post_init__(self) -> None:
        if not _is_str(self.namespace) or not (
            0 < len(self.namespace) <= LIMITS["ref_namespace_max_len"]
            and _NAMESPACE_RE.fullmatch(self.namespace)
        ):
            raise InvalidInputError(f"namespace de referência inválido: {self.namespace!r}")
        # A key é opaca: aceita qualquer texto (limitado) porque nunca é interpretada.
        _check_text(self.key, "key de referência", LIMITS["ref_key_max_len"], allow_empty=False)

    def __str__(self) -> str:
        return f"{self.namespace}:{self.key}"


@dataclass(frozen=True, slots=True)
class Node:
    node_id: str
    kind: str
    label: str
    description: str
    metadata: Mapping[str, str]  # somente leitura (mappingproxy sobre cópia privada)
    resource_ref: ResourceRef | None


@dataclass(frozen=True, slots=True)
class Edge:
    source_id: str
    target_id: str
    relation_type: str
    provenance: str

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.source_id, self.relation_type, self.target_id)


def _copy_metadata(metadata: object) -> Mapping[str, str]:
    if metadata is None:
        return MappingProxyType({})
    if not isinstance(metadata, Mapping):
        raise InvalidInputError("metadata deve ser um mapeamento str -> str")
    if len(metadata) > LIMITS["metadata_max_entries"]:
        raise InvalidInputError(f"metadata excede {LIMITS['metadata_max_entries']} entradas")
    copy: dict[str, str] = {}
    for key, value in metadata.items():
        _check_text(key, "chave de metadata", LIMITS["metadata_key_max_len"], allow_empty=False)
        _check_text(value, "valor de metadata", LIMITS["metadata_value_max_len"], allow_empty=True)
        copy[key] = value
    return MappingProxyType(copy)


def _check_intensity(value: object) -> float:
    # bool é subclasse de int: recusado de forma explícita. Só int/float exatos.
    if type(value) is int:
        # Comparação inteira exata: evita converter para float (um int enorme, positivo ou
        # negativo, levantaria OverflowError em math.isfinite em vez de InvalidInputError).
        if not 0 <= value <= 1:
            raise InvalidInputError("intensidade fora de [0, 1]")
        return float(value)
    if type(value) is float:
        if not math.isfinite(value):
            raise InvalidInputError("intensidade deve ser finita")
        if not 0.0 <= value <= 1.0:
            raise InvalidInputError(f"intensidade fora de [0, 1]: {value}")
        return value
    raise InvalidInputError(f"intensidade deve ser int ou float, recebido {type(value).__name__}")


class _Unset:
    """Marcador de "campo não informado" em ``update_node`` (distinto de ``None``)."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "UNSET"


UNSET = _Unset()


# --- Grafo -------------------------------------------------------------------


class Graph:
    """Grafo dirigido em memória.

    Estruturas: ``_nodes`` (id -> Node), ``_out``/``_in`` (id -> {(tipo, outro_id): Edge})
    e ``_act`` (activity -> {node -> intensidade > 0}) com índice ``_act_by_node``
    (node -> {activities}) para recusar a remoção de nós em O(1).
    Enumerações são ordenadas (por id; por tipo e id nas arestas), logo deterministas.
    """

    def __init__(self, kinds: frozenset[str] | set[str] = DEFAULT_KINDS) -> None:
        checked = frozenset(_check_id(k, "kind") for k in kinds)
        if not checked:
            raise InvalidInputError("o vocabulário de kinds não pode ser vazio")
        self._kinds = checked
        self._nodes: dict[str, Node] = {}
        self._out: dict[str, dict[tuple[str, str], Edge]] = {}
        self._in: dict[str, dict[tuple[str, str], Edge]] = {}
        self._act: dict[str, dict[str, float]] = {}
        self._act_by_node: dict[str, set[str]] = {}

    # -- vocabulário ----------------------------------------------------------

    @property
    def kinds(self) -> frozenset[str]:
        return self._kinds

    # -- nós ------------------------------------------------------------------

    def add_node(
        self,
        node_id: str,
        kind: str,
        label: str,
        description: str = "",
        metadata: Mapping[str, str] | None = None,
        resource_ref: ResourceRef | tuple[str, str] | None = None,
    ) -> Node:
        """Adiciona um nó. O(1) amortizado (mais custo linear no tamanho dos campos)."""
        _check_id(node_id, "node_id")
        if not _is_str(kind) or kind not in self._kinds:
            raise InvalidInputError(f"kind desconhecido: {kind!r} (vocabulário: {sorted(self._kinds)})")
        _check_text(label, "label", LIMITS["label_max_len"], allow_empty=False)
        _check_text(description, "description", LIMITS["description_max_len"], allow_empty=True)
        meta = _copy_metadata(metadata)
        ref = self._coerce_ref(resource_ref)
        if node_id in self._nodes:
            raise DuplicateError(f"nó já existe: {node_id}")
        node = Node(node_id, kind, label, description, meta, ref)
        self._nodes[node_id] = node
        self._out[node_id] = {}
        self._in[node_id] = {}
        return node

    @staticmethod
    def _coerce_ref(ref: object) -> ResourceRef | None:
        if ref is None:
            return None
        if isinstance(ref, ResourceRef):
            # Revalida: um ResourceRef construído por caminhos exóticos não passa sem checagem.
            return ResourceRef(ref.namespace, ref.key)
        if type(ref) is tuple and len(ref) == 2:
            return ResourceRef(ref[0], ref[1])
        raise InvalidInputError("resource_ref deve ser ResourceRef, (namespace, key) ou None")

    def get_node(self, node_id: str) -> Node:
        """Devolve o nó ou levanta NotFoundError. O(1)."""
        node = self._nodes.get(node_id) if _is_str(node_id) else None
        if node is None:
            raise NotFoundError(f"nó inexistente: {node_id!r}")
        return node

    def update_node(
        self,
        node_id: str,
        *,
        label: str | _Unset = UNSET,
        description: str | _Unset = UNSET,
        metadata: Mapping[str, str] | None | _Unset = UNSET,
        resource_ref: ResourceRef | tuple[str, str] | None | _Unset = UNSET,
    ) -> Node:
        """Atualização parcial (N0.4-B). ``node_id`` e ``kind`` são imutáveis.

        Campos omitidos (``UNSET``) são preservados; ``metadata`` é substituído por inteiro
        (``{}`` ou ``None`` limpa) e ``resource_ref=None`` limpa a referência. Todos os valores
        são validados e copiados antes de trocar o ``Node`` imutável, logo a operação é atômica.
        Arestas, ativações e índices não são tocados. Patch vazio é recusado. O(1) + campos.
        """
        node = self.get_node(node_id)
        if label is UNSET and description is UNSET and metadata is UNSET and resource_ref is UNSET:
            raise InvalidInputError("atualização vazia: informe ao menos um campo")
        new_label = node.label if label is UNSET else _check_text(
            label, "label", LIMITS["label_max_len"], allow_empty=False)
        new_description = node.description if description is UNSET else _check_text(
            description, "description", LIMITS["description_max_len"], allow_empty=True)
        new_metadata = node.metadata if metadata is UNSET else _copy_metadata(metadata)
        new_ref = node.resource_ref if resource_ref is UNSET else self._coerce_ref(resource_ref)
        updated = Node(node.node_id, node.kind, new_label, new_description, new_metadata, new_ref)
        self._nodes[node.node_id] = updated
        return updated

    def has_node(self, node_id: str) -> bool:
        return _is_str(node_id) and node_id in self._nodes

    def nodes(self, kind: str | None = None) -> tuple[Node, ...]:
        """Todos os nós ordenados por id (opcionalmente de um kind). O(n log n)."""
        if kind is not None and (not _is_str(kind) or kind not in self._kinds):
            raise InvalidInputError(f"kind desconhecido: {kind!r}")
        return tuple(
            self._nodes[i] for i in sorted(self._nodes) if kind is None or self._nodes[i].kind == kind
        )

    def remove_node(self, node_id: str) -> None:
        """Remove um nó isolado e sem ativação. Nunca faz cascata. O(1)."""
        node = self.get_node(node_id)
        if self._out[node.node_id] or self._in[node.node_id]:
            raise ConflictError(f"nó {node_id} tem arestas incidentes; remova-as antes")
        if self._act_by_node.get(node.node_id):
            raise ConflictError(f"nó {node_id} tem ativação registrada; limpe-a antes")
        del self._nodes[node_id], self._out[node_id], self._in[node_id]

    def __len__(self) -> int:
        return len(self._nodes)

    # -- arestas --------------------------------------------------------------

    def add_edge(
        self, source_id: str, target_id: str, relation_type: str, provenance: str = "declared"
    ) -> Edge:
        """Adiciona uma aresta dirigida. Ciclos de tamanho >= 2 são permitidos. O(1)."""
        if not _is_str(relation_type) or relation_type not in RELATION_TYPES:
            raise InvalidInputError(
                f"relation_type desconhecido: {relation_type!r} (vocabulário: {sorted(RELATION_TYPES)})"
            )
        if not _is_str(provenance) or provenance not in PROVENANCES:
            raise InvalidInputError(f"provenance inválida: {provenance!r} (vocabulário: {sorted(PROVENANCES)})")
        self.get_node(source_id)
        self.get_node(target_id)
        if source_id == target_id:
            raise InvalidInputError(f"aresta para o próprio nó não é permitida: {source_id}")
        if (relation_type, target_id) in self._out[source_id]:
            raise DuplicateError(f"aresta já existe: {source_id} -{relation_type}-> {target_id}")
        edge = Edge(source_id, target_id, relation_type, provenance)
        self._out[source_id][(relation_type, target_id)] = edge
        self._in[target_id][(relation_type, source_id)] = edge
        return edge

    def get_edge(self, source_id: str, relation_type: str, target_id: str) -> Edge:
        edge = None
        if _is_str(source_id) and _is_str(relation_type) and _is_str(target_id) and source_id in self._out:
            edge = self._out[source_id].get((relation_type, target_id))
        if edge is None:
            raise NotFoundError(f"aresta inexistente: {source_id!r} -{relation_type!r}-> {target_id!r}")
        return edge

    def remove_edge(self, source_id: str, relation_type: str, target_id: str) -> None:
        """Remove uma aresta; os nós permanecem. O(1)."""
        edge = self.get_edge(source_id, relation_type, target_id)
        del self._out[edge.source_id][(edge.relation_type, edge.target_id)]
        del self._in[edge.target_id][(edge.relation_type, edge.source_id)]

    def outgoing(self, node_id: str, relation_type: str | None = None) -> tuple[Edge, ...]:
        """Arestas que saem do nó (um salto), ordenadas por (tipo, destino). O(d log d)."""
        self.get_node(node_id)
        return self._hop(self._out[node_id], relation_type)

    def incoming(self, node_id: str, relation_type: str | None = None) -> tuple[Edge, ...]:
        """Arestas que chegam ao nó (um salto), ordenadas por (tipo, origem). O(d log d)."""
        self.get_node(node_id)
        return self._hop(self._in[node_id], relation_type)

    @staticmethod
    def _hop(adjacency: dict[tuple[str, str], Edge], relation_type: str | None) -> tuple[Edge, ...]:
        if relation_type is not None and (not _is_str(relation_type) or relation_type not in RELATION_TYPES):
            raise InvalidInputError(f"relation_type desconhecido: {relation_type!r}")
        return tuple(
            adjacency[key] for key in sorted(adjacency) if relation_type is None or key[0] == relation_type
        )

    def edges(self) -> tuple[Edge, ...]:
        """Todas as arestas ordenadas por (origem, tipo, destino). O(e log e)."""
        return tuple(
            edge for node_id in sorted(self._out) for _, edge in sorted(self._out[node_id].items())
        )

    @property
    def edge_count(self) -> int:
        return sum(len(adj) for adj in self._out.values())

    # -- ativação por atividade ----------------------------------------------

    def set_activation(self, activity_id: str, node_id: str, intensity: float) -> None:
        """Define a intensidade (0..1) de um nó numa atividade. 0 equivale a limpar. O(1)."""
        _check_id(activity_id, "activity_id")
        self.get_node(node_id)
        value = _check_intensity(intensity)
        if value == 0.0:
            self._drop(activity_id, node_id)
            return
        self._act.setdefault(activity_id, {})[node_id] = value
        self._act_by_node.setdefault(node_id, set()).add(activity_id)

    def get_activation(self, activity_id: str, node_id: str) -> float:
        """Intensidade do nó na atividade; 0.0 se nada foi definido. O(1)."""
        _check_id(activity_id, "activity_id")
        self.get_node(node_id)
        return self._act.get(activity_id, {}).get(node_id, 0.0)

    def is_active(self, activity_id: str, node_id: str) -> bool:
        """Estado derivado: intensidade > 0. Nunca armazenado de forma independente."""
        return self.get_activation(activity_id, node_id) > 0.0

    def clear_activation(self, activity_id: str, node_id: str) -> None:
        """Zera o nó na atividade (idempotente). O(1)."""
        _check_id(activity_id, "activity_id")
        self.get_node(node_id)
        self._drop(activity_id, node_id)

    def clear_activity(self, activity_id: str) -> int:
        """Remove todo o estado de uma atividade; devolve quantos registros removeu. O(k)."""
        _check_id(activity_id, "activity_id")
        records = self._act.pop(activity_id, {})
        for node_id in records:
            owners = self._act_by_node[node_id]
            owners.discard(activity_id)
            if not owners:
                del self._act_by_node[node_id]
        return len(records)

    def activations(self, activity_id: str) -> tuple[tuple[str, float], ...]:
        """Registros (node_id, intensidade > 0) da atividade, ordenados por id. O(k log k)."""
        _check_id(activity_id, "activity_id")
        return tuple(sorted(self._act.get(activity_id, {}).items()))

    def activities(self) -> tuple[str, ...]:
        """Atividades com algum registro de ativação, ordenadas."""
        return tuple(sorted(self._act))

    def _drop(self, activity_id: str, node_id: str) -> None:
        records = self._act.get(activity_id)
        if not records or node_id not in records:
            return
        del records[node_id]
        if not records:  # limpeza: atividade sem registros deixa de existir
            del self._act[activity_id]
        owners = self._act_by_node[node_id]
        owners.discard(activity_id)
        if not owners:
            del self._act_by_node[node_id]
