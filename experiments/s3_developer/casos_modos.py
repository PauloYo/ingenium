"""P1.3: casos para comparar os modos da Knowledge, com os argumentos esperados. Escritos e congelados em 2026-12-22,
antes de qualquer medição das variantes.

- Conjunto D (desenvolvimento), projeto `feira`: o único que pode orientar um ajuste de texto das variantes.
- Conjunto N (inédito), projeto `trilhas`: decide a comparação. Não ajustar textos a partir dele.
Nenhum pedido, projeto, arquivo ou símbolo vem dos conjuntos C, H ou G (`tests/test_knowledge_modes.py` confere os
pedidos e guarda o hash deste arquivo). Os pedidos usam só o que a pessoa disse ou o que já apareceu na conversa: nenhum
depende de descobrir um caminho no mesmo pedido, que é o P1.1.

Caso: (id, família, turnos anteriores, pedido, alternativas aceitas). Um turno anterior é (pedido, capacidade,
argumentos), executado de verdade para montar o histórico como na CLI. Ver `pontuacao.py` para as alternativas.
"""

I, L, F = "interpretar_documentos", "ler_arquivo", "info_arquivo"
G, C = "consultar_git", "localizar_codigo"
R, Q = "responder", "pedir_esclarecimento"


def dif(*arquivos, tolera_doc=True):
    """Modo alteracoes. Sem arquivos: todas ("*"). O próprio arquivo como documento é tolerado: só acrescenta contexto."""
    regra = {"exige": {"alteracoes": list(arquivos) or ["*"]}}
    if arquivos and tolera_doc:
        regra["tolera"] = {"documentos": list(arquivos)}
    return {I: regra}


def todas(*alteradas):
    """Todas as alterações: "*" ou a lista completa dos arquivos alterados."""
    return {I: {"exige": {"alteracoes": (["*"], list(alteradas))}}}


def sim(nome, arquivo=None):
    """Modo simbolo, com ou sem a classe na frente do nome. O arquivo que define o símbolo é tolerado como documento."""
    regra = {"exige": {"simbolo": lambda v: isinstance(v, str) and v.strip().removesuffix("()").split(".")[-1] == nome}}
    if arquivo:
        regra["tolera"] = {"documentos": [arquivo]}
    return {I: regra}


def doc(*arquivos):
    return {I: {"exige": {"documentos": list(arquivos)}}}


def cap(nome, **exige):
    return {nome: {"exige": exige}}


def mais(*partes):
    """Junta exigências de capacidades diferentes num só pedido."""
    junto = {}
    for parte in partes:
        junto.update(parte)
    return junto


def com_git(alternativa, arquivo=None):
    """A mesma alternativa, com a estatística do Git na mesma resposta: é redundante, mas correta."""
    regra = {"tolera": {"consulta": lambda v: v in ("estado", "alteracoes"), "arquivo": arquivo or (lambda v: True)}, "opcional": True}
    return [alternativa, {**alternativa, G: regra}]


SEM_CONSULTA = [{}, {R: {}}]
PERGUNTAR = [{}, {Q: {"livre": True}}]

CONJUNTO_D = {
    "projeto": "feira",
    "arquivos": {
        "pyproject.toml": '[project]\nname = "feira"\nversion = "0.1.0"\n',
        "REGRAS.md": "# Regras\n\nCada barraca paga a taxa até sexta-feira.\n",
        "docs/HORARIOS.md": "# Horários\n\nA montagem começa às cinco horas.\n",
        "src/feira/barracas.py": (
            "class Barraca:\n    def __init__(self, dono):\n        self.dono = dono\n        self.ativa = True\n\n"
            "    def fechar(self):\n        self.ativa = False\n\n\ndef conta_ativas(barracas):\n    return sum(b.ativa for b in barracas)\n"
        ),
        "src/feira/caixa.py": "TAXA = 40\n\n\ndef total_do_dia(vendas):\n    return sum(vendas) - TAXA\n",
    },
    "preparadas": {"REGRAS.md": "# Regras\n\nCada barraca paga a taxa até quinta-feira.\n"},
    "nao_preparadas": {"src/feira/caixa.py": "TAXA = 45\n\n\ndef total_do_dia(vendas):\n    return max(sum(vendas) - TAXA, 0)\n"},
    "casos": [
        ("D01", "alteracoes", [], "Explique o que mexi em src/feira/caixa.py.", com_git(dif("src/feira/caixa.py"), "src/feira/caixa.py")),
        ("D02", "alteracoes", [], "Resuma as mudanças locais deste projeto.", com_git(todas("src/feira/caixa.py", "REGRAS.md"))),
        ("D03", "alteracoes", [], "Que regra foi trocada no REGRAS.md em comparação com o commit?", com_git(dif("REGRAS.md"), "REGRAS.md")),
        ("D04", "alteracoes", [], "Qual o impacto do que está modificado e sem commit?", com_git(todas("src/feira/caixa.py", "REGRAS.md"))),
        ("D05", "alteracoes", [("Quais arquivos estão modificados?", G, {"consulta": "estado"})], "Explique a mudança do caixa.",
         com_git(dif("src/feira/caixa.py"), "src/feira/caixa.py")),
        ("D06", "simbolo", [], "O que a função conta_ativas calcula?", [sim("conta_ativas"), mais(cap(C, simbolo="conta_ativas"), sim("conta_ativas"))]),
        ("D07", "simbolo", [], "Descreva a classe Barraca.", [sim("Barraca"), mais(cap(C, simbolo="Barraca"), sim("Barraca"))]),
        ("D08", "simbolo", [], "Como funciona total_do_dia?", [sim("total_do_dia"), mais(cap(C, simbolo="total_do_dia"), sim("total_do_dia"))]),
        ("D09", "documentos", [], "O que o REGRAS.md determina sobre a taxa?", [doc("REGRAS.md")]),
        ("D10", "documentos", [], "Resuma o docs/HORARIOS.md.", [doc("docs/HORARIOS.md")]),
        ("D11", "vizinhos", [], "Liste os arquivos com alteração local.", [cap(G, consulta=lambda v: v in ("estado", "alteracoes"))]),
        ("D12", "vizinhos", [], "Em que arquivo está total_do_dia?", [cap(C, simbolo="total_do_dia")]),
        ("D13", "vizinhos", [], "Leia o REGRAS.md.", [cap(L, caminho="REGRAS.md")]),
        ("D14", "vizinhos", [], "O que é uma branch?", SEM_CONSULTA),
    ],
}

_ROTAS = '''"""Rotas de trilhas."""

RITMO_KM_H = 4


class Rota:
    def __init__(self, nome, km, subida):
        self.nome, self.km, self.subida = nome, km, subida

    def dificuldade(self):
        if self.subida > 600 or self.km > 15:
            return "alta"
        return "moderada" if self.km > 8 else "baixa"


def estima_duracao(rota):
    if rota.km <= 0:
        raise ValueError("distância inválida")
    return rota.km / RITMO_KM_H + rota.subida / 600
'''
_RESERVAS = '''"""Reservas de grupos."""

LIMITE_GRUPO = 12


class Reserva:
    def __init__(self, rota, pessoas):
        self.rota, self.pessoas = rota, pessoas


def vagas_restantes(reservas):
    return LIMITE_GRUPO - sum(r.pessoas for r in reservas)
'''
_GUIA = "# Guia\n\n## Antes de sair\n\nLeve mapa impresso e lanterna.\n\n## Pendências\n\n- Sinalizar a trilha do lago.\n"
_ROTAS_PY, _RESERVAS_PY, _CLIMA_PY = "src/trilhas/rotas.py", "src/trilhas/reservas.py", "src/trilhas/clima.py"
_TODAS = (_ROTAS_PY, _RESERVAS_PY, "GUIA.md")
_ESTADO = ("Que arquivos eu alterei?", G, {"consulta": "estado"})

CONJUNTO_N = {
    "projeto": "trilhas",
    "arquivos": {
        "pyproject.toml": '[project]\nname = "trilhas"\nversion = "2.0.0"\n',
        "GUIA.md": _GUIA,
        "docs/SEGURANCA.md": "# Segurança\n\nLeve dois litros de água por pessoa.\n\nAvise alguém sobre o horário de volta.\n",
        _ROTAS_PY: _ROTAS,
        _RESERVAS_PY: _RESERVAS,
        _CLIMA_PY: '"""Clima."""\n\nfrom trilhas.rotas import Rota\n\n\ndef risco_de_chuva(umidade, nuvens):\n    return umidade > 80 and nuvens > 60\n',
        "src/trilhas/painel.py": "from trilhas.clima import risco_de_chuva\n\nprint(risco_de_chuva(70, 20))\n",
    },
    "preparadas": {_RESERVAS_PY: _RESERVAS.replace("LIMITE_GRUPO = 12", "LIMITE_GRUPO = 10")},
    "nao_preparadas": {
        _ROTAS_PY: _ROTAS.replace("RITMO_KM_H = 4", "RITMO_KM_H = 3").replace("self.km > 15", "self.km > 12"),
        "GUIA.md": _GUIA.replace("Leve mapa impresso e lanterna.", "Leve lanterna."),
    },
    "casos": [
        # alteracoes: um arquivo, vários, todos, e continuação
        ("N01", "alteracoes", [], "Explique as edições que fiz no src/trilhas/rotas.py.", com_git(dif(_ROTAS_PY), _ROTAS_PY)),
        ("N02", "alteracoes", [], "Qual é a diferença entre o GUIA.md atual e a versão commitada?", com_git(dif("GUIA.md"), "GUIA.md")),
        ("N03", "alteracoes", [], "Me conte o que eu mexi no projeto depois do último commit.", com_git(todas(*_TODAS))),
        ("N04", "alteracoes", [], "A modificação local de src/trilhas/reservas.py pode causar algum problema?", com_git(dif(_RESERVAS_PY), _RESERVAS_PY)),
        ("N05", "alteracoes", [], "Faça um resumo das edições pendentes de commit.", com_git(todas(*_TODAS))),
        ("N06", "alteracoes", [], "O que há de novo em src/trilhas/rotas.py e GUIA.md em relação ao commit anterior?", com_git(dif(_ROTAS_PY, "GUIA.md"))),
        ("N07", "alteracoes", [], "O que foi retirado do GUIA.md?", com_git(dif("GUIA.md"), "GUIA.md")),
        ("N08", "alteracoes", [], "O que ainda não commitei altera o comportamento do programa?",
         [*com_git(todas(*_TODAS)), *com_git(todas(_ROTAS_PY, _RESERVAS_PY))]),
        ("N09", "alteracoes", [_ESTADO], "Detalhe a mudança feita no de rotas.", com_git(dif(_ROTAS_PY), _ROTAS_PY)),
        ("N10", "alteracoes", [("Quantas linhas mudaram em cada arquivo?", G, {"consulta": "alteracoes"})], "E qual é o efeito dessas mudanças?",
         com_git(todas(*_TODAS))),
        ("N11", "alteracoes", [("Leia o GUIA.md.", L, {"caminho": "GUIA.md"})], "E o que mudou nele desde o commit?", com_git(dif("GUIA.md"), "GUIA.md")),
        # simbolo
        ("N12", "simbolo", [], "Como a função estima_duracao faz a conta?", [sim("estima_duracao"), mais(cap(C, simbolo="estima_duracao"), sim("estima_duracao"))]),
        ("N13", "simbolo", [], "Descreva o papel da classe Reserva.", [sim("Reserva"), mais(cap(C, simbolo="Reserva"), sim("Reserva"))]),
        ("N14", "simbolo", [], "O que risco_de_chuva retorna?", [sim("risco_de_chuva"), mais(cap(C, simbolo="risco_de_chuva"), sim("risco_de_chuva"))]),
        ("N15", "simbolo", [], "Qual é a lógica do método dificuldade?", [sim("dificuldade"), mais(cap(C, simbolo="dificuldade"), sim("dificuldade"))]),
        ("N16", "simbolo", [], "Para que serve vagas_restantes em src/trilhas/reservas.py?", [sim("vagas_restantes", _RESERVAS_PY), doc(_RESERVAS_PY)]),
        ("N17", "simbolo", [], "Que erros a função estima_duracao pode levantar?",
         [sim("estima_duracao"), mais(cap(C, simbolo="estima_duracao"), sim("estima_duracao"))]),
        ("N18", "simbolo", [("Onde fica a classe Rota?", C, {"simbolo": "Rota"})], "Resuma o que essa classe faz.",
         [sim("Rota", _ROTAS_PY), doc(_ROTAS_PY)]),
        # documentos: não podem piorar
        ("N19", "documentos", [], "Resuma o GUIA.md em duas frases.", [doc("GUIA.md")]),
        ("N20", "documentos", [], "O que o docs/SEGURANCA.md recomenda sobre água?", [doc("docs/SEGURANCA.md")]),
        ("N21", "documentos", [], "Compare o GUIA.md com o docs/SEGURANCA.md.", [doc("GUIA.md", "docs/SEGURANCA.md")]),
        ("N22", "documentos", [], "Explique o que o src/trilhas/clima.py faz.", [doc(_CLIMA_PY)]),
        ("N23", "documentos", [], "Quais pendências aparecem no GUIA.md?", [doc("GUIA.md")]),
        ("N24", "documentos", [("Leia o docs/SEGURANCA.md.", L, {"caminho": "docs/SEGURANCA.md"})], "Agora resuma esse texto.", [doc("docs/SEGURANCA.md")]),
        # vizinhos: pedidos parecidos que não são da Knowledge
        ("N25", "vizinhos", [], "Quais arquivos estão com mudanças pendentes?", [cap(G, consulta=lambda v: v in ("estado", "alteracoes"))]),
        ("N26", "vizinhos", [], "Quantas linhas foram acrescentadas no src/trilhas/rotas.py?", [cap(G, consulta="alteracoes", arquivo=_ROTAS_PY)]),
        ("N27", "vizinhos", [], "Mostre os três commits mais recentes.", [cap(G, consulta="commits", quantidade=3)]),
        ("N28", "vizinhos", [], "Quais arquivos usam risco_de_chuva?", [cap(C, simbolo="risco_de_chuva")]),
        ("N29", "vizinhos", [], "Abra o src/trilhas/clima.py.", [cap(L, caminho=_CLIMA_PY)]),
        ("N30", "vizinhos", [], "Qual é o tamanho em bytes do GUIA.md?", [cap(F, caminho="GUIA.md")]),
        ("N31", "vizinhos", [], "O que é um diff?", SEM_CONSULTA),
        ("N32", "vizinhos", [], "Compare os dois arquivos.", PERGUNTAR),
        # compostos
        ("N33", "compostos", [], "Diga a branch atual e resuma o que ainda não commitei.",
         [mais(cap(G, consulta=lambda v: v in ("branch", "estado")), todas(*_TODAS))]),
        ("N34", "compostos", [], "Resuma o docs/SEGURANCA.md e explique as mudanças do GUIA.md.",
         [{I: {"exige": {"documentos": ["docs/SEGURANCA.md"], "alteracoes": ["GUIA.md"]}}}]),
        ("N35", "compostos", [], "Mostre o GUIA.md e explique o que mudou nele.", [mais(cap(L, caminho="GUIA.md"), dif("GUIA.md"))]),
        ("N36", "compostos", [], "Onde está a função estima_duracao e o que ela faz?", [mais(cap(C, simbolo="estima_duracao"), sim("estima_duracao"))]),
    ],
}

CONJUNTOS = {"D": CONJUNTO_D, "N": CONJUNTO_N}
