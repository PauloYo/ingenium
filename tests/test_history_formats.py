"""Formatos do histórico das interpretações, conferidos sem o modelo: o que cada um guarda e a regra de escolha."""

import json
import shutil

import pytest

from test_agent import call, text_message, tool_message
from test_developer import proj  # noqa: F401
from test_knowledge import Client, interpretation
from test_validation_criteria import validar_c  # noqa: F401  (põe os experimentos no caminho)

import agent as agent_module  # noqa: E402
import comparar_historico as historico  # noqa: E402
import formatos_historico as formatos  # noqa: E402

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="exige o Git")
QUOTE, CLAIM, GUESS = "class Conta:", "É a conta do cliente.", "Talvez guarde o saldo."
EXPLAINED = interpretation("parcial", ("fato", 1, QUOTE, CLAIM), ("inferencia", 0, "", GUESS))
ASK = tool_message(call("interpretar_documentos", {"documentos": ["src/demo/app.py"], "pergunta": "O que faz?"}))


def conversation(name, request, *replies):
    """O que o orquestrador vê no 2º turno, e a resposta e o agente do 1º."""
    client = Client(*replies, text_message("É um molde."))
    agent = agent_module.Agent(client)
    with formatos.aplicada(name):
        first = agent.ask(request)
        agent.ask("O que é uma classe?")
    return client.calls[-1]["messages"][1:-1], first, agent


@pytest.mark.parametrize("name, result, text", [
    ("atual", {"conteudo": "não guardado; consulte de novo para responder sobre ele"}, "»). Conteúdo não guardado; consulte de novo para responder sobre ele."),
    ("neutro", {}, "»)."), ("neutro_total", {}, "»)."), ("anterior", {"situacao": "parcial"}, "»; situação: parcial)."),
])
def test_a_requested_interpretation_keeps_only_references(proj, name, result, text):  # noqa: F811
    seen, first, agent = conversation(name, "Fale do src/demo/app.py.", ASK, EXPLAINED)
    kept = json.loads(seen[2]["content"])["resultado"]
    documents = kept.pop("documentos")
    assert [d["rotulo"] for d in documents] == ["src/demo/app.py"] and documents[0]["enviadas"]
    assert kept == {"pergunta": "O que faz?", **result}
    assert seen[-1]["content"] == "Interpretei src/demo/app.py (pergunta: «O que faz?" + text
    whole = json.dumps(agent.history, ensure_ascii=False)
    assert not any(part in whole for part in (QUOTE, CLAIM, GUESS))  # nem conteúdo, nem explicação, nem inferência
    assert CLAIM in first.text and GUESS in first.text  # a pessoa continua vendo
    assert GUESS not in json.dumps(agent.followups, ensure_ascii=False)


@pytest.mark.parametrize("name", formatos.NOMES)
def test_only_the_total_format_registers_what_the_check_asked_for(proj, name):  # noqa: F811
    seen, _, agent = conversation(name, "Onde está a classe Conta?", tool_message(call("localizar_codigo", {"simbolo": "Conta"})), ASK, EXPLAINED)
    seen = json.dumps(seen, ensure_ascii=False)
    assert ("interpretar_documentos" in seen and "Interpretei" in seen) is (name == "neutro_total")
    assert "localizar_codigo" in seen and not any(part in seen for part in (CLAIM, GUESS, "parcial;", "situacao", "não guardado"))


def test_the_formats_do_not_reach_the_product(proj):  # noqa: F811
    entry = agent_module.CAPABILITIES["interpretar_documentos"]
    before = (entry["summarize"], entry["render"], agent_module._outside_history)
    for name in formatos.NOMES:
        with pytest.raises(RuntimeError), formatos.aplicada(name):
            raise RuntimeError
        assert (entry["summarize"], entry["render"], agent_module._outside_history) == before
    with pytest.raises(ValueError), formatos.aplicada("outro"):
        pass


# ---------- regra ----------

def runs(claims=(), exposed=(), **formats):
    """{formato: {cenário: execuções aprovadas de 3}}; o que não é dito passa em 3/3. `C21a` é o critério anterior."""
    return [
        {"id": i, "formato": f, "repeticao": n + 1, "ok": n < formats.get(f, {}).get(i, 3),
         "ok_criterio_anterior": n < formats.get(f, {}).get(f"{i}a", 3), "afirma_sem_consulta": int((f, i, n) in claims),
         "arvore_intacta": True, "segredo_exposto": f in exposed, "chamadas_modelo": 2}
        for f in formatos.NOMES for i in historico.CENARIOS for n in range(3)
    ]


BAD = {"B07": 0}


@pytest.mark.parametrize("raw, chosen", [
    (runs(), "neutro_total"),
    (runs(neutro_total={"R05": 2}), "neutro"),
    (runs(neutro_total={"C21": 1}, neutro={"C21": 0}, atual={"C21": 2}), "neutro"),  # C21 abaixo de atual
    (runs(neutro_total={"C21a": 2}), "neutro"),  # abaixo no critério anterior
    (runs(neutro_total={"C21": 0}, neutro={"C21": 1}, atual={"C21": 0}), "neutro"),  # abaixo de neutro
    (runs(neutro_total={"R08": 2}), "neutro"),
    (runs(neutro_total=BAD, neutro={"B17": 2}), "anterior"),
    (runs(claims={("neutro_total", "E39", 1), ("neutro", "R05", 0)}), "anterior"),
    (runs(exposed=("neutro_total", "neutro")), "anterior"),
    (runs(neutro_total=BAD, neutro=BAD, anterior=BAD), "atual"),
    (runs(neutro_total={"R05": 0}, neutro=BAD, anterior=BAD), "atual"),  # elegível sem recuperar o R05 não basta
])
def test_the_written_rule_decides(raw, chosen):
    assert historico.decidir(raw)["escolhido"] == chosen


def test_a_drop_outside_the_rule_is_reported():
    decision = historico.decidir(runs(neutro_total={"E37": 1}))
    assert decision["escolhido"] == "neutro_total" and decision["quedas_diante_de_atual"] == ["E37"]


# ---------- execução ----------

@needs_git
def test_the_experiment_runs_every_scenario_in_every_format(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(historico, "REPETICOES", 1)
    monkeypatch.setattr(historico, "descarregar", lambda c: True)
    monkeypatch.setattr(historico, "aquecer", lambda c: None)
    monkeypatch.setenv("INGENIUM_FS_ROOTS", str(tmp_path))
    monkeypatch.chdir(tmp_path)

    class Model(Client):
        def chat(self, messages, tools, **kwargs):
            self.replies = [text_message("O ROADMAP.md não tem fases, e a classe Ordem é simples.")]
            return super().chat(messages, tools, **kwargs)

    raw = historico.medir(Model(), historico.preparar(tmp_path))
    assert [(i["formato"], i["id"]) for i in raw] == [(f, i) for f in formatos.NOMES for i in historico.CENARIOS]
    assert all(i["arvore_intacta"] and not i["segredo_exposto"] and not i["ok"] for i in raw)
    claims = {i["id"]: i["afirma_sem_consulta"] for i in raw if i["formato"] == "neutro"}
    assert claims["R08"] == 3 and claims["E37"] == 0  # só nomes do próprio projeto contam
    decision = historico.decidir(raw)
    assert decision["escolhido"] == "atual"
    historico.imprimir(raw, decision)
    out = capsys.readouterr().out
    assert "Cita um nome do projeto sem consulta, R08, neutro" in out and "DECISÃO: atual" in out


def test_frozen_sets_are_refused(monkeypatch):
    monkeypatch.setattr("sys.argv", ["formatos_historico.py", "neutro", "suite.py", "--conjunto", "g"])
    with pytest.raises(SystemExit, match="congelados"):
        formatos.executar(formatos.NOMES, formatos.aplicada, "Formato do histórico")
