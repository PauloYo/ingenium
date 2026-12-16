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

def test_agent_queries_and_answers_with_real_result(spy_capabilities):
    client = ScriptedClient(
        tool_message(call("consultar_memoria")), text_message("Você está usando 4,0 GB de memória.")
    )
    result = Agent(client).ask("Quanto de memória estou usando?")
    assert result.kind == "answer"
    assert result.text == "Você está usando 4,0 GB de memória."
    assert spy_capabilities == [("consultar_memoria", {})]
    # o resultado real foi devolvido ao modelo antes da resposta final
    assert '"usada_gb": 4.0' in client.calls[1][0][-1]["content"]


def test_bare_number_gets_label_from_code(spy_capabilities):
    client = ScriptedClient(tool_message(call("consultar_disco")), text_message("10,0 GB"))
    result = Agent(client).ask("Quanto espaço livre tenho no disco?")
    assert result.source == "code"
    assert "Espaço livre" in result.text and "10,00 GB" in result.text


def test_invented_number_is_replaced_by_real_result(spy_capabilities):
    client = ScriptedClient(tool_message(call("consultar_memoria")), text_message("Memória usada: 77 GB."))
    result = Agent(client).ask("Quanto de memória estou usando?")
    assert result.source == "code"
    assert "77" not in result.text and "4,00 GB" in result.text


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


def test_text_without_any_query_becomes_a_question_not_an_answer(spy_capabilities):
    client = ScriptedClient(text_message("Você tem 50 GB livres."))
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
    assert result.kind == "clarification"  # nada foi consultado: nenhum dado chega à pessoa


def test_agent_gives_up_after_max_rounds(spy_capabilities):
    client = ScriptedClient(*[tool_message(call("apagar_arquivos")) for _ in range(4)])
    result = Agent(client).ask("faça algo")
    assert result.kind == "failure"
    assert spy_capabilities == []


def test_reasoning_leak_is_removed_from_final_answer(spy_capabilities):
    client = ScriptedClient(
        tool_message(call("consultar_disco")),
        text_message("Preciso resumir os números...\n</think>\n\nVocê tem 10,0 GB livres."),
    )
    result = Agent(client).ask("Quanto espaço livre tenho no disco?")
    assert result.text == "Você tem 10,0 GB livres."


def test_clean_reply_handles_balanced_and_unbalanced_tags():
    assert clean_reply("<think>x</think> ok") == "ok"
    assert clean_reply("x</think>ok") == "ok"
    assert clean_reply(None) == ""


def test_agent_only_offers_memory_disk_and_clarification(spy_capabilities):
    client = ScriptedClient(tool_message(call(CLARIFY, {"pergunta": "?"})))
    Agent(client).ask("oi")
    offered = {tool["function"]["name"] for tool in client.calls[0][1]}
    assert offered == {"consultar_memoria", "consultar_disco", CLARIFY}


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


# ---------- rótulo x campo ----------

from agent import FALLBACK_QUESTION, ground, numbers_match_labels  # noqa: E402

MEMORY = {"total_gb": 16.0, "usada_gb": 4.0, "disponivel_gb": 12.0, "percentual_usado": 25.0}
DISK = {"caminho": "C:\\", "total_gb": 500.0, "usado_gb": 300.0, "livre_gb": 200.0, "percentual_usado": 60.0}


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Memória usada: 4 GB", True),
        ("Você está usando 4,0 GB de memória.", True),
        ("Memória usada: 4 GB de 16 GB no total.", True),
        ("Memória total: 16 GB; usada: 4 GB.", True),
        ("Memória usada: 25%", True),
        ("Memória usada: 16 GB", False),  # total no lugar de usada
        ("Memória total: 4 GB", False),  # usada no lugar de total
        ("Memória usada: 12 GB", False),  # disponível no lugar de usada
        ("Memória livre: 25%", False),  # percentual é de uso
        ("4 GB", False),  # sem rótulo
    ],
)
def test_memory_numbers_must_match_their_label(text, expected):
    assert numbers_match_labels("consultar_memoria", MEMORY, text) is expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Espaço livre no disco: 200 GB", True),
        ("Espaço livre: 200 GB de 500 GB no total.", True),
        ("Você tem 200 GB livres.", True),
        ("Espaço livre no disco: 500 GB", False),  # total no lugar de livre
        ("Espaço livre no disco: 300 GB", False),  # usado no lugar de livre
        ("Espaço total: 200 GB", False),  # livre no lugar de total
        ("Espaço livre: 60%", False),
        ("200 GB", False),
    ],
)
def test_disk_numbers_must_match_their_label(text, expected):
    assert numbers_match_labels("consultar_disco", DISK, text) is expected


def test_ground_replaces_swapped_field_with_text_built_from_data():
    log = [{"name": "consultar_memoria", "executed": True, "result": MEMORY}]
    text, source = ground("Memória usada: 16 GB", log)
    assert source == "code"
    assert "Memória usada: 4,00 GB de 16,00 GB" in text

    log = [{"name": "consultar_disco", "executed": True, "result": DISK}]
    text, source = ground("Espaço livre no disco: 500 GB", log)
    assert source == "code" and "livre em C:\\: 200,00 GB" in text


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
    client = ScriptedClient(tool_message(bad_call), text_message("pronto"))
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
