"""Registro de comandos da CLI: dicionário nome -> função."""

COMMANDS = {}
TAKES_ARGS = set()  # comandos que recebem o resto da linha como argumento


def command(name, takes_args=False):
    """Registra a função decorada como comando `name`.

    A descrição exibida por `help` é a primeira linha da docstring. Com
    `takes_args=True`, a função recebe o texto depois do nome como único argumento.
    """

    def decorator(func):
        COMMANDS[name] = func
        if takes_args:
            TAKES_ARGS.add(name)
        return func

    return decorator
