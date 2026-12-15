"""Abordagem 1: integração direta com a API /api/chat do Ollama (só biblioteca padrão)."""

import json
import time
import urllib.request

import config
from capacidades import ferramentas_ollama


def _chat(host, corpo):
    requisicao = urllib.request.Request(
        host.rstrip("/") + "/api/chat",
        data=json.dumps(corpo).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(requisicao, timeout=config.TIMEOUT_S) as resposta:
        return json.load(resposta)


def executar(pedido, executor, modelo, host):
    mensagens = [{"role": "system", "content": config.INSTRUCOES}, {"role": "user", "content": pedido}]
    chamadas_modelo = 0
    inicio = time.perf_counter()
    resposta_final = ""
    for _ in range(config.MAX_RODADAS):
        corpo = {
            "model": modelo,
            "messages": mensagens,
            "tools": ferramentas_ollama(),
            "options": config.OPCOES,
            "stream": False,
            **config.EXTRAS,
        }
        dados = _chat(host, corpo)
        chamadas_modelo += 1
        mensagem = dados["message"]
        mensagens.append(mensagem)
        pedidos_ferramenta = mensagem.get("tool_calls") or []
        if not pedidos_ferramenta:
            resposta_final = mensagem.get("content", "")
            break
        for pedido_ferramenta in pedidos_ferramenta:
            funcao = pedido_ferramenta["function"]
            saida = executor.executar_para_modelo(funcao["name"], funcao.get("arguments"))
            mensagens.append(
                {"role": "tool", "tool_name": funcao["name"], "content": json.dumps(saida, ensure_ascii=False)}
            )
    else:
        resposta_final = "[limite de rodadas atingido sem resposta final]"
    return {
        "resposta": resposta_final,
        "chamadas_modelo": chamadas_modelo,
        "latencia_s": round(time.perf_counter() - inicio, 3),
    }
