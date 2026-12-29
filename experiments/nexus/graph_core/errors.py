"""Erros do Graph Core. Toda falha é explícita; nenhuma devolve um valor inventado."""


class GraphError(Exception):
    """Base de todos os erros do Graph Core."""


class InvalidInputError(GraphError, ValueError):
    """Argumento malformado, fora dos limites ou de tipo errado."""


class DuplicateError(GraphError):
    """Nó ou aresta já existe."""


class NotFoundError(GraphError, LookupError):
    """Nó, aresta ou endpoint inexistente."""


class ConflictError(GraphError):
    """Operação recusada por deixar o grafo inconsistente (ex.: remover nó conectado)."""
