import json
import subprocess
import sys
from pathlib import Path

from experiments.nexus.graph_core import Graph
from experiments.nexus.graph_management.management import Management

PKG = Path(__file__).resolve().parents[1]
REPO = PKG.parents[2]
MODULE = "experiments.nexus.graph_management"


def new() -> Management:
    return Management(Graph())


def fixture_mgmt() -> Management:
    from experiments.nexus.graph_core.fixture import build_catalog_graph
    return Management(build_catalog_graph())


def ok(env: dict) -> dict:
    assert env["ok"] is True, env
    return env["result"]


def err(env: dict, code: str) -> dict:
    assert env["ok"] is False and env["error"]["code"] == code, env
    return env["error"]


def snap(m: Management) -> dict:
    return ok(m.execute("graph.snapshot"))


def line(m: Management, text: str) -> dict:
    return m.execute_line(text)


def run_cli(stdin: bytes | str, *args: str, cwd: Path = REPO, timeout: int = 60):
    """Executa o CLI real num subprocesso com stdin por pipe. Devolve (código, envelopes, stderr)."""
    data = stdin.encode("utf-8") if isinstance(stdin, str) else stdin
    # Sem -I: `-m` precisa do cwd (raiz do repositório) em sys.path, que é o uso documentado.
    out = subprocess.run([sys.executable, "-m", MODULE, *args], input=data, capture_output=True,
                         timeout=timeout, cwd=cwd)
    lines = [json.loads(x) for x in out.stdout.decode("ascii").splitlines()]
    return out.returncode, lines, out.stderr.decode("utf-8", "replace")

