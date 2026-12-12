from registry import COMMANDS, command


@command("help")
def help():
    """Lista os comandos disponíveis."""
    print("Comandos disponíveis:")
    for name, func in sorted(COMMANDS.items()):
        lines = (func.__doc__ or "").strip().splitlines()
        print(f"  {name} - {lines[0]}" if lines else f"  {name}")
    print("  exit - Encerra a CLI.")
