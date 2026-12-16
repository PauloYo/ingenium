"""Contexto de conversa (S2) com modelo simulado: confere o que o modelo vê e o que o executor roda."""

import pytest

from agent import ANSWER, CLARIFY, FALLBACK_QUESTION, NOTHING_TO_REPEAT, REPEAT, Agent
from test_agent import ScriptedClient, call, text_message, tool_message, spy_capabilities  # noqa: F401


def explain(text):
    return tool_message(call(ANSWER, {"texto": text}))


def test_concept_question_is_answered_without_diagnostic(spy_capabilities):
    client = ScriptedClient(explain("RAM é a memória de acesso rápido que os programas usam enquanto rodam."))
    result = Agent(client).ask("O que é RAM?")
    assert (result.kind, result.source) == ("answer", "model")
    assert "memória" in result.text
    assert spy_capabilities == [] and result.log == []


def test_follow_up_queries_memory_after_a_concept_question(spy_capabilities):
    client = ScriptedClient(explain("RAM é a memória de trabalho."), tool_message(call("consultar_memoria")))
    agent = Agent(client)
    agent.ask("O que é RAM?")
    result = agent.ask("e quanto estou usando agora?")
    assert result.text.startswith("Memória usada: 4,00 GB")
    assert spy_capabilities == [("consultar_memoria", {})]
    # o modelo viu o primeiro turno ao decidir o segundo
    seen = [m.get("content") for m in client.calls[1][0]]
    assert "O que é RAM?" in seen and "RAM é a memória de trabalho." in seen


def test_measure_again_runs_a_new_disk_reading(spy_capabilities):
    client = ScriptedClient(tool_message(call("consultar_disco")), tool_message(call("consultar_disco")))
    agent = Agent(client)
    agent.ask("Quanto espaço livre tenho no disco?")
    result = agent.ask("mede de novo")
    assert result.kind == "answer" and result.text.startswith("Espaço livre em /")
    assert spy_capabilities == [("consultar_disco", {}), ("consultar_disco", {})]  # duas leituras, não reaproveita
    previous_calls = [m for m in client.calls[1][0] if m.get("tool_calls")]
    assert previous_calls[0]["tool_calls"][0]["function"]["name"] == "consultar_disco"


def test_short_reply_resolves_a_clarification(spy_capabilities):
    client = ScriptedClient(
        tool_message(call(CLARIFY, {"pergunta": "Memória ou disco?"})), tool_message(call("consultar_disco"))
    )
    agent = Agent(client)
    first = agent.ask("Quanto tenho livre?")
    assert (first.kind, first.text) == ("clarification", "Memória ou disco?")
    assert spy_capabilities == []
    second = agent.ask("disco")
    assert second.kind == "answer" and second.text.startswith("Espaço livre")
    assert spy_capabilities == [("consultar_disco", {})]
    assert any(m.get("content") == "Memória ou disco?" for m in client.calls[1][0])


def test_repeat_runs_the_last_query_even_after_other_queries(spy_capabilities):
    client = ScriptedClient(
        tool_message(call("consultar_memoria")), tool_message(call("consultar_disco")), tool_message(call(REPEAT))
    )
    agent = Agent(client)
    agent.ask("memória?")
    agent.ask("disco?")
    result = agent.ask("mede de novo")
    assert result.text.startswith("Espaço livre") and "Memória" not in result.text
    assert [n for n, _ in spy_capabilities] == ["consultar_memoria", "consultar_disco", "consultar_disco"]


def test_repeat_in_a_new_session_asks_and_runs_nothing(spy_capabilities):
    result = Agent(ScriptedClient(tool_message(call(REPEAT)))).ask("mede de novo")
    assert (result.kind, result.text) == ("clarification", NOTHING_TO_REPEAT)
    assert spy_capabilities == []


def test_repeat_keeps_the_original_arguments(spy_capabilities, tmp_path):
    client = ScriptedClient(tool_message(call("consultar_disco", {"caminho": str(tmp_path)})), tool_message(call(REPEAT)))
    agent = Agent(client)
    agent.ask("espaço em " + str(tmp_path))
    agent.ask("de novo")
    assert spy_capabilities[-1] == ("consultar_disco", {"caminho": str(tmp_path)})


def test_new_session_has_no_context_and_asks_for_clarification(spy_capabilities):
    client = ScriptedClient(tool_message(call(CLARIFY, {"pergunta": "Medir o quê, memória ou disco?"})))
    result = Agent(client).ask("mede de novo")
    assert result.kind == "clarification" and spy_capabilities == []
    sent = client.calls[0][0]
    assert [m["role"] for m in sent] == ["system", "user"]  # nada de sessão anterior


def test_new_session_does_not_inherit_previous_turns(spy_capabilities):
    first = Agent(ScriptedClient(tool_message(call("consultar_disco"))))
    first.ask("Quanto espaço livre tenho no disco?")
    client = ScriptedClient(text_message("Medir o quê?"))
    Agent(client).ask("mede de novo")
    assert len(client.calls[0][0]) == 2


def test_model_cannot_use_a_remembered_value_as_the_answer(spy_capabilities):
    # mesmo com o valor antigo no histórico, texto com medida não chega à pessoa
    client = ScriptedClient(tool_message(call("consultar_memoria")), explain("Você usa 4,00 GB de memória."))
    agent = Agent(client)
    agent.ask("Quanto de memória estou usando?")
    result = agent.ask("e agora?")
    assert result.kind == "clarification" and result.text == FALLBACK_QUESTION
    assert len(spy_capabilities) == 1


@pytest.mark.parametrize(
    "arguments", [{"texto": ""}, {"texto": 5}, {"texto": "x" * 700}, {"outro": "y"}, ["a"], "a", {"texto": "Tem 50% livre"}]
)
def test_invalid_direct_answers_become_the_default_question(spy_capabilities, arguments):
    result = Agent(ScriptedClient(tool_message(call(ANSWER, arguments)))).ask("O que é RAM?")
    assert result.kind == "clarification" and result.text == FALLBACK_QUESTION


def test_capability_wins_over_direct_answer_in_same_message(spy_capabilities):
    client = ScriptedClient(tool_message(call(ANSWER, {"texto": "Explicação."}), call("consultar_memoria")))
    result = Agent(client).ask("Quanto de memória estou usando?")
    assert result.text.startswith("Memória usada") and spy_capabilities == [("consultar_memoria", {})]


def test_failed_turns_are_not_remembered_and_history_is_bounded(spy_capabilities):
    agent = Agent(ScriptedClient(*[tool_message(call("apagar_arquivos")) for _ in range(4)]))
    assert agent.ask("faça algo").kind == "failure" and agent.history == []
    agent = Agent(ScriptedClient(*[explain(f"Resposta {i}.") for i in range(10)]))
    for i in range(10):
        agent.ask(f"pergunta {i}")
    assert len(agent.history) == 6 and agent.history[0][0]["content"] == "pergunta 4"


def test_cli_session_keeps_context_between_ask_commands(monkeypatch, capsys, spy_capabilities):
    import main
    import skills.ask as ask_skill

    client = ScriptedClient(tool_message(call("consultar_disco")), tool_message(call("consultar_disco")))
    monkeypatch.setattr(ask_skill, "OllamaClient", lambda: client)
    typed = iter(["ask espaço em disco", "ask mede de novo"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(typed))
    assert main.input_manager() == 0 and main.input_manager() == 0
    assert capsys.readouterr().out.count("Espaço livre em /") == 2
    assert len(spy_capabilities) == 2 and len(client.calls[1][0]) > 2
