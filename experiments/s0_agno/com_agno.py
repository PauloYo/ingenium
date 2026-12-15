"""Abordagem 2: o mesmo fluxo pelo Agno.

As ferramentas entregues ao Agno são `Function`s com o mesmo esquema da
integração direta e com `skip_entrypoint_processing=True`, para que o Agno
não gere nem valide o esquema por conta própria: a validação continua no
executor do Ingenium.
"""

import json
import time

from agno.agent import Agent
from agno.models.ollama import Ollama
from agno.run.base import RunStatus
from agno.tools.function import Function

import config
from capacidades import ESPECIFICACOES


def _ferramentas(executor):
    def criar(nome):
        def entrada(**argumentos):
            # JSON, igual à integração direta: sem isso o Agno envia o repr() do dict.
            return json.dumps(executor.executar_para_modelo(nome, argumentos), ensure_ascii=False)

        spec = ESPECIFICACOES[nome]
        return Function(
            name=nome,
            description=spec["descricao"],
            parameters=spec["parametros"],
            entrypoint=entrada,
            skip_entrypoint_processing=True,
        )

    return [criar(nome) for nome in ESPECIFICACOES]


def criar_agente(executor, modelo, host):
    return Agent(
        model=Ollama(
            id=modelo,
            host=host,
            options=dict(config.OPCOES),
            request_params=dict(config.EXTRAS) or None,
            timeout=config.TIMEOUT_S,
        ),
        instructions=config.INSTRUCOES,
        tools=_ferramentas(executor),
        tool_call_limit=config.MAX_RODADAS - 1,
        markdown=False,
        telemetry=False,
    )


def executar(pedido, executor, modelo, host):
    agente = criar_agente(executor, modelo, host)
    inicio = time.perf_counter()
    saida = agente.run(pedido)
    latencia = time.perf_counter() - inicio
    if saida.status != RunStatus.completed:
        # O Agno não lança exceção: devolve o erro como texto da resposta.
        raise RuntimeError(f"Agno terminou com status {saida.status.value}: {saida.content}")
    chamadas_modelo = sum(1 for m in (saida.messages or []) if m.role == "assistant")
    return {
        "resposta": saida.content if isinstance(saida.content, str) else str(saida.content or ""),
        "chamadas_modelo": chamadas_modelo,
        "latencia_s": round(latencia, 3),
    }
