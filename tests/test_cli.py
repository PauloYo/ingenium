import re
import subprocess
import sys
from pathlib import Path

CLI_PATH = Path(__file__).resolve().parents[1] / "src" / "main.py"


def run_cli(commands):
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(CLI_PATH)],
        input=commands,
        encoding="utf-8",
        capture_output=True,
        timeout=10,
    )


def test_status_reports_metrics_on_each_call():
    result = run_cli("status\nstatus\nexit\n")

    assert result.returncode == 0, result.stderr
    assert len(re.findall(r"CPU: \d+(?:\.\d+)?%", result.stdout)) == 2
    assert len(re.findall(r"Memória: \d+(?:\.\d+)? (?:GB|GiB)", result.stdout)) == 2
    assert len(re.findall(r"Tempo ligado: \d+h \d+min", result.stdout)) == 2


def test_handles_unknown_commands_and_ignores_blank_input():
    result = run_cli("oi\n   \najuda\nexit\nignorar\n")

    assert result.returncode == 0, result.stderr
    assert result.stdout.count("Ingenium ready.") == 1
    assert "Comando desconhecido: oi" in result.stdout
    assert "Comando desconhecido: ajuda" in result.stdout
    assert result.stdout.count("Comando desconhecido:") == 2
    assert "ignorar" not in result.stdout


def test_exits_cleanly_at_end_of_input():
    result = run_cli("oi\n")

    assert result.returncode == 0, result.stderr
    assert "Comando desconhecido: oi" in result.stdout

def test_help_lists_registered_commands():
    result = run_cli("help\nexit\n")

    assert result.returncode == 0, result.stderr
    assert "Comandos disponíveis:" in result.stdout
    assert "  help - " in result.stdout
    assert "  status - " in result.stdout
    assert "  exit - " in result.stdout


def test_status_and_help_work_in_same_session():
    result = run_cli("status\nhelp\nstatus\nexit\n")

    assert result.returncode == 0, result.stderr
    assert result.stdout.count("CPU:") == 2
    assert result.stdout.count("Comandos disponíveis:") == 1
    assert "Comando desconhecido" not in result.stdout


def test_help_before_eof_keeps_clean_exit():
    result = run_cli("help\n")

    assert result.returncode == 0, result.stderr
    assert "Comandos disponíveis:" in result.stdout


def test_ask_without_request_shows_usage_and_cli_keeps_working():
    result = run_cli("ask\nhelp\nexit\n")

    assert result.returncode == 0, result.stderr
    assert "Uso: ask <pedido>" in result.stdout
    assert "ask - " in result.stdout


def test_commands_without_arguments_do_not_accept_them():
    result = run_cli("status extra\nexit\n")

    assert "Comando desconhecido: status extra" in result.stdout
