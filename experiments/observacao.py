"""Observação das respostas do modelo, só para o ambiente controlado de validação (P1.6, 2026-12-23).

O produto não grava textos. Aqui, com pedidos fixos escritos para a validação, cada turno guarda o que o modelo
escreveu e, quando o código recusa um texto livre, o motivo. Nada em `src/` muda: a observação envolve um `Agent` já
criado e termina com ele.

`marcador_controlado` troca, só durante o experimento, o marcador aleatório que delimita os documentos da Knowledge
por uma sequência com semente. No produto ele precisa continuar imprevisível, porque protege contra injeção.
"""

import random
from contextlib import contextmanager
from types import SimpleNamespace

import agent as agent_module
import knowledge
from model_client import clean_reply


def motivo_recusa(texto, pedido=""):
    """Por que `_accept_direct` não aceita o texto, na mesma ordem das regras dele; None se aceita."""
    if agent_module._CURRENT_STATE.search(pedido):
        return "pedido sobre o estado atual"
    if not isinstance(texto, str):
        return "formato inválido"
    texto = clean_reply(texto)
    if not texto:
        return "texto vazio"
    if len(texto) > agent_module.MAX_DIRECT_CHARS:
        return f"texto com {len(texto)} caracteres (limite {agent_module.MAX_DIRECT_CHARS})"
    medida = agent_module._MEASURE.search(texto)
    return f"menção a medida: {medida.group(0)!r}" if medida else None


class _Cliente:
    """Repassa tudo ao cliente real e guarda cada mensagem recebida."""

    def __init__(self, cliente, mensagens):
        self._cliente, self._mensagens = cliente, mensagens

    def __getattr__(self, nome):
        return getattr(self._cliente, nome)

    def chat(self, messages, tools, **kwargs):
        mensagem = self._cliente.chat(messages, tools, **kwargs)
        self._mensagens.append(mensagem)
        return mensagem


def observar(ag):
    """Passa a registrar os turnos de `ag`. Devolve a lista, preenchida a cada `ask`."""
    turnos, mensagens = [], []
    ag.client = _Cliente(ag.client, mensagens)
    perguntar = ag.ask

    def ask(pedido):
        recusas, original = [], agent_module._accept_direct
        inicio, papeis = len(mensagens), len(ag.call_roles)

        def accept(texto, request=""):
            aceito = original(texto, request)
            if aceito is None:
                recusas.append({"motivo": motivo_recusa(texto, request) or "não identificado", "texto": texto})
            return aceito

        agent_module._accept_direct = accept
        try:
            resultado = perguntar(pedido)
        finally:
            agent_module._accept_direct = original
        turnos.append({
            "pedido": pedido, "texto": resultado.text, "tipo": resultado.kind, "canal": resultado.channel,
            "recusas_de_texto": recusas,
            "modelo": [
                {"papel": papel, "texto": m.get("content"), "chamadas": [list(agent_module._function(c)) for c in m.get("tool_calls") or []]}
                for papel, m in zip(ag.call_roles[papeis:], mensagens[inicio:]) if isinstance(m, dict)
            ],
        })
        return resultado

    ag.ask = ask
    return turnos


@contextmanager
def marcador_controlado(semente):
    original, sorteio = knowledge.secrets, random.Random(semente)
    knowledge.secrets = SimpleNamespace(token_hex=lambda n: f"{sorteio.getrandbits(8 * n):0{2 * n}x}")
    try:
        yield
    finally:
        knowledge.secrets = original
