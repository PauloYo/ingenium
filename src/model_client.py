"""Cliente do modelo: só conversa com o Ollama, não executa nada.

Usa a biblioteca padrão (D-010: integração direta, sem framework de agentes).
O agente depende apenas do método `chat`, então outro cliente (ou um simulado
nos testes) pode ocupar o lugar.
"""

import json
import os
import re
import urllib.error
import urllib.request

DEFAULT_MODEL = os.environ.get("INGENIUM_MODEL", "qwen3:4b-instruct-2507-q4_K_M")
DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
OPTIONS = {"temperature": 0, "seed": 42, "num_ctx": 8192}
TIMEOUT_S = 300

_THOUGHT = re.compile(r"<think>.*?</think>", re.S)


class ModelUnavailable(Exception):
    """O modelo não pôde ser consultado (Ollama parado, modelo ausente, tempo esgotado)."""


def clean_reply(text):
    """Remove o raciocínio que modelos como o qwen3 deixam no texto mesmo com think=false."""
    text = _THOUGHT.sub("", text or "")
    if "</think>" in text:
        text = text.rsplit("</think>", 1)[1]
    return text.strip()


class OllamaClient:
    def __init__(self, model=None, host=None, think="auto"):
        self.model = model or DEFAULT_MODEL
        self.host = (host or DEFAULT_HOST).rstrip("/")
        # Variantes "instruct" não raciocinam e recusam o parâmetro; as demais recebem think=false.
        self.think = (False if "instruct" not in self.model else None) if think == "auto" else think
        self.usage = []  # uma entrada por chamada: tokens de entrada e saída e duração informados pelo Ollama

    def chat(self, messages, tools, format=None, options=None):
        """Uma chamada ao /api/chat. Devolve a mensagem do assistente (dict).

        `format`: esquema JSON para saída estruturada (Knowledge). `options`: ajustes somados a `OPTIONS`
        (por exemplo, `num_predict`).
        """
        body = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "options": {**OPTIONS, **(options or {})},
            "stream": False,
        }
        if format is not None:
            body["format"] = format
        if self.think is not None:
            body["think"] = self.think
        request = urllib.request.Request(
            self.host + "/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
                data = json.load(response)
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:200]
            raise ModelUnavailable(f"Ollama respondeu {error.code}: {detail}") from error
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            raise ModelUnavailable(f"Não consegui falar com o Ollama em {self.host}: {error}") from error
        self.usage.append(
            {
                "tokens_entrada": data.get("prompt_eval_count"),
                "tokens_saida": data.get("eval_count"),
                "duracao_s": (data.get("total_duration") or 0) / 1e9,
            }
        )
        return data["message"]
