"""Contexto de conversa (S2) com modelo simulado: confere o que o modelo vê e o que o executor roda."""

import pytest

from agent import (
    ANSWER, CLARIFY, CONCLUDE, FALLBACK_QUESTION, MAX_DIRECT_CHARS, NOTHING_TO_REPEAT, REPEAT, SHORTENED, Agent, shorten,
)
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
    assert len(client.calls) == 1  # repetir é decidido pelo código; o modelo só foi chamado no primeiro pedido


def test_model_sees_the_previous_query_for_other_follow_ups(spy_capabilities):
    client = ScriptedClient(tool_message(call("consultar_disco")), tool_message(call("consultar_disco")))
    agent = Agent(client)
    agent.ask("Quanto espaço livre tenho no disco?")
    agent.ask("faz outra leitura do mesmo")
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
        tool_message(call("consultar_memoria")),
        tool_message(call("consultar_disco")),
        tool_message(call(CONCLUDE)),  # S3: verificação do pedido composto (o histórico tem a memória)
        tool_message(call(REPEAT)),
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
    result = Agent(client).ask("e agora?")
    assert result.kind == "clarification" and spy_capabilities == []
    sent = client.calls[0][0]
    assert [m["role"] for m in sent] == ["system", "user"]  # nada de sessão anterior


def test_new_session_does_not_inherit_previous_turns(spy_capabilities):
    first = Agent(ScriptedClient(tool_message(call("consultar_disco"))))
    first.ask("Quanto espaço livre tenho no disco?")
    client = ScriptedClient(text_message("Medir o quê?"))
    Agent(client).ask("e agora?")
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
    "arguments", [{"texto": ""}, {"texto": 5}, {"texto": "x" * 700 + " 50%"}, {"outro": "y"}, ["a"], "a", {"texto": "Tem 50% livre"}]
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
    typed = iter(["ask espaço em disco", "ask de novo"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(typed))
    assert main.input_manager() == 0 and main.input_manager() == 0
    assert capsys.readouterr().out.count("Espaço livre em /") == 2
    assert len(spy_capabilities) == 2 and len(client.calls) == 1


# ---------- ajustes da revisão: repetir pelo código e medidas só depois de consulta ----------

@pytest.mark.parametrize("phrase", ["mede de novo", "de novo", "Mede de novo!", "novamente", "outra vez?", "mede novamente"])
def test_repeat_phrases_reuse_last_query_even_if_the_model_proposes_memory(spy_capabilities, tmp_path, phrase):
    # o modelo simulado proposta consultar_memoria diretamente; o código ignora e repete o disco com os argumentos originais
    client = ScriptedClient(tool_message(call("consultar_disco", {"caminho": str(tmp_path)})))
    agent = Agent(client)
    agent.ask("espaço em " + str(tmp_path))
    client.messages.append(tool_message(call("consultar_memoria")))
    result = agent.ask(phrase)
    assert result.kind == "answer" and result.text.startswith("Espaço livre")
    assert spy_capabilities == [("consultar_disco", {"caminho": str(tmp_path)})] * 2
    assert client.messages == [tool_message(call("consultar_memoria"))]  # o modelo nem foi chamado


@pytest.mark.parametrize("phrase", ["mede de novo", "de novo"])
def test_repeat_in_new_session_asks_even_if_the_model_proposes_memory(spy_capabilities, phrase):
    client = ScriptedClient(tool_message(call("consultar_memoria")))
    result = Agent(client).ask(phrase)
    assert (result.kind, result.text) == ("clarification", NOTHING_TO_REPEAT)
    assert spy_capabilities == [] and len(client.messages) == 1


@pytest.mark.parametrize(
    "text",
    [
        "A memória está usando quatro gigabytes",
        "Estão em uso vinte e cinco por cento da RAM.",
        "Sobram cento e oitenta gigas no disco.",
        "A memória usada é de 4 GB",
    ],
)
def test_direct_answer_with_a_measurement_is_refused_without_a_query(spy_capabilities, text):
    result = Agent(ScriptedClient(explain(text))).ask("Como está a memória?")
    assert (result.kind, result.text) == ("clarification", FALLBACK_QUESTION)
    assert spy_capabilities == []


@pytest.mark.parametrize("request_text", ["Como está minha memória agora?", "Quanto eu tenho de disco?", "Quanto estou usando?"])
def test_direct_answer_about_the_current_state_is_refused_without_a_query(spy_capabilities, request_text):
    result = Agent(ScriptedClient(explain("A memória está tranquila, sem problemas."))).ask(request_text)
    assert (result.kind, result.text) == ("clarification", FALLBACK_QUESTION)
    assert spy_capabilities == [] and result.log == []


def test_conceptual_answers_stay_direct(spy_capabilities):
    for question, answer in [
        ("O que é RAM?", "RAM é a memória de trabalho do computador, medida em gigabytes."),
        ("O que tem dentro de um SSD?", "Um SSD tem chips de memória flash e um controlador."),
        ("Por que a RAM tem esse nome?", "RAM vem de memória de acesso aleatório, em inglês."),
        ("Qual a diferença entre RAM e disco?", "A RAM é rápida e temporária; o disco guarda os dados de forma permanente."),
    ]:
        result = Agent(ScriptedClient(explain(answer))).ask(question)
        assert (result.kind, result.text) == ("answer", answer)
    assert spy_capabilities == []


def test_measurement_in_the_answer_only_after_a_successful_query(spy_capabilities):
    client = ScriptedClient(explain("A memória está usando quatro gigabytes"), tool_message(call("consultar_memoria")))
    agent = Agent(client)
    assert agent.ask("Como está a memória?").kind == "clarification"
    result = agent.ask("memória")
    assert result.source == "code" and result.text.startswith("Memória usada: 4,00 GB")


def test_plain_text_conceptual_answers_are_shown_like_responder(spy_capabilities):
    # o modelo real às vezes responde conceitos em texto simples, sem chamar `responder`: uma chamada, sem
    # nova tentativa (na validação do P0, a nova tentativa mudou o histórico e o S2 regrediu)
    answers = [
        "Um SSD tem chips de memória flash e um controlador.",
        "RAM vem de memória de acesso aleatório.",
        "RAM é a memória de trabalho do computador.",
    ]
    agent = Agent(ScriptedClient(*[text_message(a) for a in answers]))
    for question in ["O que tem dentro de um SSD?", "Por que a RAM tem esse nome?", "O que é RAM?"]:
        result = agent.ask(question)
        assert (result.kind, result.source, result.channel) == ("answer", "model", "texto_livre"), question
        assert result.events == [] and result.model_calls == 1
    assert spy_capabilities == []


@pytest.mark.parametrize(
    "request_text, text",
    [
        ("Como está a memória?", "A memória está usando quatro gigabytes"),
        ("Como está a memória?", "Você está usando 4 GB."),
        ("Como está minha memória agora?", "Está tudo bem com a sua memória."),
        ("Quanto ainda tenho livre?", "Você tem bastante espaço livre."),
    ],
)
def test_plain_text_with_a_measurement_or_about_the_current_state_is_refused(spy_capabilities, request_text, text):
    result = Agent(ScriptedClient(text_message(text))).ask(request_text)
    assert (result.kind, result.text) == ("clarification", FALLBACK_QUESTION)
    assert spy_capabilities == []


# ---------- explicação acima do limite de caracteres ----------

LONG = "A RAM guarda os dados que os programas usam enquanto rodam. " * 12


@pytest.mark.parametrize("message, channel", [(explain(LONG), "responder"), (text_message(LONG), "texto_livre")])
def test_long_explanation_is_shortened_with_notice_and_not_refused(spy_capabilities, message, channel):
    agent = Agent(ScriptedClient(message))
    result = agent.ask("Por que a RAM tem esse nome?")
    body, notice = result.text.rsplit("\n", 1)
    assert (result.kind, result.channel, notice, result.model_calls) == ("answer", channel, SHORTENED, 1)
    assert len(body) <= MAX_DIRECT_CHARS and body.endswith("rodam.") and LONG.startswith(body)
    assert agent.history[-1][-1]["content"] == body  # o aviso é para a pessoa, não para o modelo imitar
    assert [e["tipo"] for e in result.events] == ["resposta_encurtada"]


@pytest.mark.parametrize("request_, text", [
    ("O que é RAM?", LONG + "Você tem 8 GB."),  # a medida está na parte que seria cortada
    ("Quanta RAM estou usando?", LONG),  # estado atual: só uma consulta responde
])
def test_the_checks_cover_the_whole_text_before_the_cut(spy_capabilities, request_, text):
    result = Agent(ScriptedClient(explain(text))).ask(request_)
    assert (result.kind, result.text) == ("clarification", FALLBACK_QUESTION)


def test_shorten_cuts_only_where_it_is_safe():
    exact = "a" * MAX_DIRECT_CHARS
    assert shorten(exact) == exact
    assert shorten("Uma frase inteira aqui. Outra frase que passa do limite.", 40) == "Uma frase inteira aqui."
    listed = shorten("Há três tipos de memória:\n1. Volátil\n2. Permanente e mais lenta", 40)
    assert listed == "Há três tipos de memória:\n1. Volátil"  # nem depois dos dois-pontos nem em "2."
    assert shorten("Sim. " + "palavra " * 20, 60) == "Sim. " + "palavra " * 5 + "palavra…"  # não sobra só "Sim."
    assert shorten("x" * 700) == "x" * (MAX_DIRECT_CHARS - 1) + "…"
