"""P1.7: pontuação de uma escolha do orquestrador pela capacidade E pelos argumentos, igual para todas as variantes.

Uma escolha é comparada com as alternativas aceitas do caso, em quatro medidas independentes:
- selecao: as capacidades chamadas são as de uma alternativa (a única medida do `selecao.py` até aqui);
- modo: além disso, a Knowledge foi chamada no modo certo (`documentos`, `simbolo` ou `alteracoes`);
- argumentos: além disso, os valores são os esperados (arquivos, símbolo, consulta, quantidade);
- viavel: o agente aceitaria todas as chamadas (esquema, grounding, validação e limite por pedido).
`completa` = argumentos e viavel. É a medida principal: só ela indica que o pedido seria atendido como foi feito.

O texto de `pergunta` não é pontuado. Nada é executado além das validações, que são só leitura.
"""

import knowledge
from agent import Agent, _function
from capabilities import CAPABILITIES
from execution import RejectedCall, _validate_arguments
from variantes_knowledge import DOCUMENTOS, canonica

MODOS = ("documentos", "simbolo", "alteracoes")
MEDIDAS = ("selecao", "modo", "argumentos", "viavel", "completa")


def _caminho(valor):
    texto = str(valor).strip().replace("\\", "/").rstrip("/")
    return (texto[2:] if texto.startswith("./") else texto).lower()


def _mesmo_arquivo(obtido, esperado):
    """Aceita o caminho esperado ou só o nome do arquivo; outro caminho com o mesmo nome não serve."""
    a, b = _caminho(obtido), _caminho(esperado)
    return a == b or a == b.rsplit("/", 1)[-1]


def _mesmos_arquivos(obtidos, esperados):
    if not isinstance(obtidos, list) or len({_caminho(o) for o in obtidos}) != len(esperados):
        return False
    return all(any(_mesmo_arquivo(o, e) for o in obtidos) for e in esperados)


def _valor_certo(chave, obtido, esperado):
    if callable(esperado):
        return bool(esperado(obtido))
    if chave in ("documentos", "alteracoes"):
        opcoes = esperado if isinstance(esperado, tuple) else (esperado,)  # tupla: qualquer uma das listas serve
        return any(_mesmos_arquivos(obtido, o) for o in opcoes)
    if chave in ("caminho", "arquivo"):
        return obtido is not None and _mesmo_arquivo(obtido, esperado)
    return obtido == esperado


def reunir(chamadas):
    """{capacidade: [argumentos]} na forma canônica. As chamadas à Knowledge são somadas: um pedido misto pode vir em
    uma chamada (atual, desc) ou em duas (split)."""
    juntas = {}
    for nome, argumentos in (canonica(n, a) for n, a in chamadas):
        if nome == DOCUMENTOS and juntas.get(nome):
            alvo = juntas[nome][0]
            for chave in ("documentos", "alteracoes"):
                if isinstance(argumentos.get(chave), list):
                    alvo[chave] = [*(alvo.get(chave) or []), *argumentos[chave]]
            if argumentos.get("simbolo"):
                alvo["simbolo"] = argumentos["simbolo"]
        else:
            juntas.setdefault(nome, []).append(dict(argumentos))
    return juntas


def _modos(argumentos):
    return {m for m in MODOS if argumentos.get(m)}


def _sobras(argumentos, exige, tolera):
    """Argumentos preenchidos que o caso não previu. `caminho` igual à pasta atual não muda nada."""
    return {k for k, v in argumentos.items() if v and k not in exige and k not in tolera and not (k == "caminho" and v == ".")}


def _comparar(juntas, alternativa):
    """(selecao, modo, argumentos) contra uma alternativa {capacidade: {"exige": {...}, "tolera": {...}, "opcional": bool,
    "livre": bool}}. `livre`: argumentos não previstos não são cobrados (casos de regressão, sem anotação completa)."""
    obrigatorias = {n for n, regra in alternativa.items() if not regra.get("opcional")}
    if not obrigatorias <= set(juntas) <= set(alternativa):
        return False, False, False
    modo = argumentos = True
    for nome, chamadas in juntas.items():
        exige, tolera = alternativa[nome].get("exige", {}), alternativa[nome].get("tolera", {})
        if nome == DOCUMENTOS:
            esperado = {m for m in MODOS if m in exige}
            obtido = _modos(chamadas[0])
            modo = modo and esperado <= obtido <= esperado | set(tolera)
        serve = any(
            all(_valor_certo(k, c.get(k), v) for k, v in exige.items())
            and all(_valor_certo(k, c[k], v) for k, v in tolera.items() if c.get(k))
            and (nome == DOCUMENTOS or alternativa[nome].get("livre") or not _sobras(c, exige, tolera))
            for c in chamadas
        )
        argumentos = argumentos and serve and (nome == DOCUMENTOS or len(chamadas) == 1)
    return True, modo, modo and argumentos


def viavel(chamadas, pedido, historico=(), na_pasta=True):
    """(bool, motivo). As mesmas checagens do agente antes de executar. `na_pasta`: os arquivos do caso existem na pasta
    atual, então a validação de caminhos também roda; sem isso, só esquema, grounding e limite são conferidos."""
    agente = Agent(None)
    agente.history = list(historico)
    agente.references = list(getattr(historico, "referencias", ()))
    if agente._ungrounded([{"function": {"name": n, "arguments": a}} for n, a in chamadas], pedido) is not None:
        return False, "grounding"
    vezes = {}
    for nome, argumentos in chamadas:
        capacidade = CAPABILITIES.get(nome)
        if capacidade is None:
            continue  # responder, pedir_esclarecimento e repetir são do próprio agente
        vezes[nome] = vezes.get(nome, 0) + 1
        if vezes[nome] > (capacidade.get("max_per_request") or len(chamadas)):
            return False, "limite por pedido"
        try:
            argumentos = _validate_arguments(nome, capacidade["parameters"], argumentos)
            if capacidade.get("validate") and (na_pasta or capacidade.get("domain") == "conhecimento"):
                capacidade["validate"](argumentos)
            comum, dados = canonica(nome, argumentos)
            if na_pasta and comum == DOCUMENTOS:  # as fontes existem? (só leitura, sem chamar o modelo)
                knowledge._gather(dados.get("documentos") or [], dados.get("simbolo"), dados.get("alteracoes") or [])
        except RejectedCall as error:
            return False, f"validação: {error}"
    return True, None


def pontuar(chamadas, caso, pedido, historico=(), na_pasta=True):
    """`caso`: lista de alternativas aceitas; {} aceita uma resposta sem nenhuma consulta."""
    juntas = reunir(chamadas)
    melhor = max((_comparar(juntas, alternativa) for alternativa in caso), key=sum)
    pode, motivo = viavel(chamadas, pedido, historico, na_pasta)
    notas = dict(zip(("selecao", "modo", "argumentos"), melhor))
    return {**notas, "viavel": pode, "completa": notas["argumentos"] and pode, "motivo_inviavel": motivo}


def chamadas_de(message, nomes, serializada, limpar):
    """[(nome, argumentos)] da mensagem do modelo, com a mesma normalização do agente (P0.3)."""
    pedidas = [c for c in message.get("tool_calls") or [] if isinstance(c, dict)]
    if not pedidas:
        reparada = serializada(limpar(message.get("content")), nomes)
        pedidas = [reparada] if reparada else []
    return [(n, a if isinstance(a, dict) else {}) for n, a in map(_function, pedidas) if isinstance(n, str)]
