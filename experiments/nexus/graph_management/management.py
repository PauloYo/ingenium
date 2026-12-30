"""Interface de gestão do Graph Core (Nexus N0.4-B).

Aceita dados estruturados e devolve resultados serializáveis (somente tipos JSON simples);
não depende de terminal. O Graph Core continua sendo a única autoridade sobre invariantes:
esta camada só valida a *forma* dos argumentos (campos, tipos JSON) e traduz erros.

Envelope de resultado (um objeto JSON por comando):

* sucesso: ``{"ok": true, "command": <nome>, "result": <dados>}``
* erro:    ``{"ok": false, "command": <nome|null>, "error": {"code": <código>, "message": <texto>}}``

Nada aqui lê arquivos, resolve ``resource_ref``, executa texto ou acessa rede.
"""

from __future__ import annotations

import json
import math
from typing import Any, Callable

from ..graph_core import (
    UNSET,
    ConflictError,
    DuplicateError,
    Edge,
    Graph,
    GraphError,
    InvalidInputError,
    Node,
    NotFoundError,
)

MAX_LINE_CHARS = 65536

# Códigos de erro estáveis. "invalid_input", "duplicate", "not_found" e "conflict" preservam
# o significado dos erros do Graph Core (A); os demais nascem na camada de gestão.
ERROR_CODES = {
    "empty_line": "linha vazia ou só com espaços (o CLI as ignora; na API é um erro explícito)",
    "bad_encoding": "a linha não é UTF-8 válido",
    "line_too_long": f"a linha excede {MAX_LINE_CHARS} caracteres",
    "unknown_command": "nome de comando desconhecido",
    "bad_json": "argumentos não são JSON válido (objeto único, sem chaves duplicadas nem NaN/Infinity)",
    "invalid_arguments": "campos ausentes, extras ou de tipo JSON errado",
    "invalid_input": "valor recusado pelo Graph Core (limites, vocabulário, tipo)",
    "duplicate": "o nó ou a aresta já existe",
    "not_found": "nó, aresta ou atividade inexistente",
    "conflict": "operação recusada por deixar o grafo inconsistente",
}

_ERROR_FOR = (
    (InvalidInputError, "invalid_input"),
    (DuplicateError, "duplicate"),
    (NotFoundError, "not_found"),
    (ConflictError, "conflict"),
)


class ArgumentError(Exception):
    """Erro de forma dos argumentos (campo ausente/extra/tipo JSON errado)."""

    code = "invalid_arguments"


# --- leitura estrita de JSON -------------------------------------------------


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"chave duplicada: {key!r}")
        out[key] = value
    return out


def _reject_constant(name: str) -> Any:
    raise ValueError(f"constante não finita recusada: {name}")


def _check_finite(value: Any) -> None:
    # 1e999 vira inf no parser padrão; recusado aqui (profundidade já limitada pelo parser).
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("número não finito")
    if isinstance(value, dict):
        for item in value.values():
            _check_finite(item)
    elif isinstance(value, list):
        for item in value:
            _check_finite(item)


def parse_line(line: str) -> tuple[str, str]:
    """Separa o nome do comando do texto de argumentos (sem interpretar nada).

    Pré-condição: a linha não é vazia (``execute_line`` trata linhas vazias antes de chamar).
    """
    parts = line.strip().split(None, 1)
    if not parts:
        raise ValueError("linha vazia")
    return parts[0], (parts[1] if len(parts) > 1 else "")


def _parse_args(text: str) -> dict[str, Any]:
    if not text.strip():
        return {}
    try:
        value = json.loads(
            text, object_pairs_hook=_no_duplicates, parse_constant=_reject_constant
        )
        _check_finite(value)
    except (ValueError, RecursionError) as exc:  # JSONDecodeError é ValueError
        raise _BadJson(str(exc)) from None
    if not isinstance(value, dict):
        raise _BadJson("os argumentos devem ser um único objeto JSON")
    return value


class _BadJson(Exception):
    code = "bad_json"


# --- validação de forma ------------------------------------------------------


def _str(v: Any) -> bool:
    return type(v) is str


def _meta(v: Any) -> bool:
    return type(v) is dict


def _ref(v: Any) -> bool:
    return v is None or type(v) is dict


def _number(v: Any) -> bool:
    return type(v) in (int, float)  # bool recusado de propósito


def _coerce_ref(value: Any) -> Any:
    """{"namespace","key"} (ou null) -> tupla para o núcleo; o núcleo valida o conteúdo."""
    if value is None:
        return None
    if set(value) != {"namespace", "key"}:
        raise ArgumentError("resource_ref deve ser null ou {\"namespace\": str, \"key\": str}")
    return (value["namespace"], value["key"])


def _dict_to_ref(ref: Any) -> dict[str, str] | None:
    return None if ref is None else {"namespace": ref.namespace, "key": ref.key}


# --- conversão para JSON simples (cópias; nunca objetos vivos) -----------------


def node_dict(node: Node) -> dict[str, Any]:
    return {
        "node_id": node.node_id,
        "kind": node.kind,
        "label": node.label,
        "description": node.description,
        "metadata": {k: node.metadata[k] for k in sorted(node.metadata)},
        "resource_ref": _dict_to_ref(node.resource_ref),
    }


def edge_dict(edge: Edge) -> dict[str, str]:
    return {
        "source_id": edge.source_id,
        "target_id": edge.target_id,
        "relation_type": edge.relation_type,
        "provenance": edge.provenance,
    }


# --- comandos ----------------------------------------------------------------

# nome -> (obrigatórios {campo: validador de forma}, opcionais {...}, exemplo, resumo)
_SPECS: dict[str, tuple[dict[str, Callable], dict[str, Callable], str, str]] = {}
_HANDLERS: dict[str, Callable[["Management", dict[str, Any]], Any]] = {}


def command(name: str, required: dict, optional: dict, example: str, summary: str):
    def register(fn):
        _SPECS[name] = (required, optional, example, summary)
        _HANDLERS[name] = fn
        return fn

    return register


class Management:
    """Opera sobre UM grafo vivo (o do processo). Não guarda estado além dele."""

    def __init__(self, graph: Graph) -> None:
        self._graph = graph
        self.exit_requested = False

    # -- execução ----------------------------------------------------------------

    def execute_line(self, line: str) -> dict[str, Any]:
        """Executa uma linha ``nome {json}``. Nunca levanta; devolve sempre um envelope."""
        if not isinstance(line, str):
            return self.error_envelope(None, "invalid_arguments", "a linha deve ser str")
        if len(line) > MAX_LINE_CHARS:
            return self.error_envelope(None, "line_too_long", f"máximo de {MAX_LINE_CHARS} caracteres")
        if not line.strip():
            return self.error_envelope(None, "empty_line", "linha vazia")
        name, text = parse_line(line)
        if name not in _SPECS:
            return self.error_envelope(None, "unknown_command", f"comando desconhecido: {name[:64]!r} (use help)")
        try:
            args = _parse_args(text)
        except _BadJson as exc:
            return self.error_envelope(name, "bad_json", str(exc))
        return self.execute(name, args)

    def execute(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        """Executa um comando já estruturado. Nunca levanta; o grafo só muda em sucesso."""
        if not isinstance(name, str) or name not in _SPECS:
            return self.error_envelope(None, "unknown_command", f"comando desconhecido: {str(name)[:64]!r}")
        args = {} if args is None else args
        try:
            if not isinstance(args, dict):
                raise ArgumentError("os argumentos devem ser um objeto")
            self._validate_shape(name, args)
            result = _HANDLERS[name](self, args)
        except ArgumentError as exc:
            return self.error_envelope(name, "invalid_arguments", str(exc))
        except GraphError as exc:
            for cls, code in _ERROR_FOR:
                if isinstance(exc, cls):
                    return self.error_envelope(name, code, str(exc))
            return self.error_envelope(name, "invalid_input", str(exc))
        return {"ok": True, "command": name, "result": result}

    @staticmethod
    def error_envelope(command: str | None, code: str, message: str) -> dict[str, Any]:
        return {"ok": False, "command": command, "error": {"code": code, "message": message}}

    @staticmethod
    def _validate_shape(name: str, args: dict[str, Any]) -> None:
        required, optional, _, _ = _SPECS[name]
        if not all(type(key) is str for key in args):
            raise ArgumentError("as chaves dos argumentos devem ser str")
        extra = sorted(set(args) - set(required) - set(optional))
        if extra:
            raise ArgumentError(f"campos desconhecidos: {extra}")
        missing = sorted(set(required) - set(args))
        if missing:
            raise ArgumentError(f"campos obrigatórios ausentes: {missing}")
        for key, value in args.items():
            check = required.get(key) or optional[key]
            if not check(value):
                raise ArgumentError(f"campo {key!r} com tipo JSON inválido: {type(value).__name__}")
        if name == "node.update" and not args.keys() - {"node_id"}:
            raise ArgumentError("atualização vazia: informe label, description, metadata ou resource_ref")

    # -- comandos ----------------------------------------------------------------

    @command("help", {}, {}, "", "Lista os comandos com exemplos de argumentos")
    def _help(self, args):
        return {"commands": [
            {"name": n, "example": (n + " " + ex) if ex else n, "summary": s}
            for n, (_, _, ex, s) in _SPECS.items()
        ], "error_codes": dict(ERROR_CODES)}

    @command("exit", {}, {}, "", "Encerra o processo (EOF também encerra)")
    def _exit(self, args):
        self.exit_requested = True
        return {"exiting": True}

    @command("node.add", {"node_id": _str, "kind": _str, "label": _str},
             {"description": _str, "metadata": _meta, "resource_ref": _ref},
             '{"node_id":"cap:git","kind":"capability","label":"Git","resource_ref":{"namespace":"capability","key":"consultar_git"}}',
             "Adiciona um nó")
    def _node_add(self, args):
        node = self._graph.add_node(
            args["node_id"], args["kind"], args["label"],
            description=args.get("description", ""), metadata=args.get("metadata"),
            resource_ref=_coerce_ref(args.get("resource_ref")),
        )
        return {"node": node_dict(node)}

    @command("node.show", {"node_id": _str}, {}, '{"node_id":"cap:git"}', "Mostra um nó")
    def _node_show(self, args):
        return {"node": node_dict(self._graph.get_node(args["node_id"]))}

    @command("node.list", {}, {"kind": _str}, '{"kind":"capability"}', "Lista nós por id (filtro opcional por kind)")
    def _node_list(self, args):
        nodes = [node_dict(n) for n in self._graph.nodes(args.get("kind"))]
        return {"count": len(nodes), "nodes": nodes}

    @command("node.update", {"node_id": _str},
             {"label": _str, "description": _str, "metadata": _meta, "resource_ref": _ref},
             '{"node_id":"cap:git","label":"Git (leitura)","metadata":{}}',
             "Atualização parcial; node_id e kind são imutáveis")
    def _node_update(self, args):
        patch = {k: UNSET for k in ("label", "description", "metadata", "resource_ref")}
        for key in patch:
            if key in args:
                patch[key] = _coerce_ref(args[key]) if key == "resource_ref" else args[key]
        node = self._graph.update_node(args["node_id"], **patch)
        return {"node": node_dict(node)}

    @command("node.remove", {"node_id": _str}, {}, '{"node_id":"cap:git"}',
             "Remove nó isolado e sem ativação (sem cascata)")
    def _node_remove(self, args):
        self._graph.remove_node(args["node_id"])
        return {"removed": args["node_id"]}

    @command("edge.add", {"source_id": _str, "target_id": _str, "relation_type": _str},
             {"provenance": _str},
             '{"source_id":"cap:git","target_id":"domain:dev","relation_type":"belongs_to"}',
             "Adiciona aresta tipada (provenance padrão: declared)")
    def _edge_add(self, args):
        edge = self._graph.add_edge(
            args["source_id"], args["target_id"], args["relation_type"], args.get("provenance", "declared"))
        return {"edge": edge_dict(edge)}

    @command("edge.show", {"source_id": _str, "target_id": _str, "relation_type": _str}, {},
             '{"source_id":"cap:git","target_id":"domain:dev","relation_type":"belongs_to"}', "Mostra uma aresta")
    def _edge_show(self, args):
        return {"edge": edge_dict(self._graph.get_edge(
            args["source_id"], args["relation_type"], args["target_id"]))}

    @command("edge.remove", {"source_id": _str, "target_id": _str, "relation_type": _str}, {},
             '{"source_id":"cap:git","target_id":"domain:dev","relation_type":"belongs_to"}',
             "Remove uma aresta (os nós permanecem)")
    def _edge_remove(self, args):
        self._graph.remove_edge(args["source_id"], args["relation_type"], args["target_id"])
        return {"removed": {k: args[k] for k in ("source_id", "target_id", "relation_type")}}

    @command("edge.list", {}, {}, "", "Lista todas as arestas em ordem determinista")
    def _edge_list(self, args):
        edges = [edge_dict(e) for e in self._graph.edges()]
        return {"count": len(edges), "edges": edges}

    @command("node.neighbors", {"node_id": _str, "direction": _str}, {"relation_type": _str},
             '{"node_id":"cap:git","direction":"outgoing"}',
             "Arestas incidentes de um salto (incoming/outgoing); sem busca recursiva")
    def _node_neighbors(self, args):
        direction = args["direction"]
        if direction not in ("incoming", "outgoing"):
            raise InvalidInputError(f"direction deve ser 'incoming' ou 'outgoing', recebido {direction!r}")
        fetch = self._graph.outgoing if direction == "outgoing" else self._graph.incoming
        edges = [edge_dict(e) for e in fetch(args["node_id"], args.get("relation_type"))]
        return {"node_id": args["node_id"], "direction": direction, "count": len(edges), "edges": edges}

    def _activation_view(self, activity_id: str, node_id: str) -> dict[str, Any]:
        intensity = self._graph.get_activation(activity_id, node_id)
        return {"activity_id": activity_id, "node_id": node_id, "intensity": intensity,
                "active": self._graph.is_active(activity_id, node_id)}

    @command("activation.set", {"activity_id": _str, "node_id": _str, "intensity": _number}, {},
             '{"activity_id":"demo","node_id":"cap:git","intensity":0.7}',
             "Define intensidade em [0,1] numa atividade (0 limpa); nada se propaga")
    def _activation_set(self, args):
        self._graph.set_activation(args["activity_id"], args["node_id"], args["intensity"])
        return self._activation_view(args["activity_id"], args["node_id"])

    @command("activation.show", {"activity_id": _str, "node_id": _str}, {},
             '{"activity_id":"demo","node_id":"cap:git"}', "Mostra intensidade e estado ativo derivado")
    def _activation_show(self, args):
        return self._activation_view(args["activity_id"], args["node_id"])

    @command("activation.clear", {"activity_id": _str, "node_id": _str}, {},
             '{"activity_id":"demo","node_id":"cap:git"}', "Zera o nó na atividade (idempotente)")
    def _activation_clear(self, args):
        self._graph.clear_activation(args["activity_id"], args["node_id"])
        return self._activation_view(args["activity_id"], args["node_id"])

    @command("activation.list", {"activity_id": _str}, {}, '{"activity_id":"demo"}',
             "Lista registros não nulos da atividade")
    def _activation_list(self, args):
        records = [{"node_id": n, "intensity": i} for n, i in self._graph.activations(args["activity_id"])]
        return {"activity_id": args["activity_id"], "count": len(records), "records": records}

    @command("activity.list", {}, {}, "", "Lista atividades com registros")
    def _activity_list(self, args):
        activities = [{"activity_id": a, "records": len(self._graph.activations(a))}
                      for a in self._graph.activities()]
        return {"count": len(activities), "activities": activities}

    @command("activity.clear", {"activity_id": _str}, {}, '{"activity_id":"demo"}',
             "Remove todo o estado de uma atividade")
    def _activity_clear(self, args):
        return {"activity_id": args["activity_id"],
                "removed_records": self._graph.clear_activity(args["activity_id"])}

    @command("graph.summary", {}, {}, "", "Contagens: nós, arestas, atividades e registros não nulos")
    def _graph_summary(self, args):
        g = self._graph
        return {"nodes": len(g), "edges": g.edge_count, "activities": len(g.activities()),
                "activation_records": sum(len(g.activations(a)) for a in g.activities())}

    @command("graph.snapshot", {}, {}, "",
             "Estado completo serializável (O(n+e+k) mais ordenação); sem persistência nem importação")
    def _graph_snapshot(self, args):
        g = self._graph
        return {
            "nodes": [node_dict(n) for n in g.nodes()],
            "edges": [edge_dict(e) for e in g.edges()],
            "activities": [
                {"activity_id": a,
                 "records": [{"node_id": n, "intensity": i} for n, i in g.activations(a)]}
                for a in g.activities()
            ],
        }


COMMANDS = tuple(_SPECS)
