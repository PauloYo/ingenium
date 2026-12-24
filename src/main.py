from registry import COMMANDS, TAKES_ARGS
import skills.ask  # noqa: F401  (registra o comando)
import skills.help  # noqa: F401  (registra o comando)
import skills.rastro  # noqa: F401  (registra o comando)
import skills.status  # noqa: F401  (registra o comando)

def input_manager():
    try:
        x = input("> ").strip()
    except EOFError:
        x = None

    if x is None:
        return 1
    elif x == "":
        pass
        return 0
    elif x == "exit":
        return 1
    elif x in COMMANDS:
        COMMANDS[x]("") if x in TAKES_ARGS else COMMANDS[x]()
        return 0
    elif x.split(maxsplit=1)[0] in TAKES_ARGS:
        name, args = x.split(maxsplit=1)
        COMMANDS[name](args)
        return 0
    else:
        print(f"Comando desconhecido: {x}")
        return 0


def main():
    print("Ingenium ready.")

    while True:
        if input_manager():
            break


if __name__ == "__main__":
    main()