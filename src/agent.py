"""Agente de diagnóstico: entende um pedido, escolhe a capacidade e responde com o resultado real.

Estratégia de esclarecimento (explícita, não só pelo prompt): `pedir_esclarecimento`
é uma opção de primeira classe ao lado das capacidades. O modelo precisa escolher
entre consultar a memória, consultar o disco ou perguntar; pedir a escolha é mais
confiável para um modelo pequeno do que esperar que ele se abstenha de chamar
ferramenta. Além disso, o agente garante por código que:

- uma resposta só chega à pessoa se vier depois de uma consulta executada com
  sucesso ou for uma pergunta de esclarecimento (texto sem dados vira pergunta);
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
    "Nunca adivinhe entre memória e disco. Nunca invente números: na resposta final use só "
    "os valores devolvidos pela ferramenta e diga exatamente a medida pedida "
    "(memória usada, espaço livre em disco)."
)

FALLBACK_QUESTION = "Não entendi se você quer saber da memória ou do disco. Qual dos dois?"
NO_ANSWER = "Não consegui concluir a consulta. Tente reformular o pedido."


@dataclass
class AgentResult:
    text: str
    kind: str  # "answer" | "clarification" | "failure"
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


def _arguments(call):
    arguments = call["function"].get("arguments")
    if isinstance(arguments, str):  # alguns servidores devolvem JSON como texto
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return {"__invalido__": arguments}
    return arguments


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

            clarification = next((c for c in requested if c["function"]["name"] == CLARIFY), None)
            if clarification:
                question = (_arguments(clarification) or {}).get("pergunta")
                text = question.strip() if isinstance(question, str) and question.strip() else FALLBACK_QUESTION
                return AgentResult(text, "clarification", calls, executor.log)

            if not requested:
                text = clean_reply(message.get("content"))
                if any(entry["executed"] for entry in executor.log):
                    return AgentResult(text or NO_ANSWER, "answer" if text else "failure", calls, executor.log)
                # Texto sem nenhuma consulta feita não pode virar resposta com dados.
                question = text if text.endswith("?") else FALLBACK_QUESTION
                return AgentResult(question, "clarification", calls, executor.log)

            for call in requested:
                function = call["function"]
                output = executor.execute_for_model(function["name"], _arguments(call))
                messages.append(
                    {"role": "tool", "tool_name": function["name"], "content": json.dumps(output, ensure_ascii=False)}
                )
        return AgentResult(NO_ANSWER, "failure", calls, executor.log)
