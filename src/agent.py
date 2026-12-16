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

Contexto (S2): o `Agent` guarda em memória os últimos turnos da sessão (pedido, consultas
executadas com o resultado medido e a resposta mostrada), e o modelo os vê no próximo pedido.
Isso permite "mede de novo" e a resposta curta a uma pergunta de esclarecimento. Cada turno
continua passando pelo executor, então repetir uma consulta é sempre uma nova leitura. Uma
explicação direta (`responder`) só vale sem medidas no texto; fora disso vira pergunta.
"""

import json
import re
from dataclasses import dataclass, field

from capabilities import CAPABILITIES
from execution import Executor
from model_client import clean_reply

CLARIFY = "pedir_esclarecimento"
ANSWER = "responder"
REPEAT = "repetir_ultima_consulta"
MAX_ROUNDS = 4
MAX_TURNS = 6  # turnos anteriores que o modelo vê na mesma sessão
MAX_DIRECT_CHARS = 600
# Texto do modelo que parece uma medida (valor com unidade, número decimal, número por extenso
# com unidade) nunca chega à pessoa: medida só vem do renderizador, depois de uma consulta executada.
_NUMBER_WORDS = (
    "zero|um|uma|dois|duas|tr[eê]s|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|catorze|quatorze|quinze|"
    "dezesseis|dezessete|dezoito|dezenove|vinte|trinta|quarenta|cinquenta|sessenta|setenta|oitenta|noventa|"
    "cem|cento|duzentos|trezentos|quinhentos|mil|meio|meia|metade"
)
_UNITS = r"(?:giga|mega|tera|kilo|quilo)?bytes?|gigas?|megas?|teras?|gb|gib|mb|tb|kb|por\s+cento|%"
_MEASURE = re.compile(
    r"\d+[.,]\d+"
    rf"|\d\s*(?:{_UNITS})"
    rf"|\b(?:{_NUMBER_WORDS})\b\W+(?:\w+\W+){{0,2}}?(?:{_UNITS})\b",
    re.I,
)
# Pedido sobre o estado atual deste computador: só uma consulta executada pode responder.
_CURRENT_STATE = re.compile(
    r"\b(agora|atual|atualmente|neste\s+momento|no\s+momento|estou|estamos|tenho|meu|minha|meus|minhas)\b", re.I
)
# Pedido para repetir a última medição, sem dizer o que medir.
_REPEAT_REQUEST = re.compile(
    r"^(?:(?:mede|medir|me[çc]a|consulta|consultar|verifica|verifique|checa|confere|repete|repita)\s+)?"
    r"(?:(?:a\s+)?(?:[uú]ltima\s+)?(?:medi[çc][aã]o|consulta)\s+)?"
    r"(?:de\s+novo|novamente|outra\s+vez|mais\s+uma\s+vez)$|^(?:repete|repita)$",
    re.I,
)

INSTRUCTIONS = (
    "Você é o Ingenium, um assistente de diagnóstico do computador local. "
    "Responda sempre em português do Brasil, de forma curta. "
    "Você só sabe consultar memória RAM (consultar_memoria) e espaço em disco (consultar_disco). "
    "A conversa é contínua: use as mensagens anteriores para entender pedidos como 'e agora?' ou "
    "'mede de novo', e para "
    "entender a resposta curta a uma pergunta sua (por exemplo, 'disco' depois de 'memória ou disco?'). "
    "Se a pessoa pede para repetir a última medição ('mede de novo', 'de novo', 'atualiza') sem dizer o que medir, "
    "chame repetir_ultima_consulta: o Ingenium sabe qual foi a última medição e, se não houve nenhuma, pergunta. "
    "Se não houver conversa anterior que explique o pedido, peça esclarecimento. "
    "Escolha UMA das opções: "
    "(1) se o pedido disser claramente que é sobre memória/RAM, chame consultar_memoria; "
    "(2) se disser claramente que é sobre disco/armazenamento/espaço em disco, chame consultar_disco; "
    "(3) se o pedido não disser qual das duas medidas a pessoa quer (por exemplo, 'quanto tenho livre?', "
    "que pode ser memória ou disco), chame pedir_esclarecimento com uma pergunta curta. "
    "(4) se a pessoa pergunta um conceito ou pede uma explicação que não depende de medir o computador "
    "(por exemplo, 'O que é RAM?'), chame responder com uma explicação curta, sem citar valores medidos "
    "nem números deste computador. Nunca use responder para dizer como está a memória ou o disco agora: "
    "isso só vale depois de consultar. "
    "Nunca adivinhe entre memória e disco. Depois da consulta, o Ingenium monta a resposta com o valor medido."
)

NOTHING_TO_REPEAT = "Ainda não medi nada nesta conversa. Quer medir a memória ou o disco?"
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
                "name": REPEAT,
                "description": (
                    "Use quando a pessoa pede para repetir a última medição sem dizer qual "
                    "(por exemplo, 'mede de novo'). O Ingenium repete a última consulta feita na conversa."
                ),
                "parameters": {"type": "object", "properties": {}, "required": []},
            },
        }
    )
    tools.append(
        {
            "type": "function",
            "function": {
                "name": ANSWER,
                "description": (
                    "Use para explicar um conceito ou responder uma dúvida geral que não exige medir o computador. "
                    "Não cite valores medidos nem números deste computador."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {"texto": {"type": "string", "description": "Explicação curta em português."}},
                    "required": ["texto"],
                },
            },
        }
    )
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


def is_repeat_request(request):
    """True para pedidos curtos como 'mede de novo' ou 'de novo', que não dizem o que medir."""
    return bool(_REPEAT_REQUEST.match(re.sub(r"[\s.!?,;:]+$", "", request.strip())))


def _direct_text(arguments, request=""):
    """Texto de `responder`, ou None se for inválido, parecer medida ou responder sobre o estado atual."""
    text = arguments.get("texto") if isinstance(arguments, dict) else None
    return _accept_direct(text, request)


def _accept_direct(text, request=""):
    """Mesmas regras para `responder` e para texto simples do modelo: só conceito, nunca medida."""
    if _CURRENT_STATE.search(request):
        return None  # estado atual do computador só pode vir de uma consulta executada
    if not isinstance(text, str):
        return None
    text = clean_reply(text)
    if not text or len(text) > MAX_DIRECT_CHARS or _MEASURE.search(text):
        return None
    return text


class Agent:
    def __init__(self, client, executor_factory=None, max_rounds=MAX_ROUNDS):
        self.client = client
        self.executor_factory = executor_factory or (lambda: Executor())
        self.max_rounds = max_rounds
        self.last_query = None  # (nome, argumentos) da última consulta executada na sessão
        self.history = []  # turnos da sessão, só em memória: uma lista de mensagens por turno

    def reset(self):
        self.history = []
        self.last_query = None

    def _remember(self, request, executed, text):
        """Guarda o turno: pedido, consultas executadas (com o resultado medido) e a resposta mostrada."""
        turn = [{"role": "user", "content": request}]
        for entry in executed:
            turn.append(
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"function": {"name": entry["name"], "arguments": entry["arguments"] or {}}}],
                }
            )
            turn.append(
                {
                    "role": "tool",
                    "tool_name": entry["name"],
                    "content": json.dumps({"ok": True, "resultado": entry["result"]}, ensure_ascii=False),
                }
            )
        if executed:
            self.last_query = (executed[-1]["name"], executed[-1]["arguments"])
        turn.append({"role": "assistant", "content": text})
        self.history = (self.history + [turn])[-MAX_TURNS:]

    def ask(self, request):
        result = self._ask(request)
        executed = [entry for entry in result.log if entry["executed"]] if result.kind == "answer" else []
        if result.kind != "failure":
            self._remember(request, executed if result.source == "code" else [], result.text)
        return result

    def _repeat(self, executor, calls):
        if self.last_query is None:
            return AgentResult(NOTHING_TO_REPEAT, "clarification", "code", calls, executor.log)
        name, arguments = self.last_query
        executor.execute_for_model(name, arguments)
        done = [entry for entry in executor.log if entry["executed"]]
        if done:
            return AgentResult(answer_from(done), "answer", "code", calls, executor.log)
        return AgentResult(NO_ANSWER, "failure", "code", calls, executor.log)

    def _ask(self, request):
        executor = self.executor_factory()
        past = [message for turn in self.history for message in turn]
        messages = [{"role": "system", "content": INSTRUCTIONS}, *past, {"role": "user", "content": request}]
        tools = _tools()
        calls = 0
        if is_repeat_request(request):
            # o código decide, sem o modelo: repete a última consulta com os argumentos originais, ou pergunta
            return self._repeat(executor, calls)
        for _ in range(self.max_rounds):
            message = self.client.chat(messages, tools)
            calls += 1
            messages.append(message)
            requested = message.get("tool_calls") or []

            requested = [c for c in requested if isinstance(c, dict)] if isinstance(requested, list) else []
            clarification = next((c for c in requested if _function(c)[0] == CLARIFY), None)
            if clarification:
                return AgentResult(_question(_function(clarification)[1]), "clarification", "model", calls, executor.log)

            if requested and all(_function(c)[0] == REPEAT for c in requested):
                return self._repeat(executor, calls)  # outras formas de pedir para repetir

            direct = next((c for c in requested if _function(c)[0] == ANSWER), None)
            if direct and all(_function(c)[0] == ANSWER for c in requested):
                text = _direct_text(_function(direct)[1], request)
                if text is None:
                    return AgentResult(FALLBACK_QUESTION, "clarification", "model", calls, executor.log)
                return AgentResult(text, "answer", "model", calls, executor.log)

            if not requested:
                text = clean_reply(message.get("content"))
                # Texto sem consulta executada nunca leva dados: pergunta sem números ou explicação
                # conceitual (as mesmas regras do `responder`); o resto vira a pergunta padrão.
                if text.endswith("?") and not any(c.isdigit() for c in text):
                    return AgentResult(text, "clarification", "model", calls, executor.log)
                explanation = _accept_direct(text, request)
                if explanation is not None and not executor.log:
                    return AgentResult(explanation, "answer", "model", calls, executor.log)
                return AgentResult(FALLBACK_QUESTION, "clarification", "model", calls, executor.log)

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
