"""A12: o núcleo roda sem LLM, rede, recursos do filesystem, executor ou integração."""

import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]
ROOT = PKG.parent  # experiments/nexus

ALLOWED_IMPORTS = {"__future__", "math", "re", "dataclasses", "types", "typing", "collections.abc"}
CORE_MODULES = ["__init__.py", "errors.py", "graph.py", "fixture.py"]

# Roda num processo limpo: instala um audit hook DEPOIS de importar o pacote e registra
# qualquer evento de rede, subprocesso, exec/compile, import ou acesso a arquivo durante
# o uso completo do núcleo com referências "aparentemente executáveis".
PROBE = r"""
import json, sys, os
sys.path.insert(0, sys.argv[1])
import graph_core
from graph_core.fixture import build_catalog_graph
# Nome RELATIVO e curto: o processo roda num diretório temporário próprio (cwd), então o
# comprimento da referência não depende do caminho do temporário (no Windows ele é longo).
sentinel = "sentinel.flag"
events = []
WATCH = ("socket.", "subprocess.", "os.system", "os.exec", "os.spawn", "os.fork", "os.posix_spawn",
         "exec", "compile", "import", "open", "os.remove", "os.rename", "os.mkdir", "os.listdir",
         "os.scandir", "urllib.", "http.", "ctypes.", "shutil.")
armed = False
def hook(event, args):
    if armed and event.startswith(WATCH):
        events.append(event)
sys.addaudithook(hook)
armed = True
g = build_catalog_graph()
g.add_node("evil1", "capability", "L", resource_ref=("exec", "__import__('os').system('touch %s')" % sentinel))
g.add_node("evil2", "capability", "L", resource_ref=("shell", "touch " + sentinel))
g.add_node("evil3", "capability", "L", resource_ref=("file", sentinel))
g.add_edge("evil1", "evil2", "depends_on")
for n in g.nodes():
    g.outgoing(n.node_id); g.incoming(n.node_id); str(n.resource_ref)
g.set_activation("t", "evil1", 1); g.clear_activity("t")
armed = False
print(json.dumps({"events": events, "sentinel_exists": os.path.exists(sentinel),
                  "modules": sorted(m for m in sys.modules if m in ("socket","subprocess","urllib","http","ctypes","registry","capabilities","execution","agent","main"))}))
"""


def test_a12_core_imports_only_pure_stdlib():
    for name in CORE_MODULES:
        tree = ast.parse((PKG / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [("." * node.level) + (node.module or "")] if node.level == 0 else []
            else:
                continue
            for m in mods:
                assert m in ALLOWED_IMPORTS, f"{name} importa {m!r}, fora da lista permitida"
        for banned in ("eval(", "exec(", "open(", "__import__", "importlib", "subprocess", "socket"):
            assert banned not in (PKG / name).read_text(encoding="utf-8").replace("exec`", ""), (name, banned)


def test_a12_runtime_probe_no_network_exec_fs_or_production_modules():
    with tempfile.TemporaryDirectory() as workdir:
        out = subprocess.run([sys.executable, "-I", "-c", PROBE, str(ROOT)], capture_output=True, text=True,
                             timeout=60, cwd=workdir)
    assert out.returncode == 0, out.stderr
    result = json.loads(out.stdout)
    assert result["events"] == [], result["events"]
    assert result["sentinel_exists"] is False  # a referência "executável" nunca foi executada
    assert result["modules"] == []  # nenhum módulo de rede/exec/produção carregado
