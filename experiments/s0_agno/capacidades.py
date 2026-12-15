"""Capacidades de leitura compartilhadas pelas duas abordagens do S0.

Cada capacidade devolve dados estruturados (dict), não texto formatado,
para que o modelo e os testes trabalhem sobre os mesmos números.
"""

import os

import psutil

GB = 1000**3


def disco_padrao():
    """Disco do sistema: `C:\\` no Windows, `/` nos demais."""
    if os.name == "nt":
        return os.environ.get("SystemDrive", "C:") + "\\"
    return "/"


def consultar_memoria():
    memoria = psutil.virtual_memory()
    return {
        "total_gb": round(memoria.total / GB, 2),
        "usada_gb": round(memoria.used / GB, 2),
        "disponivel_gb": round(memoria.available / GB, 2),
        "percentual_usado": round(memoria.percent, 1),
    }


def consultar_disco(caminho=None):
    caminho = caminho or disco_padrao()
    uso = psutil.disk_usage(caminho)
    return {
        "caminho": caminho,
        "total_gb": round(uso.total / GB, 2),
        "usado_gb": round(uso.used / GB, 2),
        "livre_gb": round(uso.free / GB, 2),
        "percentual_usado": round(uso.percent, 1),
    }


# Esquemas no formato de "tools" do Ollama/OpenAI. As duas abordagens
# anunciam exatamente estas descrições ao modelo.
ESPECIFICACOES = {
    "consultar_memoria": {
        "descricao": "Consulta o uso atual de memória RAM do computador (total, usada, disponível, percentual).",
        "parametros": {"type": "object", "properties": {}, "required": []},
        "funcao": consultar_memoria,
    },
    "consultar_disco": {
        "descricao": (
            "Consulta o espaço em disco (total, usado, livre, percentual) de uma unidade ou pasta. "
            "Sem argumento, consulta o disco do sistema."
        ),
        "parametros": {
            "type": "object",
            "properties": {
                "caminho": {
                    "type": "string",
                    "description": "Unidade ou pasta existente, por exemplo C:\\ ou /. Opcional.",
                }
            },
            "required": [],
        },
        "funcao": consultar_disco,
    },
}


def ferramentas_ollama():
    """Lista de tools no formato aceito por /api/chat."""
    return [
        {
            "type": "function",
            "function": {"name": nome, "description": spec["descricao"], "parameters": spec["parametros"]},
        }
        for nome, spec in sorted(ESPECIFICACOES.items())  # mesma ordem que o Agno envia
    ]
