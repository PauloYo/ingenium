"""C10 — referências inertes, sem import de produção, LLM, rede, arquivos ou execução; demo determinista."""

import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]
ROOT = PKG.parents[2]  # raiz do repositório

ALLOWED_IMPORTS = {"__future__", "heapq", "dataclasses", "typing", "collections.abc", "hashlib", "json", "math", "random",
                   "gc", "platform", "statistics", "subprocess", "sys", "time", "tracemalloc", "pathlib", "re", "tempfile",
                   "os", "shutil", "xml.etree.ElementTree"}
LAB_PACKAGES = ("experiments.nexus.graph_core", "experiments.nexus.graph_management", "experiments.nexus.selective_activation")
# Módulos que fazem parte do experimento em si (importam bibliotecas de execução do próprio laboratório).
LAB_ONLY = {"benchmark.py", "validate.py", "evaluate.py", "__main__.py"}
CORE_MODULES = ["__init__.py", "activation.py", "fixtures.py", "scenarios.py"]
STRICT_CORE = {"__future__", "heapq", "dataclasses", "typing", "collections.abc", "hashlib", "json"}

PROBE = r"""
import json, os, sys
sys.path.insert(0, sys.argv[1])
from experiments.nexus.selective_activation import activation as sa
from experiments.nexus.selective_activation.fixtures import build_lab_graph
sentinel = "sentinel.flag"
events = []
WATCH = ("socket.", "subprocess.", "os.system", "os.exec", "os.spawn", "os.fork", "os.posix_spawn", "exec", "compile",
         "import", "open", "os.remove", "os.rename", "os.mkdir", "os.listdir", "os.scandir", "urllib.", "http.", "ctypes.", "shutil.")
armed = False
def hook(event, args):
    if armed and event.startswith(WATCH):
        events.append(event)
sys.addaudithook(hook)
armed = True
g = build_lab_graph()
g.add_node("evil", "capability", "L", resource_ref=("exec", "__import__('os').system('touch %s')" % sentinel))
g.add_node("evil2", "capability", "L", resource_ref=("shell", "touch " + sentinel))
g.add_edge("evil", "evil2", "depends_on")
r = sa.select(g, "t", seeds=["evil", "domain:billing"])
sa.publish(g, r)
sa.select(g, "d", known=["evil"])
sa.discover(g, "f", ["evil"], adjacency=sa.FlatAdjacency(g))
armed = False
print(json.dumps({"events": events, "sentinel_exists": os.path.exists(sentinel),
                  "candidates": [c["resource_ref"] for c in r["candidates"]][:3],
                  "modules": sorted(m for m in sys.modules if m in ("socket", "urllib", "http", "ctypes", "src", "registry", "agent", "main", "ollama", "openai", "agno"))}))
"""


def _imports(path: Path) -> set[str]:
    mods: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            mods |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            mods.add(node.module or "")
    return mods


def test_c10_core_modules_import_only_pure_stdlib_and_graph_core():
    for name in CORE_MODULES:
        assert _imports(PKG / name) <= STRICT_CORE, (name, _imports(PKG / name) - STRICT_CORE)
        text = (PKG / name).read_text(encoding="utf-8")
        for banned in ("eval(", "exec(", "open(", "__import__", "importlib", "subprocess", "socket", "urllib"):
            assert banned not in text, (name, banned)
        for node in ast.walk(ast.parse(text)):  # relativas só para o Graph Core e o próprio pacote
            if isinstance(node, ast.ImportFrom) and node.level:
                assert node.level in (1, 2) and (node.module or "").split(".")[0] in ("graph_core", "", "fixtures", "activation", "scenarios"), ast.dump(node)


def test_c10_all_package_modules_use_only_stdlib_never_production_code():
    for path in PKG.glob("*.py"):
        mods = {m for m in _imports(path) if not m.startswith(LAB_PACKAGES)}  # pacotes do próprio laboratório
        assert mods <= ALLOWED_IMPORTS, (path.name, mods - ALLOWED_IMPORTS)
        for m in mods:
            assert not m.startswith(("src", "experiments.s", "ollama", "openai", "agno", "psutil", "requests", "httpx")), (path.name, m)


def test_c10_runtime_probe_no_network_exec_fs_or_production_modules():
    with tempfile.TemporaryDirectory() as workdir:
        out = subprocess.run([sys.executable, "-I", "-c", PROBE, str(ROOT)], capture_output=True, text=True, timeout=60,
                             cwd=workdir)
    assert out.returncode == 0, out.stderr
    result = json.loads(out.stdout)
    assert result["events"] == [], result["events"]
    assert result["sentinel_exists"] is False          # a referência "executável" nunca foi executada
    assert result["modules"] == []


def test_c10_demo_is_deterministic_and_matches_committed_transcript():
    def run():
        return subprocess.run([sys.executable, "-m", "experiments.nexus.selective_activation"], capture_output=True,
                              text=True, timeout=60, cwd=ROOT, env={"PYTHONPATH": str(ROOT), "PYTHONHASHSEED": "random",
                                                                   **_minimal_env()})
    a, b = run(), run()
    assert a.returncode == 0 and b.returncode == 0, a.stderr
    assert a.stdout == b.stdout
    expected = (PKG / "transcript" / "demo.out").read_text(encoding="utf-8")
    assert a.stdout.splitlines() == expected.splitlines()
    assert a.stdout.isascii()


def _minimal_env() -> dict[str, str]:
    import os
    keep = ("SYSTEMROOT", "PATH", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG")
    return {k: v for k, v in os.environ.items() if k in keep}
