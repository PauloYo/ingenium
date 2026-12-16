"""Agente de diagnóstico: entende um pedido, escolhe a capacidade e responde com o resultado real.

Estratégia de esclarecimento (explícita, não só pelo prompt): `pedir_esclarecimento`
é uma opção de primeira classe ao lado das capacidades. O modelo precisa escolher
entre consultar a memória, consultar o disco ou perguntar; pedir a escolha é mais
confiável para um modelo pequeno do que esperar que ele se abstenha de chamar
ferramenta. Além disso, o agente garante por código que:

- uma resposta só chega à pessoa se vier depois de uma consulta executada com
  sucesso ou for uma pergunta de esclarecimento (texto sem dados vira pergunta);
- depois de uma consulta bem-sucedida a resposta é montada pelo código a partir do dado
  medido (`usada_gb` ou `livre_gb`, com rótulo e GB); o texto do modelo nunca chega à pessoa
  com números e o modelo não é chamado de novo;
- quando o modelo pede esclarecimento, nenhuma capacidade pedida na mesma
  mensagem é executada.
"""

import json
from dataclasses import dataclass, field

from capabilities import CAPABILITIES
from execution import Executor
from model_client import clean_reply

CLARIFY = "pedir_esclarecimento"
MAX_ROUNDS = 4

INSTRUCTIONS = (
    "Você é o Ingenium, um assistente de diagnóstico do computador local. "
    "Responda sempre em português do Brasil, de forma curta. "
    "Você só sabe consultar memória RAM (consultar_memoria) e espaço em disco (consultar_disco). "
    "Escolha UMA das opções: "
    "(1) se o pedido disser claramente que é sobre memória/RAM, chame consultar_memoria; "
    "(2) se disser claramente que é sobre disco/armazenamento/espaço em disco, chame consultar_disco; "
    "(3) se o pedido não disser qual das duas medidas a pessoa quer (por exemplo, 'quanto tenho livre?', "
    "que pode ser memória ou disco), chame pedir_esclarecimento com uma pergunta curta. "
    "Nunca adivinhe entre memória e disco. Depois da consulta, o Ingenium monta a resposta com o valor medido."
)

FALLBACK_QUESTION = "Não entendi se você quer saber da memória ou do disco. Qual dos dois?"
NO_ANSWER = "Não consegui concluir a consulta. Tente reformular o pedido."


def render(name, result):
    """Resposta montada pelo código a partir do dado medido, com rótulo e unidade (GB)."""
    def fmt(value):
        return f"{value:.2f}".replace(".", ",")

    if name == "consultar_memoria":
        return f"Memória usada: {fmt(result['usada_gb'])} GB (de {fmt(result['total_gb'])} GB no total)."
    return f"Espaço livre em {result['caminho']}: {fmt(result['livre_gb'])} GB (de {fmt(result['total_gb'])} GB no total)."


def answer_from(entries):
    """Uma frase por consulta bem-sucedida, na ordem em que rodaram (a última de cada capacidade)."""
    latest = {}
    for entry in entries:
        latest[entry["name"]] = entry
    return " ".join(render(entry["name"], entry["result"]) for entry in latest.values())


@dataclass
class AgentResult:
    text: str
    kind: str  # "answer" | "clarification" | "failure"
    source: str = "model"  # "code" quando a resposta foi montada pelo código a partir do resultado
    model_calls: int = 0
    log: list = field(default_factory=list)  # registro do executor: ações aceitas e recusadas


def _tools():
    tools = [
        {
            "type": "function",
            "function": {"name": name, "description": cap["description"], "parameters": cap["parameters"]},
        }
        for name, cap in sorted(CAPABILITIES.items())
    ]
    tools.append(
        {
            "type": "function",
            "function": {
                "name": CLARIFY,
                "description": (
                    "Use quando o pedido não deixa claro se é sobre memória ou disco. "
                    "Faz uma pergunta curta à pessoa em vez de consultar."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {"pergunta": {"type": "string", "description": "Pergunta curta de esclarecimento."}},
                    "required": ["pergunta"],
                },
            },
        }
    )
    return tools


def _function(call):
    """(nome, argumentos) de uma chamada do modelo, sem confiar no formato."""
    function = call.get("function") if isinstance(call, dict) else None
    if not isinstance(function, dict):
        return None, None
    arguments = function.get("arguments")
    if isinstance(arguments, str):  # alguns servidores devolvem JSON como texto
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            pass
    return function.get("name"), arguments


def _question(arguments):
    """Pergunta do esclarecimento, ou a padrão se os argumentos vierem em formato inválido."""
    question = arguments.get("pergunta") if isinstance(arguments, dict) else None
    if isinstance(question, str) and question.strip() and len(question) <= 300:
        return question.strip()
    return FALLBACK_QUESTION


class Agent:
    def __init__(self, client, executor_factory=None, max_rounds=MAX_ROUNDS):
        self.client = client
        self.executor_factory = executor_factory or (lambda: Executor())
        self.max_rounds = max_rounds

    def ask(self, request):
        executor = self.executor_factory()
        messages = [{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": request}]
        tools = _tools()
        calls = 0
        for _ in range(self.max_rounds):
            message = self.client.chat(messages, tools)
            calls += 1
            messages.append(message)
            requested = message.get("tool_calls") or []

            requested = [c for c in requested if isinstance(c, dict)] if isinstance(requested, list) else []
            clarification = next((c for c in requested if _function(c)[0] == CLARIFY), None)
            if clarification:
                return AgentResult(_question(_function(clarification)[1]), "clarification", "model", calls, executor.log)

            if not requested:
                text = clean_reply(message.get("content"))
                # Texto sem consulta bem-sucedida não vira resposta com dados: só vale como pergunta, sem números.
                question = text if text.endswith("?") and not any(c.isdigit() for c in text) else FALLBACK_QUESTION
                return AgentResult(question, "clarification", "model", calls, executor.log)

            before = len(executor.log)
            for call in requested:
                name, arguments = _function(call)
                output = executor.execute_for_model(name, arguments)
                messages.append(
                    {"role": "tool", "tool_name": str(name), "content": json.dumps(output, ensure_ascii=False)}
                )
            done = [entry for entry in executor.log[before:] if entry["executed"]]
            if done:
                return AgentResult(answer_from(done), "answer", "code", calls, executor.log)
        return AgentResult(NO_ANSWER, "failure", "model", calls, executor.log)
