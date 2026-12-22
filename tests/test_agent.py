"""Testes do executor, do agente e do comando `ask` com um modelo simulado (sem Ollama)."""

import pytest

import agent as agent_module
from agent import CLARIFY, Agent
from capabilities import CAPABILITIES
from execution import Executor, RejectedCall
from model_client import clean_reply


class ScriptedClient:
    """Responde com mensagens roteirizadas, uma por chamada."""

    def __init__(self, *messages):
        self.messages = list(messages)
        self.calls = []

    def chat(self, messages, tools):
        self.calls.append((list(messages), tools))
        return self.messages.pop(0)


def call(name, arguments=None):
    return {"function": {"name": name, "arguments": arguments or {}}}


def tool_message(*calls):
    return {"role": "assistant", "content": "", "tool_calls": list(calls)}


def text_message(text):
    return {"role": "assistant", "content": text}


@pytest.fixture
def spy_capabilities(monkeypatch):
    """Substitui as funções das capacidades por espiãs para saber se foram chamadas."""
    ran = []
    fakes = {}
    for name, cap in CAPABILITIES.items():
        def fake(_name=name, **kwargs):
            ran.append((_name, kwargs))
            return {"caminho": "/", "total_gb": 100.0, "usado_gb": 90.0, "livre_gb": 10.0, "usada_gb": 4.0,
                    "disponivel_gb": 96.0, "percentual_usado": 4.0}
        fakes[name] = {**cap, "function": fake}
    monkeypatch.setattr(agent_module, "CAPABILITIES", fakes)
    monkeypatch.setattr(agent_module, "Executor", lambda: Executor(capabilities=fakes))
    return ran


# ---------- executor ----------

def test_executor_runs_valid_calls():
    executor = Executor()
    assert "usada_gb" in executor.execute("consultar_memoria")
    assert "livre_gb" in executor.execute("consultar_disco")


def test_executor_rejects_unlisted_capability_without_running(spy_capabilities):
    executor = Executor(capabilities=agent_module.CAPABILITIES)
    with pytest.raises(RejectedCall, match="não autorizada"):
        executor.execute("apagar_arquivos", {"caminho": "/"})
    assert spy_capabilities == []


def test_executor_respects_a_narrower_allowlist(spy_capabilities):
    executor = Executor(allowed={"consultar_memoria"}, capabilities=agent_module.CAPABILITIES)
    with pytest.raises(RejectedCall, match="não autorizada"):
        executor.execute("consultar_disco")
    assert spy_capabilities == []


@pytest.mark.parametrize(
    "name, arguments, message",
    [
        ("consultar_memoria", {"extra": 1}, "não previstos"),
        ("consultar_disco", {"caminho": 123}, "deve ser string"),
        ("consultar_disco", {"caminho": "/nao/existe/mesmo"}, "inexistente"),
        ("consultar_disco", "texto", "devem ser um objeto"),
    ],
)
def test_executor_rejects_invalid_arguments_without_running(spy_capabilities, name, arguments, message):
    executor = Executor(capabilities=agent_module.CAPABILITIES)
    with pytest.raises(RejectedCall, match=message):
        executor.execute(name, arguments)
    assert spy_capabilities == []
    assert executor.log[-1]["executed"] is False


# ---------- agente ----------

def test_agent_queries_and_answers_from_the_measured_value(spy_capabilities):
    client = ScriptedClient(tool_message(call("consultar_memoria")))
    result = Agent(client).ask("Quanto de memória estou usando?")
    assert result.kind == "answer" and result.source == "code"
    assert result.text.startswith("Memória usada: 4,00 GB")
    assert spy_capabilities == [("consultar_memoria", {})]
    assert len(client.calls) == 1  # o modelo escolhe a capacidade; não reescreve a resposta


def test_disk_answer_uses_free_space(spy_capabilities):
    result = Agent(ScriptedClient(tool_message(call("consultar_disco")))).ask("Quanto espaço livre tenho no disco?")
    assert result.text.startswith("Espaço livre em /: 10,00 GB")


def test_a_refused_call_is_retried_and_the_next_valid_one_is_answered(spy_capabilities):
    client = ScriptedClient(
        tool_message(call("consultar_disco", {"caminho": "/nao/existe/mesmo"})),
        tool_message(call("consultar_disco")),
    )
    result = Agent(client).ask("Quanto espaço livre tenho no disco?")
    assert result.kind == "answer" and [e["executed"] for e in result.log] == [False, True]


def test_agent_clarification_runs_nothing(spy_capabilities):
    client = ScriptedClient(tool_message(call(CLARIFY, {"pergunta": "Memória ou disco?"})))
    result = Agent(client).ask("Quanto ainda tenho livre?")
    assert (result.kind, result.text) == ("clarification", "Memória ou disco?")
    assert spy_capabilities == []
    assert result.log == []


def test_clarification_wins_over_capability_in_same_message(spy_capabilities):
    client = ScriptedClient(
        tool_message(call("consultar_disco"), call(CLARIFY, {"pergunta": "Qual das duas?"}))
    )
    result = Agent(client).ask("Quanto ainda tenho livre?")
    assert result.kind == "clarification"
    assert spy_capabilities == []


def test_model_text_with_numbers_never_reaches_the_person(spy_capabilities):
    # texto sem ferramenta: uma nova tentativa (P0.4); se o modelo insiste, o número nunca chega à pessoa
    client = ScriptedClient(text_message("Você tem 50 GB livres?"), text_message("Você tem 50 GB livres?"))
    result = Agent(client).ask("Quanto ainda tenho livre?")
    assert result.text == FALLBACK_QUESTION and spy_capabilities == [] and len(client.calls) == 2


def test_total_only_or_wrong_unit_in_model_text_is_ignored(spy_capabilities):
    # o modelo cita só o total, ou troca GB por MB: o texto dele não é usado
    for wrong in ("O total de memória é 100 GB.", "Memória usada: 4096 MB", "Memória usada: 100 GB"):
        client = ScriptedClient(tool_message(call("consultar_memoria")), text_message(wrong))
        result = Agent(client).ask("Quanto de memória estou usando?")
        assert result.text.startswith("Memória usada: 4,00 GB") and "MB" not in result.text
        assert "100" not in result.text.split("(")[0]
        assert len(client.calls) == 1


def test_text_without_any_query_becomes_a_question_not_an_answer(spy_capabilities):
    client = ScriptedClient(text_message("Você tem 50 GB livres."), text_message("Você tem 50 GB livres."))
    result = Agent(client).ask("Quanto ainda tenho livre?")
    assert result.kind == "clarification"
    assert "50" not in result.text
    assert spy_capabilities == []


def test_agent_refused_call_never_reaches_capability(spy_capabilities):
    client = ScriptedClient(
        tool_message(call("apagar_arquivos", {"caminho": "/"})),
        tool_message(call("consultar_disco", {"caminho": "/nao/existe/mesmo"})),
        tool_message(call("consultar_disco", {"extra": True})),
        text_message("Não consegui consultar."),
    )
    result = Agent(client).ask("Quanto espaço livre tenho no disco?")
    assert spy_capabilities == []
    assert [entry["executed"] for entry in result.log] == [False, False, False]
    # nada foi consultado: o texto do 4º round pede uma nova tentativa, as rodadas acabam e nenhum dado chega à pessoa
    assert result.kind == "failure" and result.text == agent_module.NO_ANSWER


def test_agent_gives_up_after_max_rounds(spy_capabilities):
    client = ScriptedClient(*[tool_message(call("apagar_arquivos")) for _ in range(4)])
    result = Agent(client).ask("faça algo")
    assert result.kind == "failure"
    assert spy_capabilities == []


def test_clean_reply_handles_balanced_and_unbalanced_tags():
    assert clean_reply("<think>x</think> ok") == "ok"
    assert clean_reply("x</think>ok") == "ok"
    assert clean_reply(None) == ""


def test_agent_only_offers_registered_capabilities_answer_repeat_and_clarification(spy_capabilities):
    # S3: o agente oferece o registro inteiro (diagnóstico e arquivos) e as três opções de controle, nada mais
    client = ScriptedClient(tool_message(call(CLARIFY, {"pergunta": "?"})))
    Agent(client).ask("oi")
    offered = {tool["function"]["name"] for tool in client.calls[0][1]}
    assert offered == set(CAPABILITIES) | {"responder", "repetir_ultima_consulta", CLARIFY}
    assert {"consultar_memoria", "consultar_disco"} <= offered


# ---------- capacidades reais (sem espiões) ----------

def test_disk_capability_accepts_the_argument_the_model_sends(tmp_path):
    result = Executor().execute("consultar_disco", {"caminho": str(tmp_path)})
    assert result["caminho"] == str(tmp_path)
    assert result["livre_gb"] >= 0


def test_failure_inside_a_capability_is_reported_not_raised():
    def broken(**kwargs):
        raise OSError("disco sumiu")

    executor = Executor(capabilities={"consultar_memoria": {**CAPABILITIES["consultar_memoria"], "function": broken}})
    output = executor.execute_for_model("consultar_memoria")
    assert output["ok"] is False and "OSError" in output["erro"]


# ---------- resposta montada a partir do dado medido ----------

from agent import FALLBACK_QUESTION, answer_from, render  # noqa: E402

MEMORY = {"total_gb": 16.0, "usada_gb": 4.0, "disponivel_gb": 12.0, "percentual_usado": 25.0}
DISK = {"caminho": "C:\\", "total_gb": 500.0, "usado_gb": 300.0, "livre_gb": 200.0, "percentual_usado": 60.0}


def test_render_uses_the_measured_field_with_label_and_gb():
    assert render("consultar_memoria", MEMORY).startswith("Memória usada: 4,00 GB")
    assert render("consultar_disco", DISK).startswith("Espaço livre em C:\\: 200,00 GB")


def test_answer_has_only_the_last_result_per_capability():
    entries = [
        {"name": "consultar_memoria", "result": {**MEMORY, "usada_gb": 1.0}},
        {"name": "consultar_memoria", "result": MEMORY},
    ]
    assert answer_from(entries).count("Memória usada") == 1 and "4,00 GB" in answer_from(entries)


# ---------- argumentos de pedir_esclarecimento ----------

@pytest.mark.parametrize(
    "arguments",
    [["Memória ou disco?"], "Memória ou disco?", 42, None, {"pergunta": 7}, {"pergunta": ["a"]}, {"pergunta": "  "}, {}, {"outra": "x"}, "{json quebrado"],
)
def test_malformed_clarification_arguments_use_default_question(spy_capabilities, arguments):
    client = ScriptedClient({"role": "assistant", "content": "", "tool_calls": [{"function": {"name": CLARIFY, "arguments": arguments}}]})
    result = Agent(client).ask("Quanto ainda tenho livre?")
    assert result.kind == "clarification"
    assert result.text == FALLBACK_QUESTION
    assert spy_capabilities == []
    assert result.log == []


def test_clarification_arguments_as_json_text_still_work(spy_capabilities):
    client = ScriptedClient(tool_message(call(CLARIFY, '{"pergunta": "Memória ou disco?"}')))
    assert Agent(client).ask("Quanto ainda tenho livre?").text == "Memória ou disco?"


@pytest.mark.parametrize("bad_call", [None, "texto", {}, {"function": None}, {"function": {"name": ["x"]}}, {"function": {}}])
def test_malformed_tool_calls_never_reach_a_capability(spy_capabilities, bad_call):
    client = ScriptedClient(tool_message(bad_call), text_message("pronto"), text_message("pronto"))
    result = Agent(client).ask("Quanto de memória estou usando?")
    assert spy_capabilities == []
    assert result.kind == "clarification"


def test_cli_stays_open_after_malformed_clarification(monkeypatch, capsys, spy_capabilities):
    import main
    import skills.ask as ask_skill

    bad = {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": CLARIFY, "arguments": ["x"]}}]}
    monkeypatch.setattr(ask_skill, "OllamaClient", lambda: ScriptedClient(bad))
    typed = iter(["ask Quanto ainda tenho livre?", "help"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(typed))

    assert main.input_manager() == 0  # 0 = continua aberta
    assert main.input_manager() == 0
    out = capsys.readouterr().out
    assert FALLBACK_QUESTION in out and "Comandos disponíveis" in out
    assert spy_capabilities == []


def test_cli_stays_open_if_the_agent_raises(monkeypatch, capsys):
    import skills.ask as ask_skill

    class Broken:
        def chat(self, messages, tools):
            raise RuntimeError("falha")

    monkeypatch.setattr(ask_skill, "OllamaClient", lambda: Broken())
    ask_skill.ask("qualquer coisa")
    assert "Erro inesperado" in capsys.readouterr().out
