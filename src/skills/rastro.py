import tracing
from registry import command
from skills import ask as ask_skill


@command("rastro")
def rastro():
    """Mostra o que o último pedido do ask executou: domínio, ação, recusas e chamadas ao modelo (sem conteúdo)."""
    session = ask_skill._session
    print(tracing.render(session.last_trace if session else None))
