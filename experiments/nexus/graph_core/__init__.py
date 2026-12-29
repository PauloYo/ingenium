"""Nexus N0.4-A — Graph Core (experimento isolado, só biblioteca padrão)."""

from .errors import (
    ConflictError,
    DuplicateError,
    GraphError,
    InvalidInputError,
    NotFoundError,
)
from .graph import (
    DEFAULT_KINDS,
    LIMITS,
    PROVENANCES,
    RELATION_TYPES,
    UNSET,
    Edge,
    Graph,
    Node,
    ResourceRef,
)

__all__ = [
    "ConflictError", "DuplicateError", "GraphError", "InvalidInputError", "NotFoundError",
    "DEFAULT_KINDS", "LIMITS", "PROVENANCES", "RELATION_TYPES", "UNSET",
    "Edge", "Graph", "Node", "ResourceRef",
]
