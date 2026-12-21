"""Developer (S3, Entrega C): navegação no código-fonte sem executar nada.

Capacidade `localizar_codigo`: onde um símbolo é definido, quem o importa e onde ele aparece.

- Python: `ast` analisa o texto (nunca importa o módulo). Definições (funções, classes, atribuições de
  módulo e de classe), importações e ocorrências sintáticas (nomes e atributos). A AST confirma onde o
  nome aparece na sintaxe, não o vínculo semântico de cada referência (dois símbolos com o mesmo nome em
  módulos diferentes não são distinguidos).
- Outras linguagens: busca textual pela palavra inteira, rotulada como tal.

Acesso pelo Filesystem (`walk_files`, `read_text`), com os limites da D-013 e limites próprios de arquivos
e bytes analisados. Também oferece `outline` e `definitions` à Knowledge, para escolher trechos de código.
"""

import ast
import re
from pathlib import PurePosixPath

import filesystem as fs
from execution import Refused
from project import LANGUAGES

MAX_RESULTS = 50  # resultados devolvidos (definições, importações e usos somados)
MAX_FILES = 400  # arquivos de código lidos por busca
MAX_BYTES = 4_000_000  # soma dos tamanhos lidos por busca
_SYMBOL = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,99}(\.[A-Za-z_][A-Za-z0-9_]{0,99}){0,3}$")


def check_symbol(arguments):
    symbol = arguments.get("simbolo", "")
    if not isinstance(symbol, str) or not _SYMBOL.match(symbol.strip()):
        raise Refused("Informe o nome de uma função, classe, constante ou módulo (letras, números, _ e pontos).")
    fs.resolve(arguments.get("caminho"), "dir")


def _start(node):
    decorators = getattr(node, "decorator_list", None) or []
    return min([node.lineno, *(d.lineno for d in decorators)])


def outline(text):
    """Seções de um arquivo Python para seleção de trechos: [(primeira, última, título, nome)].

    Cabeçalho do módulo, cada função ou classe de nível superior e, dentro das classes, cada método
    (título `Classe.metodo`). Linhas reais do arquivo, contadas a partir de 1. None se não for Python válido.
    """
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    total = text.count("\n") + (0 if text.endswith("\n") else 1)
    parts = []
    nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    first = _start(nodes[0]) if nodes else total + 1
    if first > 1:
        parts.append((1, first - 1, "módulo", None))
    for node in nodes:
        start, end = _start(node), node.end_lineno
        if isinstance(node, ast.ClassDef):
            methods = [m for m in node.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
            head_end = _start(methods[0]) - 1 if methods else end
            parts.append((start, head_end, f"class {node.name}", node.name))
            for method in methods:
                parts.append((_start(method), method.end_lineno, f"{node.name}.{method.name}", f"{node.name}.{method.name}"))
        else:
            parts.append((start, end, f"def {node.name}", node.name))
    return parts


def _code_files(folder_arg):
    walked = fs.walk_files(folder_arg)
    files = [(rel, size) for rel, size in walked["arquivos"] if PurePosixPath(rel).suffix.lower() in LANGUAGES]
    return walked["pasta"], files, walked["limite_atingido"]


class _Visitor(ast.NodeVisitor):
    def __init__(self, name, last):
        self.name, self.last = name, last
        self.stack, self.found = [], []

    def _add(self, kind, node, detail=""):
        self.found.append({"tipo": kind, "linha": node.lineno, "dentro_de": ".".join(self.stack) or None, "detalhe": detail})

    def _scope(self, node):
        if node.name == self.last:
            self._add("definicao", node, "classe" if isinstance(node, ast.ClassDef) else "função")
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = _scope

    def visit_Assign(self, node):
        targets = [t for t in node.targets if isinstance(t, ast.Name) and t.id == self.last]
        if targets and len(self.stack) <= 1:
            self._add("definicao", node, "atribuição")
            for value in [node.value]:
                self.visit(value)
            return
        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if isinstance(node.target, ast.Name) and node.target.id == self.last and len(self.stack) <= 1:
            self._add("definicao", node, "atribuição")
        self.generic_visit(node)

    def visit_Import(self, node):
        for alias in node.names:
            if self.name in (alias.name, alias.asname) or alias.name.split(".")[-1] == self.last or alias.name.startswith(self.name + "."):
                self._add("importacao", node, f"import {alias.name}")

    def visit_ImportFrom(self, node):
        module = node.module or ""
        if module == self.name or module.split(".")[-1] == self.last:
            self._add("importacao", node, f"from {module} import ...")
        for alias in node.names:
            if alias.name == self.last:
                self._add("importacao", node, f"from {module} import {alias.name}")

    def visit_Name(self, node):
        if node.id == self.last:
            self._add("uso", node)

    def visit_Attribute(self, node):
        if node.attr == self.last:
            self._add("uso", node)
        self.generic_visit(node)


def definition_lines(text, simbolo):
    """Linhas onde o símbolo é definido neste texto Python (AST). `Classe.metodo` exige a classe certa."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    name = simbolo.strip()
    visitor = _Visitor(name, name.split(".")[-1])
    visitor.visit(tree)
    found = [item for item in visitor.found if item["tipo"] == "definicao"]
    if "." in name:
        owner = name.rsplit(".", 1)[0].split(".")[-1]
        found = [item for item in found if (item["dentro_de"] or "").split(".")[-1] == owner]
    return [item["linha"] for item in found]


def definitions(simbolo, caminho=None):
    """Definições confirmadas pela AST (Python): o resultado da busca e a lista [{arquivo, linha, ...}]."""
    result = locate(simbolo, caminho)
    return result, [item for item in result["definicoes"] if item["metodo"] == "ast"]


def locate(simbolo, caminho=None):
    name = simbolo.strip()
    last = name.split(".")[-1]
    folder, files, walk_limited = _code_files(caminho)
    definitions_found, imports, uses, textual = [], [], [], []
    read_files = read_bytes = 0
    budget_hit = False
    word = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(last)}(?![A-Za-z0-9_])")
    for rel, size in files:
        if read_files >= MAX_FILES or read_bytes + size > MAX_BYTES:
            budget_hit = True
            break
        try:
            text = fs.read_text(str(folder / rel))["texto"]
        except Refused:
            continue
        read_files += 1
        read_bytes += size
        if last not in text:
            continue
        if rel.lower().endswith((".py", ".pyi")):
            try:
                tree = ast.parse(text)
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                tree = None
            if tree is not None:
                visitor = _Visitor(name, last)
                visitor.visit(tree)
                for item in visitor.found:
                    entry = {"arquivo": rel, "linha": item["linha"], "dentro_de": item["dentro_de"], "detalhe": item["detalhe"], "metodo": "ast"}
                    {"definicao": definitions_found, "importacao": imports, "uso": uses}[item["tipo"]].append(entry)
                continue
        for number, line in enumerate(text.split("\n"), 1):
            if word.search(line):
                textual.append({"arquivo": rel, "linha": number, "metodo": "texto"})
    for rel, _ in files:
        path = PurePosixPath(rel)
        if (path.suffix == ".py" and path.stem == last) or (path.name == "__init__.py" and path.parent.name == last):
            definitions_found.insert(0, {"arquivo": rel, "linha": 1, "dentro_de": None, "detalhe": "módulo (arquivo)", "metodo": "nome"})
    total = len(definitions_found) + len(imports) + len(uses) + len(textual)
    room = MAX_RESULTS
    lists = {}
    for key, items in (("definicoes", definitions_found), ("importacoes", imports), ("usos", uses), ("ocorrencias_textuais", textual)):
        lists[key] = items[:room]
        room -= len(lists[key])
    return {
        "pasta": str(folder),
        "simbolo": name,
        **lists,
        "totais": {"definicoes": len(definitions_found), "importacoes": len(imports), "usos": len(uses), "ocorrencias_textuais": len(textual)},
        "total": total,
        "truncado": total > MAX_RESULTS,
        "arquivos_lidos": read_files,
        "limite_atingido": walk_limited or budget_hit,
    }


# ---------- apresentação ----------

def _where(item):
    inside = f" (em {item['dentro_de']})" if item.get("dentro_de") else ""
    detail = f": {item['detalhe']}" if item.get("detalhe") else ""
    return f"  {item['arquivo']}, linha {item['linha']}{inside}{detail}"


def render(result):
    name = result["simbolo"]
    if result.get("resumo"):  # versão do histórico: só referências
        where = ", ".join(result["definicoes"]) or "definição não encontrada"
        return f"Procurei '{name}' no código: {where}; arquivos: {', '.join(result['arquivos']) or 'nenhum'}."
    if not result["total"]:
        text = f"Não encontrei '{name}' no código de {result['pasta']} ({result['arquivos_lidos']} arquivo(s) de código lido(s))."
        if result["limite_atingido"]:
            text += " A busca parou num limite, então ele pode estar em arquivos não lidos."
        return text
    lines = [f"'{name}' no código de {result['pasta']}:"]
    for key, title in (
        ("definicoes", "Definições (Python: AST, ou o arquivo do módulo)"),
        ("importacoes", "Importações (Python, pela AST)"),
        ("usos", "Ocorrências na sintaxe Python (nome ou atributo; a AST não confirma que todas são o mesmo símbolo)"),
        ("ocorrencias_textuais", "Ocorrências por busca textual (outras linguagens; não analisadas sintaticamente)"),
    ):
        items = result[key]
        if result["totais"][key]:
            lines.append(f"{title} ({result['totais'][key]}):")
            lines += [_where(item) for item in items]
            if result["totais"][key] > len(items):
                lines.append(f"  ... e mais {result['totais'][key] - len(items)} (limite de {MAX_RESULTS} resultados).")
    if not result["totais"]["definicoes"] and (result["totais"]["usos"] or result["totais"]["importacoes"]):
        lines.append("Não encontrei a definição nos arquivos lidos (pode estar numa dependência externa).")
    if result["limite_atingido"]:
        lines.append("(A busca parou no limite de arquivos ou de bytes lidos; o resultado pode estar incompleto.)")
    return "\n".join(lines)


def summarize(result):
    """Referências para o histórico: símbolo, contagens e onde está definido (arquivo e linha)."""
    return {
        "resumo": True,
        "simbolo": result["simbolo"],
        "totais": result["totais"],
        "definicoes": [f"{d['arquivo']}:{d['linha']}" for d in result["definicoes"][:5]],
        "arquivos": list(dict.fromkeys(i["arquivo"] for key in ("definicoes", "importacoes", "usos", "ocorrencias_textuais") for i in result[key]))[:10],
        "truncado": result["truncado"],
        "limite_atingido": result["limite_atingido"],
    }
