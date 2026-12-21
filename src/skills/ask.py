from agent import Agent
from model_client import ModelUnavailable, OllamaClient
from registry import command


_session = None  # um agente por execução da CLI: o contexto vive só em memória e some ao sair


def _agent():
    global _session
    if _session is None:
        _session = Agent(OllamaClient())
    return _session


@command("ask", takes_args=True)
def ask(request=""):
    """Conversa com o agente sobre memória, disco, arquivos e documentos da pasta atual (lembra a sessão): ask <pedido>."""
    if not request.strip():
        print("Uso: ask <pedido>. Exemplo: ask Quanto de memória estou usando?")
        return
    try:
        result = _agent().ask(request)
    except ModelUnavailable as error:
        print(f"Modelo indisponível: {error}")
        return
    except Exception as error:  # a CLI continua aberta mesmo se o agente falhar
        print(f"Erro inesperado no agente: {type(error).__name__}")
        return
    print(result.text)
