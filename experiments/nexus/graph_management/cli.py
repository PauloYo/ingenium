"""Adaptador de linha de comando (REPL experimental), sem dependência de terminal.

Uma linha de entrada = um comando; uma linha de saída = um envelope JSON. Entrada por pipe,
arquivo redirecionado ou digitação usam o mesmo caminho. Sem prompt, sem cores, sem TTY.

Códigos de saída: 0 = todos os comandos tiveram sucesso (ou nenhum foi dado);
1 = ao menos um comando devolveu erro (o processamento continuou); 2 = uso incorreto da linha
de comando do próprio programa (argparse).
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import IO, Iterable

from ..graph_core import Graph
from ..graph_core.fixture import build_catalog_graph
from .management import Management


def _emit(out, envelope: dict) -> None:
    # ensure_ascii: a saída é ASCII puro, igual em Windows (cp1252) e Linux (UTF-8).
    out.write(json.dumps(envelope, ensure_ascii=True, separators=(",", ":")) + "\n")
    out.flush()


def run(lines: Iterable[str | bytes], out: IO[str], fixture: bool = False) -> int:
    """Processa linhas até EOF ou ``exit``. Devolve o código de saída documentado."""
    mgmt = Management(build_catalog_graph() if fixture else Graph())
    failed = False
    first = True
    for raw in lines:
        if isinstance(raw, bytes):
            try:
                line = raw.decode("utf-8")
            except UnicodeDecodeError:
                envelope = Management.error_envelope(None, "bad_encoding", "a linha não é UTF-8 válido")
                _emit(out, envelope)
                failed, first = True, False
                continue
        else:
            line = raw
        if first:
            line = line.lstrip("\ufeff")  # BOM que alguns terminais Windows inserem no pipe
            first = False
        line = line.rstrip("\r\n")
        if not line.strip():
            continue
        envelope = mgmt.execute_line(line)
        _emit(out, envelope)
        failed = failed or not envelope["ok"]
        if mgmt.exit_requested:
            break
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m experiments.nexus.graph_management",
        description="Laboratório do Graph Management (Nexus N0.4-B). Lê comandos da entrada padrão.",
    )
    parser.add_argument("--fixture", action="store_true",
                        help="carrega a fixture sintética da Entrega A (4 domínios, 11 capacidades inertes)")
    ns = parser.parse_args(argv)
    # Saída em ASCII; entrada lida como bytes e decodificada como UTF-8 por linha.
    return run(sys.stdin.buffer, sys.stdout, fixture=ns.fixture)
