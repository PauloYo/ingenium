"""Registro de comandos da CLI: dicionário nome -> função."""

COMMANDS = {}


def command(name):
    """Registra a função decorada como comando `name`.

    A descrição exibida por `help` é a primeira linha da docstring.
    """

    def decorator(func):
        COMMANDS[name] = func
        return func

    return decorator
