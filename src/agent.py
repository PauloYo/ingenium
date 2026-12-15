"""Agente de diagnóstico: entende um pedido, escolhe a capacidade e responde com o resultado real.

Estratégia de esclarecimento (explícita, não só pelo prompt): `pedir_esclarecimento`
é uma opção de primeira classe ao lado das capacidades. O modelo precisa escolher
entre consultar a memória, consultar o disco ou perguntar; pedir a escolha é mais
confiável para um modelo pequeno do que esperar que ele se abstenha de chamar
ferramenta. Além disso, o agente garante por código que:

- uma resposta só chega à pessoa se vier depois de uma consulta executada com
  sucesso ou for uma pergunta de esclarecimento (texto sem dados vira pergunta);
- o texto final com dados só vale se nomear a medida e citar apenas números da
  consulta; caso contrário o código monta a resposta a partir do resultado real;
- quando o modelo pede esclarecimento, nenhuma capacidade pedida na mesma
  mensagem é executada.
"""

import json
import re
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
    "os valores devolvidos pela ferramenta, em uma frase completa que diga exatamente a medida "
    "pedida (por exemplo, 'Memória usada: X GB' ou 'Espaço livre no disco: X GB')."
)

FALLBACK_QUESTION = "Não entendi se você quer saber da memória ou do disco. Qual dos dois?"
NO_ANSWER = "Não consegui concluir a consulta. Tente reformular o pedido."


# Palavras que o texto precisa ter para dizer *qual* medida o número representa.
LABELS = {
    "consultar_memoria": re.compile(r"mem[óo]ria|\bram\b", re.I),
    "consultar_disco": re.compile(r"disco|livre|ocupad|usad", re.I),
}
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def _numbers(text):
    return [float(n.replace(",", ".")) for n in _NUMBER.findall(text)]


def _close(value, actual):
    return abs(value - actual) <= max(0.01 * abs(actual), 0.06)


def render(name, result):
    """Resposta determinística a partir do resultado real, com o rótulo de cada número."""
    def fmt(value):
        return f"{value:.2f}".replace(".", ",")

    if name == "consultar_memoria":
        return (
            f"Memória usada: {fmt(result['usada_gb'])} GB de {fmt(result['total_gb'])} GB "
            f"({fmt(result['percentual_usado'])}%); disponível: {fmt(result['disponivel_gb'])} GB."
        )
    return (
        f"Espaço livre em {result['caminho']}: {fmt(result['livre_gb'])} GB de {fmt(result['total_gb'])} GB "
        f"({fmt(result['percentual_usado'])}% usado)."
    )


def ground(text, log):
    """Devolve (texto, origem). Mantém o texto do modelo só se ele nomeia a medida e todo
    número citado vem da consulta; senão, usa a resposta montada pelo código."""
    last = next(entry for entry in reversed(log) if entry["executed"])
    actual = [v for v in last["result"].values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    cited = _numbers(text)
    labelled = bool(LABELS[last["name"]].search(text))
    if text and cited and labelled and all(any(_close(c, a) for a in actual) for c in cited):
        return text, "model"
    return render(last["name"], last["result"]), "code"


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
                return AgentResult(text, "clarification", "model", calls, executor.log)

            if not requested:
                text = clean_reply(message.get("content"))
                if any(entry["executed"] for entry in executor.log):
                    final, source = ground(text, executor.log)
                    return AgentResult(final, "answer", source, calls, executor.log)
                # Texto sem nenhuma consulta feita não pode virar resposta com dados.
                question = text if text.endswith("?") else FALLBACK_QUESTION
                return AgentResult(question, "clarification", "model", calls, executor.log)

            for call in requested:
                function = call["function"]
                output = executor.execute_for_model(function["name"], _arguments(call))
                messages.append(
                    {"role": "tool", "tool_name": function["name"], "content": json.dumps(output, ensure_ascii=False)}
                )
        return AgentResult(NO_ANSWER, "failure", "model", calls, executor.log)
