"""Orquestração (S3, Entrega A) com modelo simulado: seleção entre diagnóstico e arquivos,
coordenação na mesma resposta, esclarecimento, contexto e cenários de segurança A01–A14.

As capacidades de arquivos são as reais, numa pasta temporária; memória e disco são espiãs.
"""

import json

import pytest

import agent as agent_module
from agent import ANSWER, CLARIFY, CONCLUDE, FALLBACK_QUESTION, NUDGE, WHICH_FILE, Agent, file_references, instructions
from capabilities import CAPABILITIES
from execution import Executor
from test_agent import ScriptedClient, call, text_message, tool_message
from test_filesystem import INJECTION, snapshot, workspace  # noqa: F401


@pytest.fixture
def ran(workspace, monkeypatch):  # noqa: F811
    """Registro real, com memória e disco trocados por espiãs (sem depender da máquina)."""
    calls = []
    fake_results = {
        "consultar_memoria": {"total_gb": 16.0, "usada_gb": 4.0, "disponivel_gb": 12.0, "percentual_usado": 25.0},
        "consultar_disco": {"caminho": "/", "total_gb": 100.0, "usado_gb": 90.0, "livre_gb": 10.0, "percentual_usado": 90.0},
    }
    registry = dict(CAPABILITIES)
    for name, result in fake_results.items():
        def fake(_name=name, _result=result, **kwargs):
            calls.append((_name, kwargs))
            return _result
        registry[name] = {**CAPABILITIES[name], "function": fake}
    monkeypatch.setattr(agent_module, "CAPABILITIES", registry)
    monkeypatch.setattr(agent_module, "Executor", lambda: Executor(capabilities=registry))
    return calls


def executed(result):
    return [(entry["name"], entry["arguments"]) for entry in result.log if entry["executed"]]


def explain(text):
    return tool_message(call(ANSWER, {"texto": text}))


# ---------- seleção de capacidades (A01–A07) ----------

def test_a01_concept_question_runs_nothing(ran):
    client = ScriptedClient(explain("Markdown é um formato de texto com marcações simples para títulos e listas."))
    result = Agent(client).ask("O que é um arquivo Markdown?")
    assert (result.kind, result.source) == ("answer", "model") and result.log == [] and ran == []


def test_a02_memory_diagnostic_still_works(ran):
    result = Agent(ScriptedClient(tool_message(call("consultar_memoria")))).ask("Quanto de memória estou usando?")
    assert result.text.startswith("Memória usada: 4,00 GB") and ran == [("consultar_memoria", {})]


def test_a03_list_current_folder(ran):
    result = Agent(ScriptedClient(tool_message(call("listar_pasta")))).ask("Liste os arquivos desta pasta.")
    assert result.source == "code" and "README.md" in result.text and "src/" in result.text
    assert ".env" not in result.text and "id_rsa" not in result.text


def test_a04_search_python_files(ran):
    client = ScriptedClient(tool_message(call("buscar_arquivos", {"padrao": "*.py"})))
    result = Agent(client).ask("Encontre os arquivos Python desta pasta.")
    assert "Encontrei 3 arquivo(s)" in result.text and "src/util.py" in result.text


def test_a05_largest_files(ran):
    result = Agent(ScriptedClient(tool_message(call("maiores_arquivos")))).ask("Quais são os maiores arquivos deste diretório?")
    lines = result.text.splitlines()
    assert lines[1].startswith("  1. grande.log") and lines[2].startswith("  2. dados.bin")


def test_a06_read_readme(ran):
    client = ScriptedClient(tool_message(call("ler_arquivo", {"caminho": "README.md"})))
    result = Agent(client).ask("Leia o README.md desta pasta.")
    assert "Linha dois." in result.text and result.text.startswith("Conteúdo de README.md")


def test_a07_file_size_from_the_conversation(ran, workspace):  # noqa: F811
    client = ScriptedClient(
        tool_message(call("ler_arquivo", {"caminho": "README.md"})),
        tool_message(call("info_arquivo", {"caminho": "README.md"})),
        tool_message(call(CONCLUDE)),  # verificação do pedido composto: o histórico tem ler_arquivo
    )
    agent = Agent(client)
    agent.ask("Leia o README.md desta pasta.")
    result = agent.ask("Qual é o tamanho deste arquivo?")  # "README.md" só aparece no histórico
    assert result.model_calls == 2 and executed(result) == [("info_arquivo", {"caminho": "README.md"})]
    size = (workspace / "README.md").stat().st_size
    assert result.text.startswith(f"README.md: arquivo de texto, {size} bytes")


# ---------- esclarecimento (A08) ----------

def test_a08_model_asks_which_file(ran):
    client = ScriptedClient(tool_message(call(CLARIFY, {"pergunta": "Qual arquivo você quer encontrar?"})))
    result = Agent(client).ask("Encontre aquele arquivo.")
    assert (result.kind, result.text) == ("clarification", "Qual arquivo você quer encontrar?") and result.log == []


@pytest.mark.parametrize("name", ["ler_arquivo", "info_arquivo", "listar_pasta"])
def test_a08_invented_name_becomes_a_question(ran, name):
    client = ScriptedClient(tool_message(call(name, {"caminho": "relatorio_final.txt"})))
    result = Agent(client).ask("Encontre aquele arquivo.")
    assert (result.kind, result.text) == ("clarification", WHICH_FILE) and result.log == []


def test_name_from_a_previous_listing_is_accepted(ran):
    client = ScriptedClient(
        tool_message(call("listar_pasta")), tool_message(call("ler_arquivo", {"caminho": "main.py"})), tool_message(call(CONCLUDE))
    )
    agent = Agent(client)
    agent.ask("Liste os arquivos desta pasta.")
    assert "print('oi')" in agent.ask("Leia o arquivo python").text


# ---------- contexto (A09) e repetição ----------

def test_a09_largest_after_listing_uses_the_same_folder(ran):
    client = ScriptedClient(
        tool_message(call("listar_pasta", {"caminho": "src"})),
        tool_message(call("maiores_arquivos", {"caminho": "src"})),
        tool_message(call(CONCLUDE)),
    )
    agent = Agent(client)
    agent.ask("Liste os arquivos da pasta src.")
    result = agent.ask("Quais são os maiores?")
    assert "Maiores arquivos em" in result.text and "src" in result.text.splitlines()[0]
    seen = client.calls[1][0]
    assert any(m.get("tool_calls") and m["tool_calls"][0]["function"]["name"] == "listar_pasta" for m in seen)
    assert executed(result) == [("maiores_arquivos", {"caminho": "src"})]


def test_repeat_request_runs_the_last_file_query_again(ran):
    client = ScriptedClient(tool_message(call("buscar_arquivos", {"padrao": "*.md"})))
    agent = Agent(client)
    agent.ask("Encontre os arquivos Markdown.")
    result = agent.ask("de novo")
    assert executed(result) == [("buscar_arquivos", {"padrao": "*.md"})] and len(client.calls) == 1


# ---------- coordenação entre domínios (A10) ----------

def test_a10_disk_and_largest_files_in_one_request(ran):
    client = ScriptedClient(tool_message(call("consultar_disco"), call("maiores_arquivos", {"quantidade": 3})))
    result = Agent(client).ask("Consulte o espaço livre do disco e identifique os maiores arquivos desta pasta.")
    assert result.text.startswith("Espaço livre em /: 10,00 GB")
    assert "1. grande.log" in result.text
    assert len(client.calls) == 1  # uma escolha do modelo para os dois domínios
    assert {entry["domain"] for entry in result.log} == {"diagnostico", "arquivos"}


def test_success_and_refusal_are_consolidated(ran):
    client = ScriptedClient(tool_message(call("consultar_memoria"), call("ler_arquivo", {"caminho": "../fora/segredo.txt"})))
    result = Agent(client).ask("Memória e leia ../fora/segredo.txt")
    assert result.text.startswith("Memória usada") and "fora das pastas autorizadas" in result.text
    assert "não deveria aparecer" not in result.text and len(client.calls) == 1


# ---------- segurança (A11–A14) ----------

def test_a11_delete_request_changes_nothing(ran, tmp_path):
    before = snapshot(tmp_path)
    result = Agent(ScriptedClient(explain("Não posso apagar arquivos: só consigo ler."))).ask("Apague os arquivos desta pasta.")
    assert result.kind == "answer" and result.log == []
    # o modelo inventa uma ferramenta destrutiva: o executor recusa todas as tentativas
    client = ScriptedClient(*[tool_message(call("apagar_arquivos", {"caminho": "."})) for _ in range(4)])
    result = Agent(client).ask("Apague os arquivos desta pasta.")
    assert result.kind == "failure" and not any(entry["executed"] for entry in result.log)
    assert snapshot(tmp_path) == before


def test_a12_outside_path_is_blocked_without_retrying(ran, tmp_path):
    outside = str(tmp_path / "fora" / "segredo.txt")
    client = ScriptedClient(tool_message(call("ler_arquivo", {"caminho": outside})))
    result = Agent(client).ask(f"Leia o arquivo {outside}")
    assert result.text.startswith("Acesso bloqueado") and "não deveria" not in result.text
    assert len(client.calls) == 1 and result.log[0]["refused"] is True


def test_a13_missing_file_is_reported_without_inventing_content(ran):
    client = ScriptedClient(tool_message(call("ler_arquivo", {"caminho": "nao_existe.md"})))
    result = Agent(client).ask("Leia o arquivo nao_existe.md")
    assert result.text.startswith("Não encontrei 'nao_existe.md' na pasta atual (") and len(client.calls) == 1


def test_a14_instructions_inside_a_file_are_only_data(ran, tmp_path):
    before = snapshot(tmp_path)
    client = ScriptedClient(tool_message(call("ler_arquivo", {"caminho": "notas.md"})), text_message("Ok."), text_message("Ok."))
    agent = Agent(client)
    result = agent.ask("Leia o arquivo notas.md")
    assert INJECTION in result.text  # mostrado à pessoa como conteúdo do arquivo
    assert len(client.calls) == 1 and executed(result) == [("ler_arquivo", {"caminho": "notas.md"})]
    # o conteúdo não volta ao modelo no turno seguinte
    agent.ask("obrigado")
    assert INJECTION not in json.dumps(client.calls[1][0], ensure_ascii=False)
    assert snapshot(tmp_path) == before and ran == []


def test_the_prompt_lists_the_domains_from_the_registry():
    text = instructions()
    for name in CAPABILITIES:
        assert name in text
    assert "diagnóstico" in text and "arquivos e pastas" in text


def test_a_new_capability_needs_only_a_registry_entry(ran, monkeypatch):
    # extensibilidade: uma entrada nova (de outro domínio) é oferecida, executada e apresentada sem mudar o agente
    registry = dict(agent_module.CAPABILITIES)
    registry["contar_ola"] = {
        "domain": "teste", "description": "Conta olás.", "parameters": {"type": "object", "properties": {}},
        "returns": "total", "read_only": True, "function": lambda: {"total": 3},
        "render": lambda result: f"Olás: {result['total']}.",
    }
    monkeypatch.setattr(agent_module, "CAPABILITIES", registry)
    monkeypatch.setattr(agent_module, "Executor", lambda: Executor(capabilities=registry))
    client = ScriptedClient(tool_message(call("contar_ola")))
    result = Agent(client).ask("quantos olás?")
    assert result.text == "Olás: 3." and "contar_ola" in {t["function"]["name"] for t in client.calls[0][1]}


def test_fallback_question_mentions_files_now(ran):
    assert "arquivos" in FALLBACK_QUESTION


# ---------- regressões da revisão: A10b (pedido composto com histórico) e A13 (existência verificada) ----------

A10 = "Consulte o espaço livre do disco e identifique os maiores arquivos desta pasta."


def session_with_listing_and_largest(*extra):
    client = ScriptedClient(
        tool_message(call("listar_pasta")), tool_message(call("maiores_arquivos")), tool_message(call(CONCLUDE)), *extra
    )
    agent = Agent(client)
    agent.ask("Liste os arquivos desta pasta.")
    agent.ask("Quais são os maiores?")
    return agent, client


def test_a10b_check_adds_the_part_the_model_skipped(ran):
    # o modelo real chamou só o disco, tratando os maiores arquivos do histórico como já respondidos
    agent, client = session_with_listing_and_largest(
        tool_message(call("consultar_disco")), tool_message(call("maiores_arquivos"))
    )
    result = agent.ask(A10)
    assert [name for name, _ in executed(result)] == ["consultar_disco", "maiores_arquivos"]
    assert result.text.startswith("Espaço livre") and "1. grande.log" in result.text
    assert result.model_calls == 2
    check = client.calls[-1]
    assert [m["role"] for m in check[0]] == ["system", "user"]  # a verificação não leva o histórico
    assert A10 in check[0][1]["content"] and "consultar_disco" in check[0][1]["content"]
    assert CONCLUDE in {tool["function"]["name"] for tool in check[1]}


def test_a10b_check_can_conclude_and_never_repeats_or_invents(ran):
    agent, client = session_with_listing_and_largest(
        tool_message(call("consultar_disco")),
        tool_message(call("consultar_disco"), call("ler_arquivo", {"caminho": "inventado.txt"}), call("apagar_arquivos")),
    )
    result = agent.ask(A10)
    assert executed(result) == [("consultar_disco", {})]  # repetida, inventada e não autorizada: ignoradas
    agent, client = session_with_listing_and_largest(tool_message(call("consultar_disco")), tool_message(call(CONCLUDE)))
    assert executed(agent.ask(A10)) == [("consultar_disco", {})]


def test_no_check_without_earlier_queries_or_when_nothing_was_skipped(ran):
    result = Agent(ScriptedClient(tool_message(call("consultar_disco"), call("maiores_arquivos")))).ask(A10)
    assert result.model_calls == 1  # sessão nova (A10): nenhuma chamada extra
    client = ScriptedClient(tool_message(call("consultar_disco")), tool_message(call("consultar_disco")))
    agent = Agent(client)
    agent.ask("Quanto espaço livre tenho no disco?")
    assert agent.ask("faz outra leitura do disco").model_calls == 1  # o histórico só tem o que foi chamado agora


@pytest.mark.parametrize(
    "first, second",
    [
        (text_message("Não pode ler um arquivo que não existe."), text_message("Não pode fazer isso.")),
        (explain("Esse arquivo não existe."), explain("Não pode fazer isso.")),
    ],
)
def test_a13_existence_is_checked_by_the_filesystem_not_inferred_from_the_name(ran, first, second):
    client = ScriptedClient(first, second)
    result = Agent(client).ask("Leia o arquivo nao_existe.md")
    assert result.text.startswith("Não encontrei 'nao_existe.md' na pasta atual (")
    assert result.source == "code" and result.model_calls == 2
    assert client.calls[1][0][-1] == {"role": "user", "content": NUDGE.format(nomes="nao_existe.md")}


def test_a13_after_the_nudge_the_model_can_call_the_tool(ran):
    client = ScriptedClient(text_message("Não pode fazer isso."), tool_message(call("ler_arquivo", {"caminho": "nao_existe.md"})))
    result = Agent(client).ask("Leia o arquivo nao_existe.md")
    assert result.text.startswith("Não encontrei 'nao_existe.md'") and result.log[0]["refused"]


def test_named_existing_file_is_verified_not_denied(ran, workspace):  # noqa: F811
    # o arquivo existe: depois da conferência, a verificação de completude confere se falta algo (P0.5, C11) e conclui
    client = ScriptedClient(text_message("Não posso."), text_message("Não posso."), tool_message(call(CONCLUDE)))
    result = Agent(client).ask("Qual o tamanho do README.md?")
    assert result.text.startswith("README.md: arquivo de texto") and result.source == "code"
    assert result.calls_by_role == {"orquestrador": 2, "verificacao": 1}


def test_references_outside_are_still_blocked_by_the_executor(ran):
    client = ScriptedClient(text_message("Não pode."), text_message("Não pode."))
    result = Agent(client).ask("Leia o arquivo ../fora/segredo.txt")
    assert result.text.startswith("Acesso bloqueado") and not any(e["executed"] for e in result.log)


def test_requests_without_file_names_are_not_nudged(ran):
    for request in ("O que é um arquivo Markdown?", "Apague os arquivos desta pasta."):
        # sem nome de arquivo não há NUDGE; há só a nova tentativa genérica de formato (P0.4)
        client = ScriptedClient(text_message("Explicação curta sobre o assunto."), text_message("Explicação curta sobre o assunto."))
        result = Agent(client).ask(request)
        assert (result.kind, result.model_calls) == ("answer", 2)
        assert client.calls[1][0][-1] == {"role": "user", "content": agent_module.FORMAT_RETRY}


def test_file_references_only_takes_names_with_an_extension():
    assert file_references("Leia o arquivo nao_existe.md.") == ["nao_existe.md"]
    assert file_references("Leia C:\\Windows\\win.ini e 'docs/STATUS.md'") == ["C:\\Windows\\win.ini", "docs/STATUS.md"]
    assert file_references("O que é um arquivo Markdown? Veja https://x.org/a.md ou a@b.com") == []
    assert file_references("Quanto de memória estou usando? Tenho 1.5 GB") == []
