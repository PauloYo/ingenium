from agent import Agent
from model_client import ModelUnavailable, OllamaClient
from registry import command


@command("ask", takes_args=True)
def ask(request=""):
    """Pergunta ao agente sobre memória ou disco: ask <pedido>."""
    if not request.strip():
        print("Uso: ask <pedido>. Exemplo: ask Quanto de memória estou usando?")
        return
    try:
        result = Agent(OllamaClient()).ask(request)
    except ModelUnavailable as error:
        print(f"Modelo indisponível: {error}")
        return
    print(result.text)
