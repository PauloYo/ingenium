"""Nexus N0.4-B — Graph Management (interface de gestão experimental, só biblioteca padrão).

Importa apenas o Graph Core isolado (N0.4-A). Contrato: docs/NEXUS-N0-B-GRAPH-MANAGEMENT.md.

Este ``__init__`` é propositalmente vazio de importações: o pytest coleta diretórios com
``__init__.py`` como pacote de nível superior e importações relativas ao Graph Core (``..graph_core``)
falhariam nesse modo. Use ``experiments.nexus.graph_management.management`` e ``.cli``.
"""
