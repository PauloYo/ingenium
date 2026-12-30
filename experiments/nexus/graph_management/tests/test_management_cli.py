"""B09–B11: entrada hostil, CLI por pipe e isolamento."""

import ast
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from management_helpers import PKG, REPO, err, line, new, ok, run_cli, snap

SEED = ('node.add {"node_id":"a","kind":"concept","label":"A"}\n'
        'activation.set {"activity_id":"t","node_id":"a","intensity":0.5}\n')

# (linha, código esperado)
BAD_LINES = [
    ("node.add {not json}", "bad_json"),
    ("node.add {\"node_id\":\"x\",", "bad_json"),
    ('node.add {"node_id":"x","node_id":"y","kind":"concept","label":"l"}', "bad_json"),  # chave duplicada
    ('activation.set {"activity_id":"t","node_id":"a","intensity":NaN}', "bad_json"),
    ('activation.set {"activity_id":"t","node_id":"a","intensity":Infinity}', "bad_json"),
    ('activation.set {"activity_id":"t","node_id":"a","intensity":-Infinity}', "bad_json"),
    ('activation.set {"activity_id":"t","node_id":"a","intensity":1e999}', "bad_json"),
    ('node.show ["a"]', "bad_json"),                       # não é objeto
    ('node.show "a"', "bad_json"),
    ("node.show a", "bad_json"),
    ('node.show {"node_id":"a"} extra', "bad_json"),
    ("node.show " + "[" * 30000, "bad_json"),              # aninhamento profundo (aberto)
    ("node.show " + "[" * 30000 + "]" * 30000, "bad_json"),  # aninhamento profundo (fechado)
    ("node.explode {}", "unknown_command"),
    ("__import__('os').system('echo pwned')", "unknown_command"),
    ("NODE.ADD {}", "unknown_command"),
    ('node.show {"node_id":"a","extra":1}', "invalid_arguments"),
    ("node.show", "invalid_arguments"),                    # argumento obrigatório ausente
    ("node.show {}", "invalid_arguments"),
    ('node.show {"node_id":1}', "invalid_arguments"),      # tipo errado
    ('node.show {"node_id":null}', "invalid_arguments"),
    ('node.add {"node_id":"x","kind":"concept","label":"l","metadata":"m"}', "invalid_arguments"),
    ('activation.set {"activity_id":"t","node_id":"a","intensity":"0.5"}', "invalid_arguments"),
    ('activation.set {"activity_id":"t","node_id":"a","intensity":true}', "invalid_arguments"),
    ('activation.set {"activity_id":"t","node_id":"a","intensity":7}', "invalid_input"),
    ('graph.summary {"verbose":true}', "invalid_arguments"),
    ('help {"x":1}', "invalid_arguments"),
    ('node.add {"node_id":"x","kind":"concept","label":"' + "L" * 70000 + '"}', "line_too_long"),
    ('node.add {"node_id":"x","kind":"concept","label":"a\\u0000b"}', "invalid_input"),  # controle
]


@pytest.mark.parametrize("text,code", BAD_LINES)
def test_b09_bad_input_reports_error_without_mutation(text, code):
    m = new()
    ok(line(m, 'node.add {"node_id":"a","kind":"concept","label":"A"}'))
    ok(line(m, 'activation.set {"activity_id":"t","node_id":"a","intensity":0.5}'))
    before = json.dumps(snap(m))
    env = line(m, text)
    assert env["ok"] is False and env["error"]["code"] == code, env
    assert json.dumps(snap(m)) == before
    assert ok(line(m, 'node.show {"node_id":"a"}'))["node"]["label"] == "A"  # segue funcionando


def test_b09_processing_continues_and_exit_code_reports_failure():
    stdin = SEED + "bad line\nnode.add {oops}\n\n   \ngraph.summary\n"
    code, out, _ = run_cli(stdin)
    assert [e["ok"] for e in out] == [True, True, False, False, True]  # linhas em branco ignoradas
    assert out[4]["result"]["nodes"] == 1
    assert code == 1
    code, out, _ = run_cli(SEED + "graph.summary\n")
    assert code == 0 and all(e["ok"] for e in out)


def test_b09_invalid_utf8_is_reported_and_processing_continues():
    code, out, _ = run_cli(b"node.show {\"node_id\":\"\xff\xfe\"}\ngraph.summary\n")
    assert out[0]["error"]["code"] == "bad_encoding" and out[1]["ok"] is True and code == 1


def test_b09_unicode_and_bom_are_handled_in_ascii_output():
    code, out, _ = run_cli(b'\xef\xbb\xbfnode.add {"node_id":"a","kind":"concept","label":"A\xc3\xa7\xc3\xa3o"}\r\n'
                           b'node.show {"node_id":"a"}\r\n')
    assert code == 0 and out[1]["result"]["node"]["label"] == "Ação"


def test_b09_no_evaluation_of_input():
    # Nome relativo e curto (como na sonda de A): a key da referência não pode depender do caminho
    # do diretório temporário, que no Windows é longo e estouraria o limite de 128 caracteres.
    flag = REPO / "pwned.flag"
    assert not flag.exists()
    evil = ('node.add {"node_id":"e","kind":"capability","label":"x","resource_ref":'
            '{"namespace":"shell","key":"touch pwned.flag"}}\n'
            "touch pwned.flag\n$(touch pwned.flag)\n")
    try:
        code, out, _ = run_cli(evil, cwd=REPO)
        assert not flag.exists()
        assert out[0]["ok"] is True and [o["error"]["code"] for o in out[1:]] == ["unknown_command"] * 2
    finally:
        flag.unlink(missing_ok=True)


def test_b09_command_table_matches_contract():
    from experiments.nexus.graph_management.management import COMMANDS
    assert set(COMMANDS) == {
        "help", "exit", "node.add", "node.show", "node.list", "node.update", "node.remove", "edge.add",
        "edge.show", "edge.remove", "edge.list", "node.neighbors", "activation.set", "activation.show",
        "activation.clear", "activation.list", "activity.list", "activity.clear", "graph.summary",
        "graph.snapshot"}


# --- B10 ---------------------------------------------------------------------


def test_b10_help_exit_and_eof_with_piped_stdin():
    code, out, err_ = run_cli("help\nexit\ngraph.summary\n")
    assert code == 0 and len(out) == 2 and out[1]["result"] == {"exiting": True}  # nada depois de exit
    names = [c["name"] for c in out[0]["result"]["commands"]]
    assert "node.update" in names and "graph.snapshot" in names and out[0]["result"]["error_codes"]
    code, out, _ = run_cli("")  # EOF imediato
    assert code == 0 and out == []
    code, out, _ = run_cli("graph.summary")  # sem quebra de linha final
    assert code == 0 and len(out) == 1


def test_b10_no_tty_dependency_and_usage_error_code():
    code, out, stderr = run_cli("", "--bogus")
    assert code == 2 and out == [] and "usage" in stderr.lower()
    src = "".join((PKG / n).read_text(encoding="utf-8") for n in ("cli.py", "management.py"))
    for banned in ("isatty", "termios", "import tty", "curses", "readline", "msvcrt", "input("):
        assert banned not in src, banned


def test_b10_documented_transcript_replays_exactly():
    base = PKG / "transcript"
    for name, args in (("demo-empty", ()), ("demo-fixture", ("--fixture",))):
        stdin = (base / f"{name}.in").read_bytes()
        code, _, _ = run_cli(stdin, *args)
        raw = subprocess.run([sys.executable, "-m", "experiments.nexus.graph_management", *args],
                             input=stdin, capture_output=True, cwd=REPO).stdout
        assert raw.replace(b"\r\n", b"\n") == (base / f"{name}.out").read_bytes().replace(b"\r\n", b"\n"), name


# --- B11 ---------------------------------------------------------------------

ALLOWED = {"__future__", "json", "math", "argparse", "sys", "typing", "collections.abc"}
MODULES = ["__init__.py", "__main__.py", "cli.py", "management.py"]

PROBE = r"""
import io, json, os, sys
sys.path.insert(0, sys.argv[1])
from experiments.nexus.graph_management.cli import run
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
lines = [
  'node.add {"node_id":"e1","kind":"capability","label":"L","resource_ref":{"namespace":"exec","key":"__import__(\'os\').system(\'touch %s\')"}}' % sentinel,
  'node.add {"node_id":"e2","kind":"capability","label":"L","resource_ref":{"namespace":"shell","key":"touch %s"}}' % sentinel,
  'node.add {"node_id":"e3","kind":"capability","label":"L","resource_ref":{"namespace":"file","key":"%s"}}' % sentinel,
  'edge.add {"source_id":"e1","target_id":"e2","relation_type":"depends_on"}',
  'activation.set {"activity_id":"t","node_id":"e1","intensity":1}',
  'node.list', 'node.show {"node_id":"e1"}', 'node.neighbors {"node_id":"e1","direction":"outgoing"}',
  'node.update {"node_id":"e3","resource_ref":{"namespace":"file","key":"/etc/passwd"}}',
  'graph.snapshot', 'help', 'bogus', 'node.add {bad',
]
armed = True
out = io.StringIO()
run(lines, out)
armed = False
print(json.dumps({"events": events, "sentinel_exists": os.path.exists(sentinel),
                  "lines": len(out.getvalue().splitlines()),
                  "modules": sorted(m for m in sys.modules if m in ("socket", "subprocess", "urllib", "http", "ctypes", "registry", "capabilities", "execution", "agent", "main", "src"))}))
"""


def test_b11_management_imports_only_allowed_modules():
    for name in MODULES:
        text = (PKG / name).read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [("." * node.level) + (node.module or "")]
            else:
                continue
            for m in mods:
                assert m in ALLOWED or m.startswith("."), f"{name} importa {m!r}"
                if m.startswith(".."):  # fora do pacote: só o Graph Core
                    assert m.startswith("..graph_core"), f"{name} importa {m!r}"
        for banned in ("eval(", "exec(", "open(", "__import__", "importlib", "subprocess", "socket", "pathlib"):
            assert banned not in text, (name, banned)
        assert re.search(r"\bos\.", text) is None, name


def test_b11_references_are_inert_at_runtime():
    with tempfile.TemporaryDirectory() as work:
        out = subprocess.run([sys.executable, "-I", "-c", PROBE, str(REPO)], capture_output=True, text=True,
                             timeout=60, cwd=work)
    assert out.returncode == 0, out.stderr
    result = json.loads(out.stdout)
    assert result["events"] == [], result["events"]
    assert result["sentinel_exists"] is False and result["modules"] == [] and result["lines"] == 13
