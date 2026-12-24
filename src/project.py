"""Developer (S3, Entrega C): reconhece um projeto de software local sem executar nada.

Capacidade `analisar_projeto`. Tudo é determinístico e passa pela interface pública do Filesystem
(`walk_files` para varrer, `read_text` para ler), com a política da D-013:

- Declarado: o que um manifesto diz (`pyproject.toml`, `package.json`, `requirements*.txt`, `Cargo.toml`,
  `go.mod`, `*.csproj`), lido com `tomllib`, `json` e `xml.etree`, com arquivo e linha. Declarar uma
  dependência não prova que ela está instalada nem que o projeto roda.
- Detectado: o que o código mostra sem executar (linguagens pela extensão; `if __name__ == "__main__":`
  encontrado por `ast`, que analisa o texto sem importar o módulo).
- Provável: o que só o nome sugere (pasta `tests/`, `main.py`). Sempre com o motivo.

Sem manifesto, a resposta diz que não reconheceu um projeto. Nenhum `import`, subprocesso ou escrita.
"""

import ast
import json
import re
import tomllib
import xml.etree.ElementTree as ElementTree
from pathlib import PurePosixPath

import filesystem as fs
from execution import Refused

MAX_MANIFESTS = 10  # manifestos lidos por análise
MAX_ITEMS = 40  # dependências ou comandos mostrados por manifesto
MAX_PARSED_FILES = 200  # arquivos Python analisados com `ast` por análise
MAX_PARSED_BYTES = 2_000_000  # soma dos tamanhos analisados com `ast`
MAX_TOP_LEVEL = 30  # itens da estrutura de primeiro nível

LANGUAGES = {
    ".py": "Python", ".pyi": "Python", ".js": "JavaScript", ".mjs": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java", ".kt": "Kotlin", ".c": "C", ".h": "C",
    ".cpp": "C++", ".hpp": "C++", ".cs": "C#", ".go": "Go", ".rs": "Rust", ".rb": "Ruby", ".php": "PHP",
    ".sh": "Shell", ".ps1": "PowerShell", ".sql": "SQL", ".ino": "Arduino",
}
MANIFEST_NAMES = {"pyproject.toml", "package.json", "cargo.toml", "go.mod"}
_REQUIREMENTS = re.compile(r"^requirements[\w.\-]*\.txt$", re.I)
_REQUIREMENT_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._\-]*)")


def _is_manifest(name):
    lower = name.lower()
    return lower in MANIFEST_NAMES or bool(_REQUIREMENTS.match(name)) or lower.endswith(".csproj")


def _line_of(text, needle):
    """Primeira linha do manifesto em que o item aparece (para a fonte); None se não aparece literalmente."""
    for number, line in enumerate(text.split("\n"), 1):
        if needle in line:
            return number
    return None


def _items(text, values, kind):
    """Lista de itens (nome, linha) a partir de textos do manifesto, limitada."""
    items = []
    for value in values:
        if not isinstance(value, str) or not value.strip():
            continue
        items.append({"item": value.strip(), "linha": _line_of(text, value.strip()), "tipo": kind})
    return items


def _pyproject(text):
    data = tomllib.loads(text)
    project = data.get("project") if isinstance(data.get("project"), dict) else {}
    found = {"ecossistema": "Python", "nome": project.get("name"), "producao": [], "desenvolvimento": [], "comandos": [], "pontos_entrada": []}
    found["producao"] = _items(text, project.get("dependencies") or [], "producao")
    for group, deps in (project.get("optional-dependencies") or {}).items():
        found["desenvolvimento"] += _items(text, deps if isinstance(deps, list) else [], f"opcional ({group})")
    for group, deps in (data.get("dependency-groups") or {}).items():
        found["desenvolvimento"] += _items(text, deps if isinstance(deps, list) else [], f"grupo {group}")
    poetry = (data.get("tool") or {}).get("poetry") if isinstance(data.get("tool"), dict) else None
    if isinstance(poetry, dict):
        found["producao"] += _items(text, [k for k in (poetry.get("dependencies") or {}) if k != "python"], "producao")
        found["desenvolvimento"] += _items(text, list((poetry.get("dev-dependencies") or {})), "desenvolvimento")
    requires = project.get("requires-python")
    if isinstance(requires, str):
        found["versao_linguagem"] = {"item": f"Python {requires}", "linha": _line_of(text, "requires-python")}
    for name, target in (project.get("scripts") or {}).items():
        if isinstance(target, str):
            found["pontos_entrada"].append({"item": f"{name} = {target}", "linha": _line_of(text, target)})
    tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
    if isinstance(tool.get("pytest"), dict):
        found["testes"] = {"item": "pytest configurado em [tool.pytest]", "linha": _line_of(text, "[tool.pytest")}
    build = data.get("build-system") if isinstance(data.get("build-system"), dict) else {}
    if isinstance(build.get("build-backend"), str):
        found["tecnologias"] = [{"item": f"build: {build['build-backend']}", "linha": _line_of(text, "build-backend")}]
    return found


def _package_json(text):
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("package.json não é um objeto")
    found = {"ecossistema": "Node.js", "nome": data.get("name"), "comandos": [], "pontos_entrada": []}
    found["producao"] = _items(text, list(data.get("dependencies") or {}), "producao")
    found["desenvolvimento"] = _items(text, list(data.get("devDependencies") or {}), "desenvolvimento")
    for name, command in (data.get("scripts") or {}).items():
        if isinstance(command, str):
            found["comandos"].append({"item": f"{name}: {command}", "linha": _line_of(text, f'"{name}"')})
            if name == "test":
                found["testes"] = {"item": f"script test: {command}", "linha": _line_of(text, '"test"')}
    if isinstance(data.get("main"), str):
        found["pontos_entrada"].append({"item": f"main: {data['main']}", "linha": _line_of(text, '"main"')})
    bins = data.get("bin")
    if isinstance(bins, str):
        found["pontos_entrada"].append({"item": f"bin: {bins}", "linha": _line_of(text, '"bin"')})
    elif isinstance(bins, dict):
        found["pontos_entrada"] += [{"item": f"bin {k}: {v}", "linha": _line_of(text, f'"{k}"')} for k, v in bins.items() if isinstance(v, str)]
    engines = data.get("engines")
    if isinstance(engines, dict) and isinstance(engines.get("node"), str):
        found["versao_linguagem"] = {"item": f"Node.js {engines['node']}", "linha": _line_of(text, '"node"')}
    return found


def _cargo(text):
    data = tomllib.loads(text)
    package = data.get("package") if isinstance(data.get("package"), dict) else {}
    found = {"ecossistema": "Rust", "nome": package.get("name"), "comandos": [], "pontos_entrada": []}
    found["producao"] = _items(text, list(data.get("dependencies") or {}), "producao")
    found["desenvolvimento"] = _items(text, list(data.get("dev-dependencies") or {}), "desenvolvimento")
    for item in data.get("bin") or []:
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            found["pontos_entrada"].append({"item": f"bin {item.get('name', '')}: {item['path']}", "linha": _line_of(text, item["path"])})
    if isinstance(package.get("rust-version"), str):
        found["versao_linguagem"] = {"item": f"Rust {package['rust-version']}", "linha": _line_of(text, "rust-version")}
    return found


def _go_mod(text):
    found = {"ecossistema": "Go", "nome": None, "producao": [], "desenvolvimento": [], "comandos": [], "pontos_entrada": []}
    block = False
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.split("//", 1)[0].strip()
        if line.startswith("module "):
            found["nome"] = line.split(None, 1)[1]
        elif line.startswith("go "):
            found["versao_linguagem"] = {"item": f"Go {line.split(None, 1)[1]}", "linha": number}
        elif line.startswith("require ("):
            block = True
        elif block and line == ")":
            block = False
        elif (block or line.startswith("require ")) and line:
            parts = line.removeprefix("require ").split()
            if parts:
                found["producao"].append({"item": " ".join(parts[:2]), "linha": number, "tipo": "producao"})
    return found


def _requirements(text):
    found = {"ecossistema": "Python", "nome": None, "producao": [], "desenvolvimento": [], "comandos": [], "pontos_entrada": []}
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue  # opções do pip (-r, -e, --index-url) não são dependências
        if _REQUIREMENT_NAME.match(line):
            found["producao"].append({"item": line, "linha": number, "tipo": "producao"})
    return found


def _csproj(text):
    root = ElementTree.fromstring(text)  # sem DTD externa: o expat não busca entidades externas
    found = {"ecossistema": ".NET", "nome": None, "producao": [], "desenvolvimento": [], "comandos": [], "pontos_entrada": []}
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "PackageReference" and element.get("Include"):
            found["producao"].append({"item": element.get("Include"), "linha": _line_of(text, element.get("Include")), "tipo": "producao"})
        elif tag == "TargetFramework" and element.text:
            found["versao_linguagem"] = {"item": element.text.strip(), "linha": _line_of(text, "<TargetFramework>")}
        elif tag == "OutputType" and (element.text or "").strip().lower() == "exe":
            found["pontos_entrada"].append({"item": "OutputType Exe (aplicação executável)", "linha": _line_of(text, "<OutputType>")})
    return found


def _parser(name):
    lower = name.lower()
    if lower == "pyproject.toml":
        return _pyproject
    if lower == "package.json":
        return _package_json
    if lower == "cargo.toml":
        return _cargo
    if lower == "go.mod":
        return _go_mod
    if lower.endswith(".csproj"):
        return _csproj
    return _requirements


def _main_guard(tree):
    """True se o módulo tem `if __name__ == "__main__":` no nível superior (achado por AST, sem executar)."""
    for node in tree.body:
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
            names = [node.test.left, *node.test.comparators]
            texts = {n.id for n in names if isinstance(n, ast.Name)} | {n.value for n in names if isinstance(n, ast.Constant)}
            if {"__name__", "__main__"} <= texts:
                return node.lineno
    return None


def analyze(caminho=None):
    walked = fs.walk_files(caminho)
    folder = walked["pasta"]
    files = walked["arquivos"]
    notes = []
    manifests, failures = [], []
    candidates = [(rel, size) for rel, size in files if _is_manifest(PurePosixPath(rel).name) and rel.count("/") <= 1]
    candidates.sort(key=lambda item: (item[0].count("/"), item[0].lower()))
    if len(candidates) > MAX_MANIFESTS:
        notes.append(f"Li só os primeiros {MAX_MANIFESTS} de {len(candidates)} manifestos.")
    for rel, _ in candidates[:MAX_MANIFESTS]:
        try:
            text = fs.read_text(str(folder / rel))["texto"]
            parsed = _parser(PurePosixPath(rel).name)(text)
        except Refused as error:
            failures.append({"arquivo": rel, "motivo": str(error)})
            continue
        except (ValueError, ElementTree.ParseError, tomllib.TOMLDecodeError, TypeError, AttributeError):
            failures.append({"arquivo": rel, "motivo": "manifesto inválido; não consegui interpretá-lo"})
            continue
        for key in ("producao", "desenvolvimento", "comandos"):
            items = parsed.get(key) or []
            parsed[f"{key}_total"] = len(items)
            parsed[key] = items[:MAX_ITEMS]
        manifests.append({"arquivo": rel, **parsed})

    languages = {}
    for rel, _ in files:
        language = LANGUAGES.get(PurePosixPath(rel).suffix.lower())
        if language:
            languages[language] = languages.get(language, 0) + 1

    entry_points, parsed_files, parsed_bytes, parse_limited = [], 0, 0, False
    for rel, size in files:
        path = PurePosixPath(rel)
        if path.suffix.lower() != ".py":
            continue
        if path.name == "__main__.py":
            entry_points.append({"item": rel, "motivo": "arquivo __main__.py (python -m)", "nivel": "detectado"})
        if parsed_files >= MAX_PARSED_FILES or parsed_bytes + size > MAX_PARSED_BYTES:
            parse_limited = True
            continue
        try:
            tree = ast.parse(fs.read_text(str(folder / rel))["texto"])
        except (Refused, SyntaxError, ValueError, RecursionError, MemoryError):
            continue
        parsed_files += 1
        parsed_bytes += size
        line = _main_guard(tree)
        if line:
            entry_points.append({"item": rel, "linha": line, "motivo": 'if __name__ == "__main__":', "nivel": "detectado"})
    if parse_limited:
        notes.append(f"Analisei com AST só {parsed_files} arquivos Python (limite de {MAX_PARSED_FILES} arquivos ou {MAX_PARSED_BYTES} bytes).")

    names = {rel.lower() for rel, _ in files}
    likely, detected = [], {entry["item"] for entry in entry_points}
    for rel, _ in files:
        if rel in detected:
            continue
        name = PurePosixPath(rel).name.lower()
        if name in ("main.py", "app.py", "index.js", "main.go", "main.rs", "program.cs") and rel.count("/") <= 1:
            likely.append({"item": rel, "motivo": "nome comum de ponto de entrada"})
    tests = sorted({rel.split("/")[0] + "/" for rel in names if rel.split("/")[0] in ("tests", "test", "__tests__", "spec")})
    test_files = sum(
        1 for rel in names
        if re.search(r"(^|/)(test_[^/]+\.py|[^/]+_test\.(py|go)|[^/]+\.(test|spec)\.[jt]sx?)$", rel)
    )
    docs = sorted(rel for rel, _ in files if PurePosixPath(rel).name.lower().startswith("readme") and rel.count("/") == 0)
    docs += ["docs/"] if any(rel.startswith("docs/") for rel in names) else []
    markdown = sum(1 for rel in names if rel.endswith((".md", ".rst")))

    top = {}
    for rel, _ in files:
        head, _, rest = rel.partition("/")
        key = head + "/" if rest else head
        top[key] = top.get(key, 0) + 1
    structure = sorted(top.items(), key=lambda item: (not item[0].endswith("/"), item[0].lower()))
    if len(structure) > MAX_TOP_LEVEL:
        notes.append(f"Estrutura: mostro {MAX_TOP_LEVEL} de {len(structure)} itens do primeiro nível.")

    return {
        "pasta": str(folder),
        "reconhecido": bool(manifests),
        "manifestos": manifests,
        "manifestos_invalidos": failures,
        "linguagens": sorted(languages.items(), key=lambda item: (-item[1], item[0])),
        "pontos_entrada_detectados": entry_points[:MAX_ITEMS],
        "pontos_entrada_provaveis": likely[:MAX_ITEMS],
        "testes": {"pastas": tests, "arquivos": test_files},
        "documentacao": {"arquivos": docs, "markdown": markdown},
        "estrutura": [{"item": k, "arquivos": v} for k, v in structure[:MAX_TOP_LEVEL]],
        "arquivos_analisados": len(files),
        "limite_atingido": walked["limite_atingido"],
        "observacoes": notes,
    }


# ---------- apresentação ----------

def _src(manifest, item):
    line = item.get("linha")
    return f"{manifest}, linha {line}" if line else manifest


def _render_items(lines, title, manifest, items, total):
    if not items:
        return
    lines.append(f"  {title} ({total}):")
    lines += [
        f"    - {item['item']}" + (f" [{item['tipo']}]" if item.get("tipo") not in (None, "producao", "desenvolvimento") else "")
        + f" ({_src(manifest, item)})"
        for item in items
    ]
    if total > len(items):
        lines.append(f"    ... e mais {total - len(items)}.")


def render(result):
    if result.get("resumo"):  # versão do histórico: só referências
        found = ", ".join(result["manifestos"]) or "nenhum manifesto"
        return f"Analisei o projeto em {result['pasta']} ({found}; linguagens: {', '.join(result['linguagens']) or 'nenhuma'})."
    lines = [f"Projeto em {result['pasta']}:"]
    if not result["reconhecido"]:
        lines.append("Não reconheci um projeto de software aqui: não encontrei manifesto (pyproject.toml, package.json, "
                     "requirements.txt, Cargo.toml, go.mod ou .csproj) na pasta nem no primeiro nível de subpastas.")
    for manifest in result["manifestos"]:
        name = f" '{manifest['nome']}'" if manifest.get("nome") else ""
        lines.append(f"Declarado em {manifest['arquivo']}: projeto {manifest['ecossistema']}{name}.")
        if manifest.get("versao_linguagem"):
            lines.append(f"  Versão exigida: {manifest['versao_linguagem']['item']} ({_src(manifest['arquivo'], manifest['versao_linguagem'])})")
        _render_items(lines, "Dependências de produção", manifest["arquivo"], manifest["producao"], manifest["producao_total"])
        _render_items(lines, "Dependências de desenvolvimento ou opcionais", manifest["arquivo"], manifest["desenvolvimento"], manifest["desenvolvimento_total"])
        _render_items(lines, "Comandos declarados", manifest["arquivo"], manifest["comandos"], manifest["comandos_total"])
        for entry in manifest.get("pontos_entrada") or []:
            lines.append(f"  Ponto de entrada declarado: {entry['item']} ({_src(manifest['arquivo'], entry)})")
        if manifest.get("testes"):
            lines.append(f"  Testes: {manifest['testes']['item']} ({_src(manifest['arquivo'], manifest['testes'])})")
        for tech in manifest.get("tecnologias") or []:
            lines.append(f"  {tech['item']} ({_src(manifest['arquivo'], tech)})")
    for failure in result["manifestos_invalidos"]:
        lines.append(f"Não li {failure['arquivo']}: {failure['motivo']}")
    if result["manifestos"]:
        lines.append("Dependências declaradas não comprovam que estão instaladas nem que o projeto roda.")
    if result["linguagens"]:
        langs = ", ".join(f"{name} ({count} arquivos)" for name, count in result["linguagens"])
        lines.append(f"Linguagens detectadas pela extensão dos arquivos: {langs}.")
    for entry in result["pontos_entrada_detectados"]:
        where = f"{entry['item']}, linha {entry['linha']}" if entry.get("linha") else entry["item"]
        lines.append(f"Ponto de entrada detectado no código: {where} ({entry['motivo']}).")
    for entry in result["pontos_entrada_provaveis"]:
        lines.append(f"Provável ponto de entrada (só pelo nome, não confirmado): {entry['item']}.")
    tests = result["testes"]
    if tests["pastas"] or tests["arquivos"]:
        folders = ", ".join(tests["pastas"]) or "nenhuma pasta de testes"
        lines.append(f"Testes (pelo nome, não executados): {folders}; {tests['arquivos']} arquivo(s) com nome de teste.")
    elif result["reconhecido"]:
        lines.append("Não encontrei pasta nem arquivos com nome de teste.")
    docs = result["documentacao"]
    if docs["arquivos"] or docs["markdown"]:
        lines.append(f"Documentação: {', '.join(docs['arquivos']) or 'sem README na raiz'}; {docs['markdown']} arquivo(s) Markdown/reST.")
    if result["estrutura"]:
        lines.append("Estrutura (primeiro nível, arquivos analisados):")
        lines += [f"  {entry['item']}" + (f" ({entry['arquivos']} arquivos)" if entry["item"].endswith("/") else "") for entry in result["estrutura"]]
    lines += result["observacoes"]
    if result["limite_atingido"]:
        lines.append("(Varredura interrompida no limite de itens ou de profundidade; o resultado pode estar incompleto.)")
    return "\n".join(lines)


def summarize(result):
    """Só referências para o histórico: nada de listas de dependências nem textos de manifesto."""
    return {
        "resumo": True,
        "pasta": result["pasta"],
        "reconhecido": result["reconhecido"],
        "manifestos": [m["arquivo"] for m in result["manifestos"]],
        "linguagens": [name for name, _ in result["linguagens"][:5]],
        "pontos_entrada": [e["item"] for e in result["pontos_entrada_detectados"][:5]],
        "limite_atingido": result["limite_atingido"],
    }
