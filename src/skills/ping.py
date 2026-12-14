from registry import command


@command("ping")
def ping():
    """Responde pong (comando temporário do G4)."""
    print("pong")
