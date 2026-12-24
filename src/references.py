"""Referências estruturadas da sessão (P1.1 e P1.2 da Entrega C): o que as capacidades determinísticas localizaram.

Uma referência é um arquivo, uma pasta ou um símbolo que uma capacidade autorizada devolveu num campo estruturado do
resultado (o `references` de cada entrada do registro). Ela serve só para duas coisas:

- procedência (grounding): um nome proposto pelo modelo vale se a pessoa o escreveu ou se é uma referência;
- endereço: "executor.py", que não existe na pasta atual, é o "src/atlas/executor.py" que uma busca já localizou.

Uma referência nunca é uma autorização. Quem a usa passa de novo pelo executor e pelo Filesystem, que conferem o
caminho para aquela operação, naquele momento. Não viram referência: conteúdo de arquivo, texto da Knowledge ou do
modelo, comentários e nomes lidos dentro do código, valores declarados em manifestos e mensagens de commit. As
referências vivem só em memória, durante os turnos que a sessão guarda.
"""

import os
from dataclasses import dataclass
from pathlib import Path

import filesystem as fs

FILE, FOLDER, SYMBOL, ANY = "arquivo", "pasta", "simbolo", "recurso"
MAX_PER_TURN = 200  # referências guardadas por turno


@dataclass(frozen=True)
class Reference:
    kind: str  # FILE, FOLDER ou SYMBOL
    name: str  # caminho absoluto (arquivo, pasta) ou nome do símbolo
    source: str = ""  # capacidade que a devolveu
    files: tuple = ()  # símbolo: arquivos onde está definido


def under(folder, names, kind=FILE):
    """Referências para caminhos relativos a uma pasta do resultado."""
    return [Reference(kind, str(Path(folder) / name)) for name in names]


def collect(entries, capabilities):
    """Referências das consultas executadas, na ordem, declaradas pelo `references` de cada capacidade."""
    found = {}
    for entry in entries:
        declared = capabilities.get(entry.get("name"), {}).get("references") if entry.get("executed") else None
        for item in declared(entry["result"]) if declared else []:
            found.setdefault((item.kind, item.name), Reference(item.kind, item.name, entry["name"], item.files))
    return list(found.values())[:MAX_PER_TURN]


def _normal(value):
    text = value.strip().replace("\\", "/").rstrip("/")
    return (text[2:] if text.startswith("./") else text).lower()


def _matches(value, reference, kind):
    if reference.kind == SYMBOL:
        return kind in (SYMBOL, FILE, ANY, None) and value.strip() == reference.name
    if kind == SYMBOL or kind in (FILE, FOLDER) and reference.kind != kind:
        return False
    text, path = _normal(value), _normal(reference.name)
    return bool(text) and ".." not in text.split("/") and (path == text or path.endswith("/" + text))


def find(value, kind, turns):
    """Referências que o valor nomeia, no turno mais recente que tem alguma. `turns`: listas, da mais antiga à atual."""
    for turn in reversed(turns):
        found = [reference for reference in turn if _matches(value, reference, kind)]
        if found:
            return found
    return []


def display(path):
    """O caminho como argumento: relativo à pasta atual quando está dentro dela, senão absoluto."""
    base = fs.current_folder()
    if base is not None and Path(path).is_relative_to(base):
        return Path(path).relative_to(base).as_posix()
    return str(path)


def locate(value, kind, turns):
    """(argumento, referência) do único arquivo ou pasta que o valor nomeia, ou None para usar o valor como veio.

    Só vale para um nome relativo que não existe na pasta atual: um caminho que existe, um absoluto ou um com `..`
    nunca é trocado, então uma recusa do Filesystem continua sendo uma recusa. Com mais de um candidato não há
    palpite. O nome de um símbolo no lugar de um arquivo leva ao arquivo da definição, se houver um só.
    """
    base = fs.current_folder()
    text = value.strip()
    if base is None or kind not in (FILE, FOLDER, ANY) or not text or "\x00" in text:
        return None
    if Path(text).is_absolute() or ".." in text.replace("\\", "/").split("/") or os.path.lexists(base / text):
        return None
    found = find(value, kind, turns)
    # um arquivo com esse nome vale mais que um símbolo com o mesmo nome
    exact = [reference for reference in found if reference.kind != SYMBOL]
    paths = {path: r for r in exact or found for path in (r.files if r.kind == SYMBOL else (r.name,))}
    if len(paths) != 1:
        return None
    (path, reference), = paths.items()
    return display(path), reference
