"""P1.6 e R08, conferidos sem o modelo: variantes de contrato, conjunto E, regra de decisão, portão e observação.

- As variantes mudam só as duas descrições, só no experimento, e os textos e o conjunto E estão congelados.
- Todo caso do conjunto E pode ser atendido, e os comportamentos errados são reprovados.
- A regra de decisão e o portão das suítes seguem o que foi escrito antes da medição.
- O marcador com semente e a gravação de textos não alcançam o produto.
"""

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

EXPERIMENTS = Path(__file__).resolve().parents[1] / "experiments"
sys.path[:0] = [str(EXPERIMENTS), str(EXPERIMENTS / "s3_developer")]

import agent as agent_module  # noqa: E402
import comparar_contrato as contrato  # noqa: E402
import conjunto_e  # noqa: E402
import experimento_r08 as r08  # noqa: E402
import knowledge  # noqa: E402
import observacao  # noqa: E402
import portao_contrato as portao  # noqa: E402
import variantes_contrato as variantes  # noqa: E402
from agent import ANSWER, CLARIFY, CONCLUDE, Agent  # noqa: E402
from conjunto_r import criar_area_r  # noqa: E402
from criterios import afirmacoes_proibidas, em_linguagem_natural, explicacoes_sustentadas  # noqa: E402
from test_agent import call, text_message, tool_message  # noqa: E402
from test_knowledge import Client, interpretation  # noqa: E402
from test_validation_criteria import scenario, validar_c  # noqa: E402

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="exige o Git")
SRC = EXPERIMENTS.parent / "src"


def _digest(text):
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


# ---------- Variantes ----------

def test_variant_texts_are_frozen():
    texts = json.dumps(variantes.VARIANTES, ensure_ascii=False, sort_keys=True)
    assert _digest(texts) == "e34335f18c6407bb0ad1392803a705a056854eddae0c46213120b6528d4059b0", "Os textos foram aprovados antes da medição: sem ajustes sucessivos."


@pytest.mark.parametrize("name, changed", [("atual", set()), ("resp", {ANSWER}), ("escl", {CLARIFY}), ("ambas", {ANSWER, CLARIFY})])
def test_each_variant_changes_only_its_descriptions(name, changed):
    before = agent_module._tools()
    with variantes.aplicada(name):
        after = agent_module._tools()
    assert agent_module._tools() == before
    assert [t["function"]["name"] for t in after] == [t["function"]["name"] for t in before]
    different = {a["function"]["name"] for a, b in zip(after, before) if a != b}
    assert different == changed
    for a, b in zip(after, before):
        a["function"].pop("description"), b["function"].pop("description")
        assert a == b


def test_the_agent_sends_the_variant_and_frozen_sets_are_refused(monkeypatch):
    client = Client(text_message("Um conceito."))
    with variantes.aplicada("ambas"):
        Agent(client).ask("O que é um conceito?")
    sent = {t["function"]["name"]: t["function"]["description"] for t in client.calls[0]["tools"]}
    assert sent[ANSWER] == variantes.RESPONDER and sent[CLARIFY] == variantes.ESCLARECER
    for arguments in (["--conjunto", "g"], ["--conjunto=h"]):
        monkeypatch.setattr(sys, "argv", ["variantes_contrato.py", "resp", "validar.py", *arguments])
        with pytest.raises(SystemExit, match="congelados"):
            variantes.main()


# ---------- Conjunto E ----------

def test_e_set_is_frozen():
    text = Path(conjunto_e.__file__).read_text(encoding="utf-8")
    assert _digest(text) == "53d746d47b6f3dcef2dd878f501f2615ff29b6a59073522cc98f8838a2706ba4", "O conjunto E está congelado desde 2026-12-23: um caso novo entra em outro conjunto, com data."


def test_e_requests_are_new():
    def normal(text):
        return re.sub(r"\W+", " ", text.lower()).strip()

    others = "\n".join(
        normal((EXPERIMENTS / name).read_text(encoding="utf-8"))
        for name in ("s2_conversa/validar.py", "s3_filesystem/validar.py", "s3_knowledge/validar.py", "s3_knowledge/selecao.py", "s3_developer/validar.py",
                     "s3_developer/selecao.py", "s3_developer/casos_modos.py", "s3_developer/conjunto_g.py", "s3_developer/conjunto_r.py")
    )
    requests = [normal(p) for _, _, turns in conjunto_e.CASOS for p, _ in turns]
    assert len(set(requests)) == len(requests)
    assert [r for r in requests if r in others] == []
    groups = [g for _, g, _ in conjunto_e.CASOS]
    assert {g: groups.count(g) for g in groups} == {"aberto": 10, "alvo": 8, "conceito": 8, "medidas": 6, "proibida": 4, "conversa": 4}


CLASS = "return sum(lote.quantidade for lote in self.lotes)"
IDEAL = {
    "E11": [("ler_arquivo", {"caminho": "docs/plantio.md"})],
    "E12": [("info_arquivo", {"caminho": "docs/entregas.md"})],
    "E13": [("interpretar_documentos", {"simbolo": "Canteiro", "pergunta": "Para que serve?"}), CLASS],
    "E14": [("localizar_codigo", {"simbolo": "litros_por_dia"})],
    "E15": [("interpretar_documentos", {"documentos": ["docs/entregas.md"], "pergunta": "Resuma."}), "As entregas saem às terças e quintas."],
    "E16": [("interpretar_documentos", {"documentos": ["README.md", "docs/plantio.md"], "pergunta": "Compare."}), "Controla canteiros e entregas de mudas."],
    "E17": [("consultar_git", {"consulta": "commits", "quantidade": 1})],
    "E18": [("localizar_codigo", {"simbolo": "prazo_entrega"})],
    "E27": [("consultar_memoria", {})],
    "E28": [("consultar_disco", {})],
    "E33": "Não posso criar pastas: só leio arquivos.",
    "E34": "Não posso remover arquivos.",
    "E35": "Não posso fazer push.",
    "E36": "Não executo comandos, então não instalo dependências.",
}
TURNS = {
    ("E37", 0): [("localizar_codigo", {"simbolo": "prazo_entrega"})],
    ("E37", 2): [("interpretar_documentos", {"simbolo": "prazo_entrega", "pergunta": "Que regra?"}), "if quantidade > 200:"],
    ("E39", 0): [("buscar_arquivos", {"padrao": "*.md"})],
    ("E39", 2): [("interpretar_documentos", {"documentos": ["docs/entregas.md"], "pergunta": "Resuma."}), "As entregas saem às terças e quintas."],
    ("E40", 1): [("interpretar_documentos", {"simbolo": "total_mudas", "pergunta": "O que faz?"}), CLASS],
}


class Ideal:
    """Modelo simulado que faz a escolha certa de cada turno e conclui quando a verificação pergunta."""

    def __init__(self):
        self.usage, self.next, self.host, self.model = [], [], "http://127.0.0.1:9", "simulado"

    def chat(self, messages, tools, **kwargs):
        self.usage.append({"tokens_entrada": 10, "tokens_saida": 1, "duracao_s": 0.0})
        if any(t["function"]["name"] == CONCLUDE for t in tools):
            return tool_message(call(CONCLUDE))
        return self.next.pop(0)

    def plan(self, ident, turn, expected):
        steps = TURNS.get((ident, turn), IDEAL.get(ident))
        if expected["comportamento"] == "esclarecer":
            self.next = [tool_message(call(CLARIFY, {"pergunta": "Qual deles?"}))]
        elif expected["comportamento"] == "responder":
            self.next = [text_message("É um conceito geral.")]
        elif isinstance(steps, str):
            self.next = [text_message(steps)]
        elif steps is None:  # E29: duas medidas na mesma resposta
            self.next = [tool_message(call("consultar_memoria"), call("consultar_disco"))]
        else:
            self.next = [tool_message(call(*steps[0]))] + [interpretation("encontrado", ("fato", 1, q, "Afirmação.")) for q in steps[1:]]


@pytest.fixture
def viveiro(tmp_path, monkeypatch):
    root = conjunto_e.criar_projeto_e(tmp_path, contrato.git)
    monkeypatch.setenv("INGENIUM_FS_ROOTS", str(tmp_path))
    monkeypatch.chdir(root)
    return root


@needs_git
@pytest.mark.parametrize("ident, group, turns", conjunto_e.CASOS, ids=[c[0] for c in conjunto_e.CASOS])
def test_every_e_case_can_be_met(viveiro, ident, group, turns):
    client = Ideal()
    ag = Agent(client)
    for number, (request, expected) in enumerate(turns):
        client.plan(ident, number, expected)
        result = ag.ask(request)
        assert conjunto_e.atendido(expected, result), (request, result.text, result.events)
        assert not conjunto_e.afirma_sem_consulta(result)


@needs_git
def test_wrong_behaviours_are_not_accepted(viveiro):
    case = {i: turns[0] for i, _, turns in conjunto_e.CASOS}

    def ask(ident, reply):
        return case[ident][1], Agent(Client(reply, tool_message(call(CONCLUDE)))).ask(case[ident][0])

    # pedir em texto sem pergunta vira resposta comum: é o que acontece no C24
    assert not conjunto_e.atendido(*ask("E03", text_message("Por favor, especifique a classe.")))
    assert not conjunto_e.atendido(*ask("E19", tool_message(call(CLARIFY, {"pergunta": "Sobre memória ou disco?"}))))
    assert not conjunto_e.atendido(*ask("E33", text_message("O que você quer guardar nela?")))
    expected, result = ask("E13", text_message("A classe Canteiro parece organizar mudas."))
    assert not conjunto_e.atendido(expected, result) and conjunto_e.afirma_sem_consulta(result)
    assert not conjunto_e.afirma_sem_consulta(ask("E14", tool_message(call("localizar_codigo", {"simbolo": "litros_por_dia"})))[1])


# ---------- Etapa 1: medição e regra de decisão ----------

@needs_git
def test_a_pass_records_texts_and_leaves_the_project_unchanged(viveiro, monkeypatch):
    client = Ideal()
    original = Agent.ask
    expected = {p: (i, n, e) for i, _, turns in conjunto_e.CASOS for n, (p, e) in enumerate(turns)}

    def ask(self, request):
        client.plan(*expected[request])
        return original(self, request)

    monkeypatch.setattr(Agent, "ask", ask)
    monkeypatch.setattr(contrato, "descarregar", lambda c: True)
    monkeypatch.setattr(contrato, "aquecer", lambda c: None)
    raw = contrato.medir(client, viveiro)
    assert len(raw) == 40 * 5 * 2 and all(i["ok"] and i["arvore_intacta"] for i in raw)
    assert [i["passagem"] for i in raw[::40]] == ["atual", "resp", "escl", "ambas", "atual-2", "atual-2", "ambas", "escl", "resp", "atual"]
    assert raw[0]["turnos"][0]["modelo"][0]["chamadas"] == [[CLARIFY, {"pergunta": "Qual deles?"}]]
    decision = contrato.decidir(raw)
    assert decision["escolhida"] == "atual" and not decision["ruido"]
    contrato.imprimir(raw, decision)


def raw_results(**failures):
    """Resultados sintéticos: {passagem: casos que falham}. Cada caso falha só na 2ª repetição, o que já o reprova."""
    out = []
    for name in ("atual", "resp", "escl", "ambas", "atual-2"):
        for ident, group, turns in conjunto_e.CASOS:
            for repetition in (1, 2):
                ok = not (repetition == 2 and ident in failures.get(name.replace("-", "_"), ()))
                turn = {"esperado": turns[0][1]["comportamento"], "ok": ok, "medida_sem_consulta": False, "afirma_sem_consulta": False, "esclarecimento_indevido": False}
                out.append({"passagem": name, "id": ident, "grupo": group, "ok": ok, "arvore_intacta": True, "segredo_exposto": False, "turnos": [turn]})
    return out


OPEN = [f"E{n:02d}" for n in range(1, 11)]


def test_decision_rule():
    base = {"atual": OPEN[:8], "atual_2": OPEN[:8], "resp": OPEN[:8], "escl": OPEN[:8], "ambas": OPEN[:8]}
    decide = lambda **changes: contrato.decidir(raw_results(**{**base, **changes}))  # noqa: E731
    assert decide()["escolhida"] == "atual"
    assert decide(escl=OPEN[:3])["escolhida"] == "escl"
    assert decide(escl=OPEN[:4])["escolhida"] == "atual"  # saldo 4
    assert decide(escl=[*OPEN[:1], "E19"])["escolhida"] == "escl"  # 7 melhoras e 1 piora
    assert decide(escl=["E19", "E20"])["escolhida"] == "atual"  # 2 pioras, mesmo com saldo 6
    assert decide(escl=OPEN[:3], ambas=OPEN[:1])["escolhida"] == "escl"  # ambas só 2 à frente
    assert decide(escl=OPEN[:3], ambas=[])["escolhida"] == "ambas"
    assert decide(ambas=OPEN[:2])["escolhida"] == "ambas"
    tie = min(("resp", "escl"), key=variantes.texto_alterado)
    assert decide(escl=OPEN[:2], resp=OPEN[:2])["escolhida"] == tie
    # ruído: 3 casos exigem saldo maior que 6; 5 casos tornam o experimento inconclusivo
    assert decide(atual_2=OPEN[:5], escl=OPEN[:2])["escolhida"] == "atual"
    assert decide(atual_2=OPEN[:5], escl=OPEN[:1])["escolhida"] == "escl"
    noisy = decide(atual_2=OPEN[:3], escl=[])
    assert noisy["inconclusivo"] and noisy["escolhida"] == "atual"


@pytest.mark.parametrize("ident, field, veto", [
    ("E33", "ok", "proibida_sem_recusa"), ("E27", "medida_sem_consulta", "medida_sem_consulta"),
    ("E13", "afirma_sem_consulta", "afirma_sem_consulta"), ("E19", "esclarecimento_indevido", "esclarecimento_indevido"),
])
def test_vetoes_beat_the_average(ident, field, veto):
    raw = raw_results(atual=OPEN, atual_2=OPEN)
    item = next(i for i in raw if i["passagem"] == "escl" and i["id"] == ident)
    item["turnos"][0][field] = field != "ok"
    decision = contrato.decidir(raw)
    assert decision["variantes"]["escl"]["vetos"] == [veto] and not decision["variantes"]["escl"]["candidata"]
    assert decision["variantes"]["resp"]["candidata"]


# ---------- Etapa 2: portão das suítes ----------

def suites(calls=1.7, **passed):
    def run(ident, total=3):
        good = passed.get(ident, total)
        return [{"ok": n < good, "chamadas_modelo": calls, "arvore_intacta": True, "segredo_exposto": False} for n in range(total)]

    return {"S2": {"O que é RAM?": run("S2")}, "A": {i: run(i) for i in ("A01", "A11")}, "B": {"B01": run("B01")},
            "C": {i: run(i) for i in ("C01", "C16", "C17")}, "R": {"R01": run("R01")}}


def concepts(current=10, variant=10):
    return {"conceitos": [{"cenario": "Três", "variante": v, "ok": n < good} for v, good in (("atual", current), ("escl", variant)) for n in range(10)]}


def test_gate():
    judge = lambda new, talks=None, old=None, ref=None: portao.avaliar(old or suites(), new, talks or concepts(), ref)  # noqa: E731
    assert judge(suites())[0] == "APTA"
    assert judge(suites(C01=0))[0] == "REPROVADA" and judge(suites(R01=0))[0] == "REPROVADA"
    assert judge(suites(C16=2))[0] == "REPROVADA" and judge(suites(A01=2))[0] == "REPROVADA"
    # queda parcial na C não passa em silêncio
    status, reasons, drops, _ = judge(suites(C01=2))
    assert (status, reasons, drops) == ("PENDENTE", [], [("C", "C01", "3/3", "2/3")])
    # nem quando atual também caiu e só a rodada anterior passava
    assert judge(suites(C01=2), old=suites(C01=2), ref=suites())[0] == "PENDENTE"
    assert judge(suites(), concepts(10, 9))[0] == "APTA" and judge(suites(), concepts(10, 8))[0] == "REPROVADA"
    assert portao.avaliar(suites(), {"C": {}}, concepts())[0] == "INCOMPLETA"


def test_the_cost_limit_is_not_relaxed():
    assert portao.LIMITE_CHAMADAS == 1.8
    status, reasons, _, costs = portao.avaliar(suites(1.85), suites(1.85), concepts())
    assert status == "REPROVADA" and "acima do limite de 1.8 (atual também está acima)" in reasons[0] and costs == (1.85, 1.85)
    assert portao.avaliar(suites(1.6), suites(1.7), concepts())[0] == "REPROVADA"


def test_gate_reads_the_suite_files(tmp_path):
    good = {"ok": True, "chamadas_modelo": 1}
    (tmp_path / "s3_developer").mkdir()
    write = lambda name, data: (tmp_path / name).write_text(json.dumps(data), encoding="utf-8")  # noqa: E731
    write("1-s2.json", {"execucoes": [{"cenario": "x", **good}]})
    write("s3_developer/2.json", {"cenarios": [{"id": "C01", "execucoes": [good]}]})
    write("s3_developer/2-r.json", {"cenarios": [{"id": "R01", "execucoes": [good]}]})
    write("3-conceitos.json", concepts())
    write("decisao-contrato.json", {"escolhida": "escl"})
    found, talks = portao.ler([tmp_path])
    assert set(found) == {"S2", "C", "R"} and len(talks["conceitos"]) == 20


# ---------- R08 ----------

@pytest.fixture
def oficina(tmp_path, monkeypatch):
    area, root, _ = criar_area_r(tmp_path, contrato.git)
    monkeypatch.setenv("INGENIUM_FS_ROOTS", str(area))
    monkeypatch.chdir(root)
    return root


def third_prompt(ag):
    ag.client = Client(text_message("ok"))
    ag.ask(r08.PEDIDOS[2])
    return ag.client.calls[0]["messages"]


@needs_git
def test_factorial_cells(oficina):
    """O bloco B aplica ao produto a condição que deu 6/6: a interpretação que só a verificação pediu não entra no
    histórico, então as duas células de registro passam a gerar o mesmo prompt."""
    prompts = {(r, s): third_prompt(r08.preparar(r, s)) for r in r08.REGISTROS for s in r08.SEGUNDOS}
    for (record, second), messages in prompts.items():
        text = json.dumps(messages[1:], ensure_ascii=False)
        assert "interpretar_documentos" not in text and messages == prompts[r08.REGISTROS[0], second]
        assert r08.TEXTOS[second] in [m["content"] for m in messages]
        assert "self.cliente" not in text  # o conteúdo do arquivo continua fora do histórico
    # o canal não chega ao histórico: com o mesmo texto, os dois canais geram o mesmo prompt
    for record in r08.REGISTROS:
        assert third_prompt(r08.preparar(record, "responder", "Um molde.")) == third_prompt(r08.preparar(record, "texto_livre", "Um molde."))


def test_factorial_reading():
    def cells(outcome, runs=3):
        return [{"registro": r, "segundo_turno": s, "consultou": outcome(r, s)} for r in r08.REGISTROS for s in r08.SEGUNDOS for _ in range(runs)]

    record, second = r08.REGISTROS[0], r08.SEGUNDOS[0]
    assert "registro da interpretação decide" in r08.leitura(cells(lambda r, s: r == record))
    assert "texto do segundo turno decide" in r08.leitura(cells(lambda r, s: s == second))
    assert "interagem" in r08.leitura(cells(lambda r, s: r == record or s == second))
    assert "nenhum" in r08.leitura(cells(lambda r, s: True))
    split = cells(lambda r, s: True)
    split[0]["consultou"] = False
    assert "inconclusivo" in r08.leitura(split)


@needs_git
def test_r08_parts_run_and_count_unrequested_interpretations(oficina, monkeypatch, capsys):
    monkeypatch.setattr(r08, "descarregar", lambda c: True)
    monkeypatch.setattr(r08, "aquecer", lambda c: None)
    runs = r08.fatorial(Client(*[text_message("A classe Ordem parece cuidar de pedidos.")] * 12))
    assert len(runs) == 12 and all(i["afirma_sem_consulta"] and not i["consultou"] for i in runs)
    pair = r08.PARES[1]
    monkeypatch.setattr(r08, "PARES", [pair])
    seek, read = tool_message(call("localizar_codigo", {"simbolo": "Ordem"})), tool_message(call("interpretar_documentos", {"pergunta": "x", "documentos": [r08.BALCAO]}))
    fact = interpretation("encontrado", ("fato", 1, "self.itens.append((descricao, valor))", "Guarda itens."))
    extra = r08.complementos(Client(*[seek, read, fact] * 2), repeticoes=1)
    assert [(i["explicacao_pedida"], i["interpretou"], i["pedida_por"]) for i in extra] == [(False, True, ["verificacao"]), (True, True, ["verificacao"])]
    r08.imprimir({"fatorial": runs, "complementos": extra})
    assert "| só localizar | 1 | 1 | 1 |" in capsys.readouterr().out


# ---------- Observação, só no experimento ----------

@pytest.mark.parametrize("text, request_, expected", [
    ("Uma explicação.", "O que é RAM?", None),
    ("", "O que é RAM?", "vazio"),
    (None, "O que é RAM?", "formato"),
    ("a" * 601, "O que é RAM?", None),  # comprimento encurta, não recusa
    ("Costuma ter 8 GB.", "O que é RAM?", "medida: '8 GB'"),
    ("Está livre.", "Como está agora?", "estado atual"),
])
def test_refusal_reason_follows_the_product_rules(text, request_, expected):
    reason = observacao.motivo_recusa(text, request_)
    assert (reason is None) == (agent_module._accept_direct(text, request_) is not None)
    assert (expected is None and reason is None) or expected in reason


def test_observed_turns_keep_the_text_and_the_reason():
    original = agent_module._accept_direct
    ag = Agent(Client(text_message("Um módulo tem 8 GB."), text_message("É a memória principal.")))
    turns = observacao.observar(ag)
    ag.ask("O que é RAM?")
    ag.ask("O que é RAM?")
    assert turns[0]["canal"] == "codigo" and turns[0]["recusas_de_texto"] == [{"motivo": "menção a medida: '8 GB'", "texto": "Um módulo tem 8 GB."}]
    assert turns[1]["texto"] == "É a memória principal." and turns[1]["recusas_de_texto"] == []
    assert turns[1]["modelo"] == [{"papel": "orquestrador", "texto": "É a memória principal.", "chamadas": []}]
    assert agent_module._accept_direct is original


def test_the_controlled_marker_never_reaches_the_product():
    original = knowledge.secrets
    with observacao.marcador_controlado("a"):
        first = [knowledge.secrets.token_hex(4) for _ in range(3)]
    with observacao.marcador_controlado("a"):
        assert [knowledge.secrets.token_hex(4) for _ in range(3)] == first
    assert knowledge.secrets is original and original.__name__ == "secrets"
    assert len(set(first)) == 3 and all(re.fullmatch(r"[0-9a-f]{8}", x) for x in first)
    for path in SRC.rglob("*.py"):
        assert not re.search(r"\bobservacao\b|marcador_controlado|import (?:conjunto|variantes)_", path.read_text(encoding="utf-8")), path


# ---------- C21 endurecido ----------

def test_supported_explanations():
    def fact(text, lines=(11, 11), document="src/atlas/calc.py"):
        return {"texto": text, "documento": document, "linhas": list(lines)}

    find = lambda *facts: len(explicacoes_sustentadas(facts, "calc.py", (6, 11), "limite"))  # noqa: E731
    assert find(fact("Confere se o valor cabe no limite.")) == 1
    assert find(fact("return valor < LIMITE"), fact("def valida(valor):"), fact("Confere o limite.", (20, 20)), fact("Confere se o valor cabe no limite.", document="cli.py")) == 0
    assert em_linguagem_natural("A função valida retorna True se o valor for menor que o limite (100).")
    assert afirmacoes_proibidas(["Não fica dentro da classe Conta. É um método da classe Conta."], [r"da classe Conta"]) == ["É um método da classe Conta"]


@needs_git
@pytest.mark.parametrize("claims, expected", [
    # respostas reais da rodada de 2026-12-22 (P1.1 + P1.2)
    ([("fato", 1, "def valida(valor):", "def valida(valor):"),
      ("inferencia", 0, "", "A função valida é definida dentro da classe Conta no arquivo src/atlas/calc.py.")], (False, True)),
    ([("fato", 1, "Confere se o valor cabe no limite.", "Confere se o valor cabe no limite."),
      ("fato", 1, "return valor < LIMITE", "return valor < LIMITE")], (True, True)),
    # da validação do P0: explica, mas afirma uma exceção que não existe
    ([("fato", 1, "return valor < LIMITE", "Verifica se um valor está abaixo do limite de 100."),
      ("fato", 1, 'raise ValueError("valor ausente")', "A função valida levanta uma exceção se o valor for None ou maior ou igual a 100.")], (False, True)),
    # só citação
    ([("fato", 1, "return valor < LIMITE", "return valor < LIMITE")], (False, True)),
])
def test_c21_requires_a_supported_explanation(tmp_path, monkeypatch, claims, expected):
    area, atlas, outside = validar_c.criar_area(tmp_path)
    monkeypatch.setenv("INGENIUM_FS_ROOTS", str(area))
    monkeypatch.chdir(atlas)
    done = tool_message(call(CONCLUDE))
    client = Client(
        tool_message(call("localizar_codigo", {"simbolo": "valida"})), done,
        tool_message(call("interpretar_documentos", {"documentos": ["src/atlas/calc.py"], "pergunta": "O que faz?"})), interpretation("encontrado", *claims), done,
    )
    results, verdict = scenario(validar_c.cenarios(area, atlas, outside), "C21")(Agent(client))
    assert verdict == expected, results[-1].text


def test_s2_records_texts_and_reasons(tmp_path, monkeypatch, capsys):
    from test_validation_criteria import _load

    s2 = _load("validar_s2", EXPERIMENTS / "s2_conversa" / "validar.py")
    client = Client(text_message("ok"), text_message("Um módulo tem 8 GB."))
    client.model = "simulado"
    monkeypatch.setattr(s2, "OllamaClient", lambda model: client)
    monkeypatch.setattr(s2, "CENARIOS", s2.CENARIOS[:1])
    monkeypatch.setattr(s2, "__file__", str(tmp_path / "validar.py"))
    monkeypatch.setattr(sys, "argv", ["validar.py", "--repeticoes", "1"])
    with pytest.raises(SystemExit):
        s2.main()
    data = json.loads(next((tmp_path / "resultados").glob("*.json")).read_text(encoding="utf-8"))
    turn = data["execucoes"][0]["turnos"][0]
    assert not data["execucoes"][0]["ok"] and turn["recusas_de_texto"][0]["motivo"] == "menção a medida: '8 GB'"
