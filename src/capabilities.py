"""Capacidades que o agente pode pedir: só leitura de memória e de disco.

Esta é a lista de permissões do agente. O modelo só vê o que está aqui e o
executor só roda o que está aqui.
"""

from diagnostics import disk_info, memory_info

CAPABILITIES = {
    "consultar_memoria": {
        "description": "Consulta o uso atual de memória RAM do computador (total, usada, disponível, percentual).",
        "parameters": {"type": "object", "properties": {}, "required": []},
        "function": memory_info,
    },
    "consultar_disco": {
        "description": (
            "Consulta o espaço em disco (total, usado, livre, percentual) de uma unidade ou pasta. "
            "Sem argumento, consulta o disco do sistema."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "caminho": {
                    "type": "string",
                    "description": "Unidade ou pasta existente, por exemplo C:\\ ou /. Opcional.",
                }
            },
            "required": [],
        },
        "function": disk_info,
    },
}
