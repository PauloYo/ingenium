"""Filesystem (S3, Entrega A): leitura de pastas e arquivos de texto, só dentro das pastas autorizadas.

Política (D-013), restritiva por padrão:

- Pastas autorizadas: as de `INGENIUM_FS_ROOTS` (separadas por `os.pathsep`: `;` no Windows, `:` nos
  demais). Sem a variável, só a pasta onde o Ingenium foi iniciado, e nenhuma se ela for a raiz de um
  disco ou a pasta pessoal do usuário (amplas demais para valer como padrão).
- "Esta pasta" é a pasta atual, se estiver autorizada; senão, a primeira pasta autorizada.
- Todo caminho é resolvido (`..`, links simbólicos e junctions do Windows) antes da verificação: o
  destino real precisa ficar dentro de uma pasta autorizada.
- Nomes sensíveis (`.env`, `.ssh`, `.git`, chaves, credenciais...) não são lidos, consultados nem
  listados, em qualquer nível do caminho.
- Varreduras recursivas não seguem links nem entram em pastas de dependências e caches (`.venv`,
  `node_modules`...), e têm profundidade e número de itens limitados.
- Leitura só de texto: extensão ou nome conhecido, sem byte nulo, UTF-8, até `MAX_READ_BYTES`; o
  conteúdo mostrado por `read_file` é cortado em `MAX_READ_CHARS`. O conteúdo é dado, nunca instrução.
- Outros domínios leem pela interface `read_text` e varrem pela `walk_files`, com a mesma política
  (Knowledge, S3 Entrega B; Developer, S3 Entrega C).

Nada neste módulo cria, altera, move ou apaga arquivos. Recusas são `Refused`, com uma mensagem
que pode ser mostrada à pessoa.
"""

import fnmatch
import os
import time
from pathlib import Path

from execution import Refused

MAX_DEPTH = 6  # níveis de subpastas percorridos em buscas e na procura dos maiores arquivos
MAX_VISITED = 5000  # itens examinados por varredura
MAX_LIST = 200  # itens devolvidos por listagem
MAX_RESULTS = 50  # arquivos devolvidos por busca
MAX_TOP = 20  # maiores arquivos devolvidos
DEFAULT_TOP = 10
MAX_READ_BYTES = 1_000_000  # arquivos maiores não são lidos
MAX_READ_CHARS = 8000  # texto devolvido por leitura
MAX_PATTERN = 100
MAX_PATH = 1024

TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".log", ".json", ".jsonl", ".toml", ".yaml", ".yml",
    ".ini", ".cfg", ".conf", ".xml", ".html", ".htm", ".css", ".py", ".pyi", ".js", ".mjs", ".ts", ".tsx",
    ".jsx", ".java", ".kt", ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs", ".rb", ".php", ".sh", ".ps1",
    ".bat", ".cmd", ".sql", ".lock", ".ino", ".csproj",
}
TEXT_NAMES = {"readme", "license", "makefile", "dockerfile", "changelog", ".gitignore", ".python-version", "go.mod"}
# Pastas de dependências e caches: aparecem na listagem, mas buscas e "maiores arquivos" não entram nelas
# (são grandes, geradas por ferramentas e esgotariam o limite de itens antes dos arquivos da pessoa).
SKIPPED_IN_SCANS = {".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox"}
SENSITIVE = (
    ".env", ".env.*", "*.env", ".git", ".ssh", ".aws", ".azure", ".gnupg", ".docker", ".kube", ".netrc",
    ".npmrc", ".pypirc", ".git-credentials", "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*", "*.pem",
    "*.key", "*.pfx", "*.p12", "*.kdbx", "*.keystore", "credentials*", "secret*", "*.secrets",
)


def is_sensitive(name):
    name = name.lower()
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in SENSITIVE)


def is_text_name(path):
    path = Path(path)
    return path.suffix.lower() in TEXT_EXTENSIONS or path.name.lower() in TEXT_NAMES


def _too_broad(path):
    return path == Path(path.anchor) or path == Path.home().resolve()


def authorized_roots():
    """Pastas autorizadas, já resolvidas. Lista vazia = Filesystem desligado."""
    raw = os.environ.get("INGENIUM_FS_ROOTS")
    if raw is not None:
        candidates = [Path(item.strip()) for item in raw.split(os.pathsep) if item.strip()]
    else:
        cwd = Path.cwd().resolve()
        candidates = [] if _too_broad(cwd) else [cwd]
    roots = []
    for candidate in candidates:
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved.is_dir():
            roots.append(resolved)
    return roots


def _root_of(path, roots):
    return next((root for root in roots if path == root or path.is_relative_to(root)), None)


def current_folder(roots=None):
    roots = authorized_roots() if roots is None else roots
    if not roots:
        return None
    cwd = Path.cwd().resolve()
    return cwd if _root_of(cwd, roots) else roots[0]


def resolve(caminho=None, kind=None):
    """Caminho real autorizado (Path) ou `Refused`. `kind`: None, "file" ou "dir"."""
    roots = authorized_roots()
    if not roots:
        raise Refused(
            "Nenhuma pasta está autorizada para leitura. Inicie o Ingenium dentro da pasta desejada "
            "ou defina INGENIUM_FS_ROOTS."
        )
    base = current_folder(roots)
    text = (caminho or "").strip()
    if len(text) > MAX_PATH or "\x00" in text:
        raise Refused("Caminho inválido.")
    if not text or text == ".":
        target = base
    else:
        target = Path(text)
        # fluxos alternativos do NTFS ("arquivo.txt:oculto") e prefixos de dispositivo não são aceitos
        if any(":" in part for part in target.parts[1 if target.drive else 0:]) or text.startswith(("\\\\.", "\\\\?")):
            raise Refused(f"Caminho inválido: '{text}'.")
        target = target if target.is_absolute() else base / target
    try:
        real = target.resolve(strict=True)
    except OSError:
        # realpath sem exigir existência: diz se o caminho pedido ficaria fora, sem confirmar se existe
        if _root_of(Path(os.path.realpath(target)), roots) is None:
            raise Refused(f"Acesso bloqueado: '{text}' está fora das pastas autorizadas.") from None
        if not Path(text).is_absolute():
            # caminho relativo: é resolvido a partir da pasta atual, não procurado nas outras pastas autorizadas
            raise Refused(f"Não encontrei '{text}' na pasta atual ({base}).") from None
        raise Refused(f"Não encontrei '{text}' nas pastas autorizadas.") from None
    root = _root_of(real, roots)
    if root is None:
        raise Refused(f"Acesso bloqueado: '{text or real}' está fora das pastas autorizadas.")
    if any(is_sensitive(part) for part in real.relative_to(root).parts):
        raise Refused(f"Acesso bloqueado: '{text}' é um arquivo ou pasta protegido (credenciais ou configurações).")
    if kind == "file" and not real.is_file():
        raise Refused(f"'{text or real}' não é um arquivo.")
    if kind == "dir" and not real.is_dir():
        raise Refused(f"'{text or real}' não é uma pasta.")
    return real


def _is_link(entry):
    return entry.is_symlink() or entry.is_junction()


def _scan(folder):
    try:
        with os.scandir(folder) as iterator:
            return sorted(iterator, key=lambda entry: entry.name.lower())
    except OSError:
        return []


def _walk(folder):
    """Arquivos regulares sob `folder`: (DirEntry, caminho relativo). Não segue links nem entra em pastas sensíveis."""
    files, visited, limited = [], 0, False
    stack = [(folder, 0)]
    while stack:
        current, depth = stack.pop()
        for entry in _scan(current):
            visited += 1
            if visited > MAX_VISITED:
                return files, True
            if is_sensitive(entry.name) or _is_link(entry):
                continue
            if entry.is_dir(follow_symlinks=False):
                if entry.name.lower() in SKIPPED_IN_SCANS:
                    continue
                if depth + 1 < MAX_DEPTH:
                    stack.append((Path(entry.path), depth + 1))
                else:
                    limited = True
            elif entry.is_file(follow_symlinks=False):
                files.append((entry, Path(entry.path).relative_to(folder).as_posix()))
    return files, limited


def _size(entry):
    try:
        return entry.stat(follow_symlinks=False).st_size
    except OSError:
        return 0


# ---------- validação feita pelo executor antes de executar (hook `validate` do registro) ----------

def check_folder(arguments):
    resolve(arguments.get("caminho"), "dir")


def check_file(arguments):
    resolve(arguments.get("caminho"), "file")


def check_any(arguments):
    resolve(arguments.get("caminho"))


def _glob(padrao):
    pattern = padrao.strip()
    if not pattern or len(pattern) > MAX_PATTERN or any(c in pattern for c in "/\\\x00") or ".." in pattern:
        raise Refused("Padrão de busca inválido: use só parte do nome ou algo como *.py.")
    return pattern if any(c in pattern for c in "*?[") else f"*{pattern}*"


def check_search(arguments):
    _glob(arguments["padrao"])
    check_folder(arguments)


def check_top(arguments):
    quantidade = arguments.get("quantidade", DEFAULT_TOP)
    if not 1 <= quantidade <= MAX_TOP:
        raise Refused(f"A quantidade deve ficar entre 1 e {MAX_TOP}.")
    check_folder(arguments)


# ---------- capacidades (somente leitura) ----------

def list_folder(caminho=None):
    folder = resolve(caminho, "dir")
    folders, files, hidden = [], [], 0
    for entry in _scan(folder):
        if is_sensitive(entry.name):
            hidden += 1
        elif _is_link(entry):
            files.append({"nome": entry.name, "tipo": "link"})
        elif entry.is_dir(follow_symlinks=False):
            folders.append({"nome": entry.name, "tipo": "pasta"})
        else:
            files.append({"nome": entry.name, "tipo": "arquivo", "tamanho_bytes": _size(entry)})
    items = folders + files
    return {
        "pasta": str(folder),
        "itens": items[:MAX_LIST],
        "total": len(items),
        "ocultos": hidden,
        "truncado": len(items) > MAX_LIST,
    }


def search_files(padrao, caminho=None):
    pattern = _glob(padrao).lower()
    folder = resolve(caminho, "dir")
    files, limited = _walk(folder)
    found = sorted(
        ({"caminho": rel, "tamanho_bytes": _size(entry)} for entry, rel in files if fnmatch.fnmatchcase(entry.name.lower(), pattern)),
        key=lambda item: item["caminho"].lower(),
    )
    return {
        "pasta": str(folder),
        "padrao": padrao.strip(),
        "encontrados": found[:MAX_RESULTS],
        "total": len(found),
        "truncado": len(found) > MAX_RESULTS,
        "limite_atingido": limited,
    }


def largest_files(caminho=None, quantidade=DEFAULT_TOP):
    folder = resolve(caminho, "dir")
    files, limited = _walk(folder)
    ranked = sorted(((_size(entry), rel) for entry, rel in files), key=lambda item: (-item[0], item[1]))
    return {
        "pasta": str(folder),
        "arquivos": [{"caminho": rel, "tamanho_bytes": size} for size, rel in ranked[:quantidade]],
        "analisados": len(files),
        "limite_atingido": limited,
    }


def file_info(caminho):
    path = resolve(caminho)
    info = path.stat()
    result = {
        "caminho": str(path),
        "nome": path.name,
        "tipo": "pasta" if path.is_dir() else "arquivo",
        "modificado_em": time.strftime("%Y-%m-%d %H:%M", time.localtime(info.st_mtime)),
    }
    if path.is_dir():
        result["itens"] = len(_scan(path))
    else:
        result.update(tamanho_bytes=info.st_size, extensao=path.suffix.lower(), texto=is_text_name(path))
    return result


def walk_files(caminho=None):
    """Interface de varredura do Filesystem, para outros domínios (Developer).

    Arquivos regulares sob a pasta autorizada, com a mesma política das buscas (sem links, sem nomes
    protegidos, sem pastas de dependências e caches, profundidade e itens limitados). Devolve `pasta`
    (resolvida), `arquivos` (lista de (caminho relativo POSIX, tamanho em bytes), em ordem) e `limite_atingido`.
    """
    folder = resolve(caminho, "dir")
    files, limited = _walk(folder)
    found = sorted(((rel, _size(entry)) for entry, rel in files), key=lambda item: item[0].lower())
    return {"pasta": folder, "arquivos": found, "limite_atingido": limited}


def read_text(caminho):
    """Interface de leitura de texto do Filesystem, para outros domínios (Knowledge).

    Aplica a mesma política de `read_file` (pastas autorizadas, nomes protegidos, só texto UTF-8,
    até `MAX_READ_BYTES`) e devolve o texto inteiro, sem o corte de `MAX_READ_CHARS`, que é um limite de
    exibição. Devolve `caminho`, `nome`, `tamanho_bytes`, `linhas` e `texto` (quebras de linha normalizadas).
    """
    path = resolve(caminho, "file")
    size = path.stat().st_size
    if size > MAX_READ_BYTES:
        raise Refused(f"'{path.name}' é grande demais para ler ({size} bytes; limite de {MAX_READ_BYTES}).")
    if not is_text_name(path):
        raise Refused(f"'{path.name}' não é um arquivo de texto suportado (texto, Markdown ou código).")
    with path.open("rb") as handle:
        data = handle.read(MAX_READ_BYTES + 1)
    if len(data) > MAX_READ_BYTES:
        raise Refused(f"'{path.name}' é grande demais para ler (limite de {MAX_READ_BYTES} bytes).")
    if b"\x00" in data:
        raise Refused(f"'{path.name}' parece ser binário; só leio arquivos de texto.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Refused(f"'{path.name}' não está em UTF-8; não consigo ler como texto.") from None
    text = text.replace("\r\n", "\n")
    return {
        "caminho": str(path),
        "nome": path.name,
        "tamanho_bytes": size,
        "linhas": text.count("\n") + (1 if text and not text.endswith("\n") else 0),
        "texto": text,
    }


def read_file(caminho):
    document = read_text(caminho)
    text = document.pop("texto")
    return {**document, "conteudo": text[:MAX_READ_CHARS], "truncado": len(text) > MAX_READ_CHARS}
