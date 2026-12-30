"""Nexus N0.4-C — Selective Activation (experimento isolado, só biblioteca padrão).

Contrato: docs/NEXUS-N0-C-SELECTIVE-ACTIVATION.md. Usa somente a API pública do Graph Core (A);
a gestão (B) é usada só no laboratório/testes.

Este ``__init__`` é propositalmente vazio de importações (mesma razão de B): o pytest coleta
diretórios com ``__init__.py`` como pacote e as importações relativas ao Graph Core falhariam.
Use ``experiments.nexus.selective_activation.activation`` e demais módulos.
"""
