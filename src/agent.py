"""Agente de diagnóstico: entende um pedido, escolhe a capacidade e responde com o resultado real.

Estratégia de esclarecimento (explícita, não só pelo prompt): `pedir_esclarecimento`
é uma opção de primeira classe ao lado das capacidades. O modelo precisa escolher
entre consultar a memória, consultar o disco ou perguntar; pedir a escolha é mais
confiável para um modelo pequeno do que esperar que ele se abstenha de chamar
ferramenta. Além disso, o agente garante por código que:

- uma resposta só chega à pessoa se vier depois de uma consulta executada com
  sucesso ou for uma pergunta de esclarecimento (texto sem dados vira pergunta);
- o texto final com dados só vale se cada número estiver ao lado do rótulo do campo
  que tem aquele valor (usada, livre, total); caso contrário o código monta a resposta a partir do resultado real;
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


# Palavras que ligam um número a um campo do resultado, por capacidade. O número só é
# aceito se o campo indicado pela palavra mais próxima tiver aquele valor.
FIELD_WORDS = {
    "consultar_memoria": {
        "usada_gb": r"usad|usando|em uso|\buso\b",
        "disponivel_gb": r"dispon[ií]ve|livre",
        "total_gb": r"total",
    },
    "consultar_disco": {
        "livre_gb": r"livre|dispon[ií]ve",
        "usado_gb": r"usad|ocupad|em uso",
        "total_gb": r"total",
    },
}
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_SENTENCE_END = re.compile(r"[.;!?\n]")
AFTER_LIMIT = 30


def _close(value, actual):
    return abs(value - actual) <= max(0.01 * abs(actual), 0.06)


def _field_of(words, text, start, end, prev_end, next_start):
    """Campo indicado pelo rótulo do número em text[start:end]: a palavra mais próxima antes
    dele (na mesma frase) ou, se não houver, a primeira logo depois."""
    before = text[prev_end:start]
    last_stop = max((m.end() for m in _SENTENCE_END.finditer(before)), default=0)
    before = before[last_stop:]
    found = [(m.start(), field) for field, pattern in words.items() for m in re.finditer(pattern, before, re.I)]
    if found:
        return max(found)[1]
    after = text[end:next_start][:AFTER_LIMIT]
    stop = _SENTENCE_END.search(after)
    after = after[: stop.start()] if stop else after
    found = [(m.start(), field) for field, pattern in words.items() for m in re.finditer(pattern, after, re.I)]
    return min(found)[1] if found else None


def numbers_match_labels(name, result, text):
    """Todo número do texto precisa estar ao lado do rótulo do campo que tem esse valor
    ("usada" com o valor de usada_gb, "livre" com livre_gb, "total" com total_gb)."""
    words = FIELD_WORDS[name]
    matches = list(_NUMBER.finditer(text))
    if not matches:
        return False
    for i, match in enumerate(matches):
        value = float(match.group().replace(",", "."))
        prev_end = matches[i - 1].end() if i else 0
        next_start = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        if re.match(r"\s*%", text[match.end():]):  # percentual: só existe o de uso
            before = text[prev_end:match.start()]
            if re.search(r"livre|dispon[ií]ve", before, re.I) or not _close(value, result["percentual_usado"]):
                return False
            continue
        key = _field_of(words, text, match.start(), match.end(), prev_end, next_start)
        if key is None or not _close(value, result[key]):
            return False
    return True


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
    """Devolve (texto, origem). Mantém o texto do modelo só se cada número vem do campo que o
    rótulo indica; senão, usa a resposta montada pelo código a partir do resultado real."""
    last = next(entry for entry in reversed(log) if entry["executed"])
    if text and numbers_match_labels(last["name"], last["result"], text):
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
                if any(entry["executed"] for entry in executor.log):
                    final, source = ground(text, executor.log)
                    return AgentResult(final, "answer", source, calls, executor.log)
                # Texto sem nenhuma consulta feita não pode virar resposta com dados.
                question = text if text.endswith("?") else FALLBACK_QUESTION
                return AgentResult(question, "clarification", "model", calls, executor.log)

            for call in requested:
                name, arguments = _function(call)
                output = executor.execute_for_model(name, arguments)
                messages.append(
                    {"role": "tool", "tool_name": str(name), "content": json.dumps(output, ensure_ascii=False)}
                )
        return AgentResult(NO_ANSWER, "failure", "model", calls, executor.log)
