"""Rastreio por domínio e ação (S3, Entrega C): o que o último pedido executou, montado pelo código.

Não chama o modelo, não grava nada em disco e vive só na sessão. Mostra, para cada pedido de capacidade,
o domínio, os argumentos e a situação (executada, recusada pela política ou chamada inválida, com o motivo),
e as chamadas ao modelo por papel (orquestrador, verificacao, conhecimento) com tokens e latência.

Nunca mostra conteúdo de arquivo, diff, texto enviado ao modelo nem texto livre dos argumentos (por exemplo
a pergunta passada à Knowledge): só nomes de arquivo e valores de parâmetros com formato fechado.
"""

from git_local import clean

_FREE_TEXT = {"pergunta", "texto"}
_CLOSED_FORMAT = {"padrao"}  # validado pelo executor (curinga de nome de arquivo)


def _argument(capability, key, value):
    spec = (capability or {}).get("parameters", {}).get("properties", {}).get(key, {})
    shown = spec.get("enum") or key in _CLOSED_FORMAT or key in (capability or {}).get("grounded", ())
    if key in _FREE_TEXT or (spec.get("type") == "string" and not shown):
        return f"<texto omitido, {len(str(value))} caracteres>"
    if isinstance(value, list):
        return "[" + ", ".join(clean(item, 80) for item in value[:5]) + (", ..." if len(value) > 5 else "") + "]"
    return clean(value, 120)


def build(log, roles, usage, capabilities):
    actions = []
    for entry in log:
        capability = capabilities.get(entry["name"]) if isinstance(entry["name"], str) else None
        arguments = entry.get("arguments") if isinstance(entry.get("arguments"), dict) else {}
        if entry["executed"]:
            status, reason = "executada", None
        elif entry.get("refused"):
            status, reason = "recusada pela política", entry.get("error")
        else:
            status, reason = "chamada inválida (barrada antes de executar)", entry.get("error")
        actions.append(
            {
                "capacidade": clean(entry["name"], 60),
                "dominio": entry.get("domain") or "-",
                "argumentos": {clean(k, 40): _argument(capability, k, v) for k, v in arguments.items()},
                "situacao": status,
                "motivo": clean(reason, 200) if reason else None,
            }
        )
    calls = []
    for index, role in enumerate(roles):
        data = usage[index] if index < len(usage) and isinstance(usage[index], dict) else {}
        calls.append(
            {"papel": role, "tokens_entrada": data.get("tokens_entrada"), "tokens_saida": data.get("tokens_saida"),
             "duracao_s": round(data["duracao_s"], 2) if isinstance(data.get("duracao_s"), (int, float)) else None}
        )
    return {"acoes": actions, "chamadas": calls}


def render(trace):
    if trace is None:
        return "Ainda não há pedido nesta sessão para rastrear."
    lines = ["Rastro do último pedido:"]
    if not trace["acoes"]:
        lines.append("  Nenhuma capacidade foi pedida (resposta direta, esclarecimento ou repetição sem consulta).")
    for number, action in enumerate(trace["acoes"], 1):
        arguments = ", ".join(f"{k}={v}" for k, v in action["argumentos"].items()) or "sem argumentos"
        lines.append(f"  {number}. [{action['dominio']}] {action['capacidade']}({arguments}): {action['situacao']}")
        if action["motivo"]:
            lines.append(f"     motivo: {action['motivo']}")
    lines.append(f"Chamadas ao modelo: {len(trace['chamadas'])}")
    for call in trace["chamadas"]:
        tokens = f"{call['tokens_entrada']} tokens de entrada, {call['tokens_saida']} de saída"
        lines.append(f"  - {call['papel']}: {tokens}, {call['duracao_s']} s")
    return "\n".join(lines)
