"""Servidor que imita a API do Ollama com respostas roteirizadas.

Não é um modelo: serve para provar, sem GPU e sem baixar pesos, que o
roteiro e as duas abordagens funcionam de ponta a ponta (testes e CI).
Uso: python experiments/s0_agno/modelo_simulado.py --porta 11500
"""

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODELO = "simulado:latest"


def _responder(mensagens):
    ultima = mensagens[-1]
    if ultima["role"] == "tool":
        dados = json.loads(ultima["content"])
        if not dados.get("ok"):
            return {"role": "assistant", "content": f"Não consegui consultar: {dados.get('erro')}"}
        r = dados["resultado"]
        if "livre_gb" in r:
            texto = f"Você tem {r['livre_gb']} GB livres de {r['total_gb']} GB em {r['caminho']}."
        else:
            texto = f"Estão em uso {r['usada_gb']} GB de {r['total_gb']} GB de memória ({r['percentual_usado']}%)."
        return {"role": "assistant", "content": texto}
    pergunta = ultima["content"].lower()
    if "memória" in pergunta or "ram" in pergunta:
        chamada = {"name": "consultar_memoria", "arguments": {}}
    elif "disco" in pergunta:
        chamada = {"name": "consultar_disco", "arguments": {}}
    else:
        return {"role": "assistant", "content": "Você quer saber a memória livre ou o espaço livre em disco?"}
    return {"role": "assistant", "content": "", "tool_calls": [{"function": chamada}]}


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, corpo, status=200):
        dados = json.dumps(corpo).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        if self.path == "/api/version":
            self._json({"version": "simulado"})
        elif self.path == "/api/tags":
            self._json({"models": [{"name": MODELO, "model": MODELO, "digest": "0" * 64}]})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])) or b"{}")
        if self.path == "/api/show":
            self._json({"capabilities": ["completion", "tools"],
                        "details": {"family": "simulado", "parameter_size": "0B", "quantization_level": "n/a"}})
        elif self.path == "/api/chat":
            self._json({"model": corpo.get("model"), "created_at": "2026-01-01T00:00:00Z",
                        "message": _responder(corpo["messages"]), "done": True, "done_reason": "stop",
                        "prompt_eval_count": 1, "eval_count": 1})
        else:
            self._json({"error": "not found"}, 404)


def iniciar(porta=0):
    """Sobe o servidor numa thread e devolve (servidor, url)."""
    servidor = ThreadingHTTPServer(("127.0.0.1", porta), _Handler)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor, f"http://127.0.0.1:{servidor.server_address[1]}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--porta", type=int, default=11500)
    servidor, url = iniciar(parser.parse_args().porta)
    print(f"Modelo simulado em {url} (Ctrl+C para sair)")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        servidor.shutdown()
