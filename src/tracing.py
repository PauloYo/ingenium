"""Rastreio por domínio e ação (S3, Entrega C): o que o último pedido executou, montado pelo código.

Não chama o modelo, não grava nada em disco e vive só na sessão. Mostra, para cada pedido de capacidade,
o domínio, os argumentos e a situação (executada, recusada pela política ou chamada inválida, com o motivo),
e as chamadas ao modelo por papel (orquestrador, verificacao, conhecimento) com tokens e latência.

Nunca mostra conteúdo de arquivo, diff, texto enviado ao modelo nem texto livre dos argumentos (por exemplo
a pergunta passada à Knowledge): só nomes de arquivo e valores de parâmetros com formato fechado. Nomes de arquivo
ou pasta protegidos (credenciais, configurações: a mesma lista do Filesystem) aparecem como "<nome protegido>":
o escape de controles não substitui essa filtragem.

Também mostra (P0.1, diagnóstico de 2026-12-22) as chamadas recusadas antes do executor porque o nome não foi citado
na conversa (grounding), a origem de cada recusa (política, validação ou grounding), o canal da resposta e os
mecanismos acionados (nova tentativa, chamada textual normalizada, formato inválido, conferência pelo Filesystem,
verificação de completude, consulta complementar não concluída). O motivo de uma consulta complementar recusada
aparece aqui, e não na resposta, que traz só um aviso.

O contexto para os próximos pedidos separa quatro coisas que não se confundem: as consultas realizadas (a lista de
ações), as referências disponíveis, o conteúdo consultado que não foi guardado, e o que é afirmação com trecho
localizado ou hipótese do modelo.
"""

from filesystem import is_sensitive
from git_local import clean

_FREE_TEXT = {"pergunta", "texto"}
_CLOSED_FORMAT = {"padrao"}  # validado pelo executor (curinga de nome de arquivo)


PROTECTED = "<nome protegido>"

CHANNELS = {
    "capacidades": "resultado das capacidades, montado pelo código",
    "responder": "explicação do modelo pela ferramenta responder",
    "pedir_esclarecimento": "pergunta do modelo pela ferramenta pedir_esclarecimento",
    "texto_esclarecimento": "pergunta do modelo em texto livre",
    "texto_livre": "texto livre do modelo aceito como explicação conceitual",
    "codigo": "mensagem montada pelo código",
    "falha": "nenhum resultado",
}

EVENTS = {
    "chamada_textual_normalizada": "chamada de ferramenta escrita como texto, normalizada e validada",
    "nova_tentativa": "nova tentativa pedida ao modelo",
    "formato_invalido": "resposta do modelo em formato inválido, não mostrada",
    "conferencia_pelo_filesystem": "arquivo citado conferido pelo Filesystem",
    "verificacao_completude": "verificação de completude",
    "complemento_nao_concluido": "consulta complementar não concluída",
    "aviso_sem_consulta": "resposta em texto cita arquivo que não foi consultado neste pedido",
    "resposta_encurtada": "explicação do modelo encurtada no limite de caracteres",
    "referencia_localizada": "nome completado com o caminho que uma consulta localizou",
}


def safe_name(value, limit=120):
    """Nome de arquivo, pasta ou símbolo para o rastro: protegido vira PROTECTED, o resto com controles escapados."""
    text = str(value)
    parts = [part for part in text.replace("\\", "/").split("/") if part]
    if any(is_sensitive(part) for part in parts):
        return PROTECTED
    return clean(text, limit)


def _argument(capability, key, value):
    spec = (capability or {}).get("parameters", {}).get("properties", {}).get(key, {})
    named = key in (capability or {}).get("grounded", ())
    shown = spec.get("enum") or key in _CLOSED_FORMAT or named
    if key in _FREE_TEXT or (spec.get("type") == "string" and not shown):
        return f"<texto omitido, {len(str(value))} caracteres>"
    show = safe_name if named else clean
    if isinstance(value, list):
        return "[" + ", ".join(show(item, 80) for item in value[:5]) + (", ..." if len(value) > 5 else "") + "]"
    return show(value, 120)


def grounding_event(capability_name, capability, arguments, key, value, stage):
    """Registro de uma chamada recusada pelo grounding, já filtrado: nomes protegidos e texto livre não aparecem."""
    arguments = arguments if isinstance(arguments, dict) else {}
    return {
        "tipo": "recusa_grounding",
        "capacidade": clean(capability_name, 60),
        "argumentos": {clean(k, 40): _argument(capability, k, v) for k, v in arguments.items()},
        "argumento": clean(key, 40),
        "valor": safe_name(value),
        "etapa": stage,
    }


def build(log, roles, usage, capabilities, events=(), channel=None, context=None):
    actions = []
    entries = [*log, *(event for event in events if event.get("tipo") == "recusa_grounding")]
    for entry in entries:
        if entry.get("tipo") == "recusa_grounding":
            name = entry.get("capacidade")
            capability = capabilities.get(name) if isinstance(name, str) else None
            shown, origin = entry.get("argumentos") or {}, "grounding"  # já filtrados por `grounding_event`
            status = f"recusada antes de executar (nome não citado na conversa, na {entry.get('etapa', 'orquestração')})"
            reason = f"'{entry.get('argumento')}' = {entry.get('valor')} não apareceu no pedido nem na sessão"
            domain = (capability or {}).get("domain")
        else:
            name, domain = entry["name"], entry.get("domain")
            capability = capabilities.get(name) if isinstance(name, str) else None
            arguments = entry.get("arguments") if isinstance(entry.get("arguments"), dict) else {}
            shown = {clean(k, 40): _argument(capability, k, v) for k, v in arguments.items()}
            if entry["executed"]:
                status, reason, origin = "executada", None, None
            elif entry.get("refused"):
                status, reason, origin = "recusada pela política", entry.get("error"), "politica"
                if PROTECTED in " ".join(map(str, shown.values())):
                    reason = "Acesso bloqueado: recurso protegido (nome omitido)"  # a mensagem original cita o nome
            else:
                status, reason, origin = "chamada inválida (barrada antes de executar)", entry.get("error"), "validacao"
        if entry.get("complementar"):
            status += ", na consulta complementar"
        actions.append(
            {
                "capacidade": clean(name, 60),
                "dominio": domain or "-",
                "argumentos": shown,
                "situacao": status,
                "origem_recusa": origin,
                "motivo": clean(reason, 200) if reason else None,
            }
        )
    mechanisms = []
    for event in events:
        kind = event.get("tipo")
        if kind in EVENTS:
            detail = {"chamada_textual_normalizada": event.get("capacidade"), "nova_tentativa": event.get("motivo"),
                      "formato_invalido": event.get("motivo"), "complemento_nao_concluido": event.get("capacidade"),
                      "verificacao_completude": event.get("motivo"),
                      "aviso_sem_consulta": event.get("nomes"),
                      "resposta_encurtada": f"{event.get('tamanho')} caracteres, limite {event.get('limite')}",
                      "referencia_localizada": f"{event.get('nome')} em {event.get('caminho')}, por {event.get('capacidade')}",
                      "conferencia_pelo_filesystem": safe_name(event.get("referencia", ""))}.get(kind)
            mechanisms.append({"tipo": kind, "detalhe": clean(detail, 120) if detail else None})
    calls = []
    for index, role in enumerate(roles):
        data = usage[index] if index < len(usage) and isinstance(usage[index], dict) else {}
        calls.append(
            {"papel": role, "tokens_entrada": data.get("tokens_entrada"), "tokens_saida": data.get("tokens_saida"),
             "duracao_s": round(data["duracao_s"], 2) if isinstance(data.get("duracao_s"), (int, float)) else None}
        )
    return {"acoes": actions, "chamadas": calls, "mecanismos": mechanisms, "canal": channel, "contexto": context}


def _context_lines(context):
    """O que fica para os próximos pedidos. Separa o que foi localizado, o que foi lido e o que é hipótese."""
    lines = []
    if context.get("referencias"):
        lines.append(f"  - referências disponíveis: {context['referencias']} (dizem onde está, não dão acesso ao conteúdo)")
    if context.get("conteudo_nao_guardado"):
        names = ", ".join(context["conteudo_nao_guardado"])
        lines.append(f"  - conteúdo consultado e não guardado: {names} (uma nova pergunta exige nova consulta)")
    if context.get("afirmacoes_com_trecho") or context.get("hipoteses"):
        lines.append(
            f"  - interpretação do modelo: {context['afirmacoes_com_trecho']} afirmação(ões) com trecho localizado "
            f"({context['divergentes']} com referência divergente), "
            f"{context['hipoteses']} hipótese(s) sem verificação"
        )
    if context.get("fora_do_historico"):
        lines.append("  - a interpretação foi pedida só pela verificação e não entrou no histórico da conversa")
    return ["Contexto para os próximos pedidos:", *lines] if lines else []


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
    if trace.get("canal"):
        lines.append(f"Resposta: {CHANNELS.get(trace['canal'], trace['canal'])}")
    if trace.get("mecanismos"):
        lines.append("Mecanismos acionados:")
        for item in trace["mecanismos"]:
            detail = f" ({item['detalhe']})" if item.get("detalhe") else ""
            lines.append(f"  - {EVENTS[item['tipo']]}{detail}")
    lines.extend(_context_lines(trace.get("contexto") or {}))
    lines.append(f"Chamadas ao modelo: {len(trace['chamadas'])}")
    for call in trace["chamadas"]:
        tokens = f"{call['tokens_entrada']} tokens de entrada, {call['tokens_saida']} de saída"
        lines.append(f"  - {call['papel']}: {tokens}, {call['duracao_s']} s")
    return "\n".join(lines)
