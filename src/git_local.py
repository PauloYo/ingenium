"""Developer (S3, Entrega C): consultas somente leitura a repositórios Git locais.

Este módulo é a única interface do Ingenium com o Git. Ele expõe funções Python (estado, commits,
estatística e texto das alterações locais), nunca um comando: o modelo escolhe uma capacidade e argumentos
tipados, e a linha de comando é montada aqui, a partir de uma lista fechada de operações.

Garantias, impostas pelo código (D-015, proposta):

1. Pré-validação sem rodar o Git. Antes de qualquer subprocesso, o código encontra a raiz pelo caminho
   (só verifica se `.git` existe nos ancestrais) e recusa:
   - raiz fora das pastas autorizadas (a pasta autorizada é uma subpasta de um repositório maior);
   - `.git` que não é uma pasta real (arquivo de worktree ou submódulo, link simbólico, junction);
   - `commondir`, `objects/info/alternates`, `.gitmodules` ou `.git/modules` (diretório comum externo,
     objetos em outro lugar, submódulos);
   - configuração local com qualquer chave fora de uma lista positiva (inclui `include`/`includeIf`,
     filtros, textconv, fsmonitor, hooks, aliases, clones parciais e extensões) ou em formato que o
     analisador estrito não reconhece. Na dúvida, recusa.
   Ler `.git/config` e verificar a existência desses caminhos é uma exceção interna e delimitada à D-013:
   nada disso volta à pessoa nem ao modelo.
2. Execução controlada. Executável `git` com caminho absoluto, procurado só em pastas absolutas do PATH
   fora da pasta atual e das pastas autorizadas (no Windows, o binário real do Git for Windows em vez do
   lançador `cmd\\git.exe`, quando existe). Lista de argumentos, sem shell, `stdin` fechado, ambiente
   mínimo montado do zero (nenhuma variável `GIT_*` herdada), configuração de sistema e global desligadas,
   sem pager, sem prompt, sem rede (`protocol.allow=never`, sem lazy fetch), sem external diff, textconv,
   fsmonitor, assinaturas e locks opcionais (o `status` não regrava o índice).
3. Limites durante a execução: timeout de `TIMEOUT_S` e no máximo `MAX_OUTPUT_BYTES` somando stdout e
   stderr, contados enquanto o processo roda; ao passar de um deles, o processo é encerrado e coletado.
4. Dados protegidos: caminhos com nomes protegidos da D-013 (inclusive o nome antigo de uma renomeação)
   são filtrados antes de qualquer pedido de diff, e o diff é pedido só para caminhos elegíveis, um
   arquivo por vez, com pathspec literal depois de `--`. Diff binário não é devolvido. Do histórico saem
   só metadados (hash curto, data, autor, assunto), nunca o conteúdo de commits antigos.
5. Revalidação: cada consulta repete a pré-validação e confere, ao final, se a configuração local mudou
   durante a execução (se mudou, o resultado é descartado). Não há isolamento completo do sistema
   operacional: um processo concorrente pode alterar o repositório entre a validação e a execução (TOCTOU).

Recusas são `Refused`, com mensagem para a pessoa.
"""

import hashlib
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import filesystem as fs
from execution import Refused

TIMEOUT_S = 5
MAX_OUTPUT_BYTES = 200_000  # stdout + stderr por subprocesso, contados durante a captura
MAX_CONFIG_BYTES = 64_000
DEFAULT_COMMITS = 10
MAX_COMMITS = 20
MAX_DIFF_FILES = 20
MAX_LISTED = 50  # arquivos listados por estado
_CHUNK = 65_536

# Chaves aceitas na configuração local (lista positiva). Qualquer outra recusa o repositório.
_ALLOWED_CORE = {
    "repositoryformatversion", "filemode", "bare", "logallrefupdates", "ignorecase", "precomposeunicode",
    "symlinks", "autocrlf", "eol", "safecrlf", "checkstat", "trustctime",
}
_ALLOWED_SUBSECTION = {
    "remote": {"url", "fetch", "pushurl", "tagopt", "prune", "mirror"},
    "branch": {"remote", "merge", "rebase", "pushremote", "description"},
}
_ALLOWED_PLAIN = {
    "user": {"name", "email"},
    "pull": {"rebase", "ff"},
    "push": {"default", "autosetupremote"},
    "init": {"defaultbranch"},
    "fetch": {"prune"},
    "lfs": {"repositoryformatversion"},
    "gui": {"wmstate", "geometry"},
}
_SECTION = re.compile(r'^\[\s*([A-Za-z0-9.-]+)(?:\s+"((?:[^"\\\n]|\\.)*)")?\s*\]$')
_KEY = re.compile(r"^([A-Za-z][A-Za-z0-9-]*)\s*(?:=\s*(.*))?$")
_TRUSTED_VALUES = {"core.autocrlf": {"true", "false", "input"}, "core.eol": {"lf", "crlf", "native"}}
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u0080-\u009f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")


def clean(text, limit=200):
    """Texto de metadado do Git (assunto, autor, branch, caminho) seguro para a CLI: sem caracteres de
    controle nem de direção, numa linha, com tamanho limitado. Continua sendo dado não confiável."""
    text = _CONTROL.sub("?", str(text)).replace("\n", " ").replace("\r", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---------- executável e ambiente ----------

def _untrusted_dirs():
    dirs = [Path.cwd().resolve()]
    try:
        dirs += fs.authorized_roots()
    except OSError:
        pass
    return dirs


def _inside(path, folders):
    return any(path == folder or path.is_relative_to(folder) for folder in folders)


def _search_path():
    """Pastas do PATH aceitáveis para procurar o Git: absolutas, existentes e fora das pastas não confiáveis."""
    untrusted = _untrusted_dirs()
    found = []
    for raw in os.environ.get("PATH", "").split(os.pathsep):
        raw = raw.strip().strip('"')
        if not raw or not os.path.isabs(raw):
            continue  # entrada relativa ou vazia equivale à pasta atual
        try:
            folder = Path(raw).resolve(strict=True)
        except OSError:
            continue
        if folder.is_dir() and not _inside(folder, untrusted) and folder not in found:
            found.append(folder)
    return found


def find_git():
    """Caminho absoluto do Git, ou `Refused`. Nunca procura na pasta atual nem nas pastas autorizadas."""
    names = ("git.exe",) if sys.platform == "win32" else ("git",)
    untrusted = _untrusted_dirs()
    for folder in _search_path():
        for name in names:
            candidate = folder / name
            if not (candidate.is_file() and os.access(candidate, os.X_OK)):
                continue
            real = candidate.resolve()
            if _inside(real, untrusted):
                continue
            if sys.platform == "win32":
                # Git for Windows: cmd\git.exe é um lançador que inicia mingw64\bin\git.exe. Usar o binário real
                # evita deixar um processo filho vivo quando o timeout encerra o lançador.
                for inner in ("mingw64", "clangarm64", "mingw32"):
                    direct = real.parent.parent / inner / "bin" / "git.exe"
                    if real.parent.name.lower() == "cmd" and direct.is_file():
                        return direct
            return real
    raise Refused("Não encontrei o Git instalado (procurei no PATH, fora da pasta atual e das pastas autorizadas).")


def _environment(git):
    """Ambiente mínimo, montado do zero: nenhuma variável GIT_* ou de configuração é herdada."""
    path = os.pathsep.join(str(folder) for folder in [git.parent, *_search_path()])
    env = {
        "PATH": path,
        "LC_ALL": "C",
        "LANG": "C",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_ATTR_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS": "",
        "SSH_ASKPASS": "",
        "GIT_PAGER": "",
        "PAGER": "",
        "GIT_OPTIONAL_LOCKS": "0",
        "GIT_NO_LAZY_FETCH": "1",
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_LITERAL_PATHSPECS": "1",
        "GIT_ALLOW_PROTOCOL": "",
        "GIT_ADVICE": "0",
    }
    for name in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "COMSPEC"):  # necessárias para processos no Windows
        if name in os.environ and sys.platform == "win32":
            env[name] = os.environ[name]
    return env


def _overrides(trusted):
    flags = {
        "core.fsmonitor": "false",
        "core.untrackedCache": "false",
        "core.pager": "",
        "core.hooksPath": os.devnull,
        "core.quotePath": "false",
        "diff.external": "",
        "diff.renames": "true",
        "diff.ignoreSubmodules": "all",
        "status.submoduleSummary": "false",
        "log.showSignature": "false",
        "log.mailmap": "false",
        "color.ui": "false",
        "protocol.allow": "never",
        "gc.auto": "0",
        "maintenance.auto": "false",
        **trusted,
    }
    args = []
    for key, value in flags.items():
        args += ["-c", f"{key}={value}"]
    return args


# ---------- execução limitada ----------

class _Output:
    def __init__(self, limit):
        self.limit, self.size, self.exceeded = limit, 0, False
        self.lock = threading.Lock()
        self.parts = {"stdout": [], "stderr": []}

    def reader(self, stream, name, process):
        try:
            while chunk := stream.read(_CHUNK):
                with self.lock:
                    room = self.limit - self.size
                    if len(chunk) > room:
                        self.parts[name].append(chunk[: max(room, 0)])
                        self.size = self.limit
                        self.exceeded = True
                    else:
                        self.parts[name].append(chunk)
                        self.size += len(chunk)
                if self.exceeded:
                    process.kill()  # para de produzir saída; o restante é descartado
                    break
        finally:
            stream.close()


def run_limited(argv, cwd, env, timeout=TIMEOUT_S, limit=MAX_OUTPUT_BYTES):
    """Roda `argv` (lista, sem shell) com timeout e teto de saída aplicados durante a execução.

    Devolve (código de saída, stdout, stderr, excedeu_saida, excedeu_tempo). O processo sempre é coletado.
    """
    kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    process = subprocess.Popen(
        argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        shell=False, close_fds=True, **kwargs,
    )
    output = _Output(limit)
    threads = [
        threading.Thread(target=output.reader, args=(process.stdout, "stdout", process), daemon=True),
        threading.Thread(target=output.reader, args=(process.stderr, "stderr", process), daemon=True),
    ]
    for thread in threads:
        thread.start()
    timed_out = False
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        process.wait()
    for thread in threads:
        thread.join(timeout=2)
    return (
        process.returncode, b"".join(output.parts["stdout"]), b"".join(output.parts["stderr"]),
        output.exceeded, timed_out,
    )


# ---------- pré-validação (sem rodar o Git) ----------

def _is_link(path):
    try:
        return path.is_symlink() or path.is_junction()
    except OSError:
        return True


def _find_root(folder):
    """Primeira pasta, de `folder` para cima, que contém `.git` (só verifica existência). None se não há."""
    for candidate in [folder, *folder.parents]:
        if os.path.lexists(candidate / ".git"):
            return candidate
    return None


def _parse_config(text):
    """Analisador estrito do formato do Git: [(seção, subseção, chave, valor)], ou `Refused` se algo não for
    reconhecido (linhas continuadas, seções antigas com ponto, valores com aspas não fechadas...)."""
    entries, section, subsection = [], None, None
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        if line.startswith("["):
            match = _SECTION.match(line)
            if not match:
                raise Refused(f"A configuração do repositório tem uma seção em formato que não reconheço (linha {number}); por segurança não consulto o Git.")
            section, subsection = match.group(1).lower(), match.group(2)
            continue
        match = _KEY.match(line)
        if section is None or not match or line.endswith("\\"):
            raise Refused(f"A configuração do repositório tem uma linha que não reconheço (linha {number}); por segurança não consulto o Git.")
        value = (match.group(2) or "").split(" #", 1)[0].split(" ;", 1)[0].strip()
        if value.count('"') % 2:
            raise Refused(f"A configuração do repositório tem um valor que não reconheço (linha {number}); por segurança não consulto o Git.")
        entries.append((section, subsection, match.group(1).lower(), value.strip('"')))
    return entries


def _check_config(entries):
    for section, subsection, key, value in entries:
        name = f"{section}.{subsection + '.' if subsection else ''}{key}"
        if section == "core" and subsection is None and key in _ALLOWED_CORE:
            if key == "bare" and value.lower() == "true":
                raise Refused("Repositório sem árvore de trabalho (bare) não é suportado.")
            if key == "repositoryformatversion" and value not in ("0", "1"):
                raise Refused("Formato de repositório Git não suportado.")
            continue
        if subsection is not None and key in _ALLOWED_SUBSECTION.get(section, ()):
            continue
        if subsection is None and key in _ALLOWED_PLAIN.get(section, ()):
            continue
        raise Refused(
            f"A configuração local do repositório tem a chave '{clean(name, 80)}', que não está na lista de "
            "configurações aceitas (pode executar programas, redirecionar dados ou mudar o formato do repositório). "
            "Por segurança, não consulto o Git neste repositório."
        )


def _config_digest(git_dir):
    config = git_dir / "config"
    if _is_link(config):
        raise Refused("A configuração do repositório é um link; por segurança não consulto o Git.")
    try:
        data = config.read_bytes() if config.exists() else b""
    except OSError:
        raise Refused("Não consegui ler a configuração do repositório.") from None
    if len(data) > MAX_CONFIG_BYTES:
        raise Refused("A configuração do repositório é grande demais para validar; por segurança não consulto o Git.")
    return data, hashlib.sha256(data).hexdigest()


def inspect(caminho=None):
    """Valida o repositório da pasta (autorizada) sem rodar o Git. Devolve raiz, pasta .git e digest da config."""
    folder = fs.resolve(caminho, "dir")  # política da D-013: pasta autorizada, nada protegido no caminho
    roots = fs.authorized_roots()
    root = _find_root(folder)
    if root is None:
        raise Refused(f"'{folder}' não está dentro de um repositório Git.")
    if not _inside(root, roots):
        raise Refused(
            "Esta pasta faz parte de um repositório Git cuja raiz está fora das pastas autorizadas; por segurança "
            "não consulto o Git (ele mostraria arquivos fora da área autorizada)."
        )
    git_dir = root / ".git"
    if _is_link(git_dir) or not git_dir.is_dir():
        raise Refused(
            "O '.git' desta pasta não é uma pasta comum (worktree, submódulo ou link apontando para outro lugar); "
            "esse formato não é suportado."
        )
    if not git_dir.resolve().is_relative_to(root):
        raise Refused("O '.git' deste repositório aponta para fora da pasta; esse formato não é suportado.")
    for relative, message in (
        ("commondir", "um diretório comum externo (commondir)"),
        ("objects/info/alternates", "objetos armazenados em outro lugar (alternates)"),
        ("objects/info/http-alternates", "objetos armazenados em outro lugar (alternates)"),
        ("modules", "submódulos"),
        ("config.worktree", "configuração por worktree"),
    ):
        if os.path.lexists(git_dir / relative):
            raise Refused(f"Este repositório usa {message}, formato não suportado nesta versão; por segurança não consulto o Git.")
    for relative in ("objects", "refs", "HEAD", "index"):
        if _is_link(git_dir / relative):
            raise Refused(f"'.git/{relative}' é um link; por segurança não consulto o Git.")
    if os.path.lexists(root / ".gitmodules"):
        raise Refused("Este repositório tem submódulos (.gitmodules), formato não suportado nesta versão.")
    data, digest = _config_digest(git_dir)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("A configuração do repositório não está em UTF-8; por segurança não consulto o Git.") from None
    entries = _parse_config(text)
    _check_config(entries)
    if any(s == "core" and k == "repositoryformatversion" and v == "1" for s, _, k, v in entries):
        raise Refused("Repositório com extensões do Git (formato versão 1) não é suportado nesta versão.")
    return {"folder": folder, "root": root, "git_dir": git_dir, "digest": digest}


def _trusted_settings(git, env):
    """core.autocrlf e core.eol da configuração do próprio usuário (não do repositório), só com valores conhecidos.

    Sem eles, no Windows, arquivos com CRLF podem aparecer como alterados. A consulta roda fora do repositório
    (na pasta do executável), com as configurações de sistema e global ativas só para esta leitura."""
    settings = {}
    trusted_env = {k: v for k, v in env.items() if k not in ("GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_GLOBAL")}
    for name in ("USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH", "XDG_CONFIG_HOME", "PROGRAMDATA"):
        if name in os.environ:
            trusted_env[name] = os.environ[name]
    for key, accepted in _TRUSTED_VALUES.items():
        try:
            code, out, _, exceeded, timed_out = run_limited(
                [str(git), "config", "--get", key], cwd=str(git.parent), env=trusted_env, limit=1000
            )
        except OSError:
            continue
        value = out.decode("utf-8", "replace").strip().lower()
        if code == 0 and not exceeded and not timed_out and value in accepted:
            settings[key] = value
    return settings


class Repository:
    """Um repositório validado. Cada consulta revalida antes de rodar e confere a configuração depois."""

    def __init__(self, caminho=None):
        self.caminho = caminho
        self.info = inspect(caminho)
        self.git = find_git()
        self.env = _environment(self.git)
        self.env["GIT_CEILING_DIRECTORIES"] = str(self.info["root"].parent)
        self.flags = _overrides(_trusted_settings(self.git, self.env))

    @property
    def root(self):
        return self.info["root"]

    def run(self, *args):
        """Roda uma operação da lista fechada. `args` são montados por este módulo, nunca pelo modelo."""
        current = inspect(self.caminho)
        if current["root"] != self.info["root"] or current["digest"] != self.info["digest"]:
            raise Refused("O repositório mudou durante a consulta; tente de novo.")
        argv = [str(self.git), "--no-pager", "--no-optional-locks", "--literal-pathspecs", *self.flags, *args]
        try:
            code, out, err, exceeded, timed_out = run_limited(argv, cwd=str(self.root), env=self.env)
        except OSError:
            raise Refused("Não consegui executar o Git.") from None
        if _config_digest(self.info["git_dir"])[1] != self.info["digest"]:
            raise Refused("A configuração do repositório mudou durante a consulta; descartei o resultado.")
        if timed_out:
            raise Refused(f"O Git não respondeu em {TIMEOUT_S} s; consulta interrompida.")
        message = err.decode("utf-8", "replace")
        if "dubious ownership" in message or "safe.directory" in message:
            raise Refused(
                "O Git recusou este repositório porque ele pertence a outro usuário (verificação de propriedade). "
                "O Ingenium não contorna essa verificação."
            )
        return code, out, message, exceeded


# ---------- operações ----------

def _decode(data):
    return data.decode("utf-8", "replace")


def _protected(path):
    return any(fs.is_sensitive(part) for part in path.replace("\\", "/").split("/"))


def _status(repo, untracked=True):
    code, out, err, exceeded = repo.run(
        "status", "--porcelain=v2", "--branch", "-z", "--ignore-submodules=all",
        "--untracked-files=all" if untracked else "--untracked-files=no",
    )
    if code != 0:
        raise Refused(f"O Git não conseguiu ler o estado do repositório: {clean(err.strip(), 200)}")
    fields = _decode(out).split("\0")
    if exceeded and fields:
        fields = fields[:-1]  # o último registro pode ter sido cortado
    branch = {"oid": None, "head": None, "upstream": None, "ahead": None, "behind": None}
    staged, unstaged, untracked_files, conflicts, hidden = [], [], [], [], 0
    index = 0
    while index < len(fields):
        record = fields[index]
        index += 1
        if not record:
            continue
        if record.startswith("# "):
            parts = record[2:].split(" ")
            if parts[0] == "branch.oid":
                branch["oid"] = None if parts[1] == "(initial)" else parts[1][:7]
            elif parts[0] == "branch.head":
                branch["head"] = None if parts[1] == "(detached)" else " ".join(parts[1:])
            elif parts[0] == "branch.upstream":
                branch["upstream"] = " ".join(parts[1:])
            elif parts[0] == "branch.ab" and len(parts) == 3:
                branch["ahead"], branch["behind"] = int(parts[1].lstrip("+")), int(parts[2].lstrip("-"))
            continue
        kind = record[0]
        if kind == "?":
            path = record[2:]
            if _protected(path):
                hidden += 1
            else:
                untracked_files.append(path)
            continue
        if kind not in "12u":
            continue
        parts = record.split(" ", 10 if kind == "u" else (9 if kind == "2" else 8))
        xy, path = parts[1], parts[-1]
        original = None
        if kind == "2":
            original = fields[index] if index < len(fields) else ""
            index += 1
        if _protected(path) or (original and _protected(original)):
            hidden += 1
            continue
        if kind == "u":
            conflicts.append(path)
            continue
        entry = {"caminho": path, **({"original": original} if original else {})}
        if xy[0] != ".":
            staged.append({**entry, "estado": _STATES.get(xy[0], xy[0])})
        if xy[1] != ".":  # na árvore de trabalho, o arquivo já tem o nome novo
            unstaged.append({"caminho": path, "estado": _STATES.get(xy[1], xy[1])})
    return {
        "branch": branch, "staged": staged, "unstaged": unstaged, "nao_rastreados": untracked_files,
        "conflitos": conflicts, "protegidos_omitidos": hidden, "saida_cortada": exceeded,
    }


_STATES = {"M": "modificado", "A": "adicionado", "D": "removido", "R": "renomeado", "C": "copiado", "T": "tipo alterado"}


def _numstat(repo, staged):
    """Estatística das alterações (staged: HEAD → índice; senão índice → árvore de trabalho), já filtrada."""
    args = ["diff", "--numstat", "-z", "--find-renames", "--no-ext-diff", "--no-textconv", "--ignore-submodules=all"]
    if staged:
        args.append("--cached")
    code, out, err, exceeded = repo.run(*args)
    if code != 0:
        raise Refused(f"O Git não conseguiu calcular as alterações: {clean(err.strip(), 200)}")
    fields = _decode(out).split("\0")
    if exceeded and fields:
        fields = fields[:-1]
    files, hidden, index = [], 0, 0
    while index < len(fields):
        record = fields[index]
        index += 1
        if not record:
            continue
        parts = record.split("\t")
        if len(parts) < 3:
            continue
        added, removed, path = parts[0], parts[1], parts[2]
        original = None
        if path == "":  # renomeação com -z: "a\tr\t\0antigo\0novo\0"
            original = fields[index] if index < len(fields) else ""
            path = fields[index + 1] if index + 1 < len(fields) else ""
            index += 2
        if _protected(path) or (original and _protected(original)):
            hidden += 1
            continue
        binary = added == "-"
        files.append(
            {
                "caminho": path, **({"original": original} if original else {}),
                "adicionadas": None if binary else int(added), "removidas": None if binary else int(removed),
                "binario": binary,
            }
        )
    return files, hidden, exceeded


def _head(repo):
    code, out, _, _ = repo.run("rev-parse", "--verify", "--quiet", "--short=12", "HEAD^{commit}")
    return (_decode(out).strip() or None) if code == 0 else None


def _relative_file(repo, arquivo):
    """Caminho de arquivo (autorizado, existente) relativo à raiz do repositório, para usar como pathspec."""
    path = fs.resolve(arquivo, "file")
    if not path.is_relative_to(repo.root):
        raise Refused(f"'{arquivo}' não pertence a este repositório.")
    return path.relative_to(repo.root).as_posix()


def query(consulta="estado", caminho=None, quantidade=None, arquivo=None):
    """Capacidade `consultar_git`. `consulta`: branch, estado, commits ou alteracoes."""
    repo = Repository(caminho)
    result = {"consulta": consulta, "raiz": str(repo.root), "observacoes": []}
    if consulta in ("branch", "estado"):
        status = _status(repo, untracked=consulta == "estado")
        result["branch"] = status["branch"]
        if consulta == "estado":
            for key in ("staged", "unstaged", "nao_rastreados", "conflitos"):
                items = status[key]
                result[f"{key}_total"] = len(items)
                result[key] = items[:MAX_LISTED]
            result["protegidos_omitidos"] = status["protegidos_omitidos"]
            result["saida_cortada"] = status["saida_cortada"]
    elif consulta == "commits":
        count = quantidade if quantidade is not None else DEFAULT_COMMITS
        status = _status(repo, untracked=False)
        result["branch"] = status["branch"]
        result["quantidade"] = count
        if status["branch"]["oid"] is None:
            result["commits"] = []
            result["sem_commits"] = True
            return result
        args = ["log", f"-n{count}", "--no-decorate", "--no-show-signature", "--no-color", "--date=format:%Y-%m-%d %H:%M",
                "--format=%h%x00%ad%x00%an%x00%s%x1e", "HEAD"]
        if arquivo:
            result["arquivo"] = _relative_file(repo, arquivo)
            args += ["--", result["arquivo"]]
        code, out, err, exceeded = repo.run(*args)
        if code != 0:
            raise Refused(f"O Git não conseguiu ler o histórico: {clean(err.strip(), 200)}")
        commits = []
        for record in _decode(out).split("\x1e"):
            parts = record.strip("\n").split("\0")
            if len(parts) == 4:
                commits.append({"hash": parts[0], "data": parts[1], "autor": parts[2], "assunto": parts[3]})
        result["commits"] = commits
        result["saida_cortada"] = exceeded
    elif consulta == "alteracoes":
        result["head"] = _head(repo)
        only = _relative_file(repo, arquivo) if arquivo else None
        for staged, key in ((True, "staged"), (False, "unstaged")):
            files, hidden, exceeded = _numstat(repo, staged)
            if only:
                files = [f for f in files if only in (f["caminho"], f.get("original"))]
            result[key] = files[:MAX_DIFF_FILES]
            result[f"{key}_total"] = len(files)
            result[f"{key}_protegidos_omitidos"] = hidden
            result["saida_cortada"] = result.get("saida_cortada", False) or exceeded
        if only:
            result["arquivo"] = only
    else:
        raise Refused(f"Consulta Git não suportada: {clean(consulta, 40)}.")
    return result


def check_query(arguments):
    """Validação do executor antes de rodar: pasta autorizada, quantidade e combinação de argumentos."""
    consulta = arguments.get("consulta", "estado")
    quantidade = arguments.get("quantidade")
    if quantidade is not None and not 1 <= quantidade <= MAX_COMMITS:
        raise Refused(f"A quantidade de commits deve ficar entre 1 e {MAX_COMMITS}.")
    if quantidade is not None and consulta != "commits":
        raise Refused("A quantidade só vale para a consulta de commits.")
    if arguments.get("arquivo") is not None and consulta not in ("commits", "alteracoes"):
        raise Refused("Um arquivo só pode ser indicado nas consultas de commits ou de alterações.")
    fs.resolve(arguments.get("caminho"), "dir")
    if arguments.get("arquivo") is not None:
        fs.resolve(arguments["arquivo"], "file")


# ---------- texto das alterações (para a Knowledge) ----------

def changed_files(caminho=None):
    """Alterações locais elegíveis (sem protegidos e sem binários), para a Knowledge escolher o que enviar."""
    repo = Repository(caminho)
    eligible, hidden, binary, truncated = [], 0, 0, False
    for staged in (True, False):
        files, omitted, exceeded = _numstat(repo, staged)
        hidden += omitted
        truncated = truncated or exceeded
        for item in files:
            if item["binario"]:
                binary += 1
                continue
            eligible.append({**item, "staged": staged})
    return repo, {"head": _head(repo), "arquivos": eligible, "protegidos_omitidos": hidden, "binarios_omitidos": binary, "saida_cortada": truncated}


def diff_text(repo, item):
    """Texto do diff de UM arquivo elegível (já filtrado), staged ou não. Pathspec literal depois de `--`."""
    if _protected(item["caminho"]) or (item.get("original") and _protected(item["original"])):
        raise Refused("Arquivo protegido: o diff não é consultado.")  # defesa em profundidade
    args = ["diff", "--no-color", "--no-ext-diff", "--no-textconv", "--find-renames", "--unified=3",
            "--ignore-submodules=all"]
    if item["staged"]:
        args.append("--cached")
    args.append("--")
    args += [item["original"], item["caminho"]] if item.get("original") else [item["caminho"]]
    code, out, err, exceeded = repo.run(*args)
    if code != 0:
        raise Refused(f"O Git não conseguiu mostrar a alteração: {clean(err.strip(), 200)}")
    text = _decode(out)
    if "\nGIT binary patch" in text or re.search(r"^Binary files .* differ$", text, re.M):
        return "", exceeded
    return text, exceeded


# ---------- apresentação ----------

def _branch_line(branch):
    if branch["oid"] is None:
        head = f"branch {clean(branch['head'])}" if branch["head"] else "sem branch"
        return f"Repositório sem commits ainda ({head})."
    if branch["head"] is None:
        return f"HEAD destacado (detached) no commit {branch['oid']}; não há branch atual."
    line = f"Branch atual: {clean(branch['head'])} (commit {branch['oid']})"
    if branch["upstream"]:
        line += f", acompanha {clean(branch['upstream'])}"
        if branch["ahead"] is not None:
            line += f" ({branch['ahead']} à frente, {branch['behind']} atrás, pelas referências locais; nada foi buscado no remoto)"
    return line + "."


def _file_line(item):
    name = clean(item["caminho"])
    if item.get("original"):
        name = f"{clean(item['original'])} → {name}"
    return f"  {item.get('estado', '')}: {name}".replace("  : ", "  ")


def render(result):
    if result.get("resumo"):  # versão do histórico: só referências
        parts = [f"Consultei o Git em {result['raiz']} ({result['consulta']})"]
        if result.get("branch") is not None or "commit" in result:
            parts.append(f"branch {result.get('branch') or '(nenhuma)'}, commit {result.get('commit') or '(nenhum)'}")
        if "arquivos_alterados" in result:
            parts.append("arquivos alterados, em ordem: " + (", ".join(result["arquivos_alterados"]) or "nenhum"))
        if "commits" in result:
            parts.append("commits: " + (", ".join(result["commits"]) or "nenhum"))
        return "; ".join(parts) + "."
    lines = [f"Repositório Git em {result['raiz']}:"]
    if "branch" in result:
        lines.append(_branch_line(result["branch"]))
    consulta = result["consulta"]
    if consulta == "estado":
        groups = (
            ("staged", "Preparadas para commit (staged, HEAD → índice)"),
            ("unstaged", "Não preparadas (unstaged, índice → árvore de trabalho)"),
            ("nao_rastreados", "Não rastreados"),
            ("conflitos", "Em conflito"),
        )
        empty = True
        for key, title in groups:
            items = result[key]
            if not items:
                continue
            empty = False
            lines.append(f"{title} ({result[key + '_total']}):")
            lines += [_file_line(item) if isinstance(item, dict) else f"  {clean(item)}" for item in items]
            if result[key + "_total"] > len(items):
                lines.append(f"  ... e mais {result[key + '_total'] - len(items)}.")
        if empty:
            lines.append("Árvore de trabalho limpa: nenhuma alteração local." if not result["protegidos_omitidos"] else "Nenhuma alteração local visível.")
        if result["protegidos_omitidos"]:
            lines.append(f"({result['protegidos_omitidos']} item protegido omitido.)")
    elif consulta == "commits":
        if result.get("sem_commits"):
            lines.append("Não há commits neste repositório.")
        else:
            scope = f" de {clean(result['arquivo'])}" if result.get("arquivo") else ""
            lines.append(f"Últimos {len(result['commits'])} commit(s){scope} (pedi até {result['quantidade']}):")
            lines += [
                f"  {c['hash']} {c['data']} {clean(c['autor'], 60)}: {clean(c['assunto'], 120)}" for c in result["commits"]
            ]
            lines.append("(Assuntos e autores vêm do repositório e são mostrados como dados.)")
    elif consulta == "alteracoes":
        if result.get("head"):
            lines.append(f"Estado consultado: HEAD {result['head']}.")
        for key, title in (("staged", "Preparadas para commit (staged, HEAD → índice)"), ("unstaged", "Não preparadas (unstaged, índice → árvore de trabalho)")):
            files = result[key]
            if not files and not result[key + "_protegidos_omitidos"]:
                lines.append(f"{title}: nenhuma.")
                continue
            lines.append(f"{title} ({result[key + '_total']} arquivo(s)):")
            for item in files:
                name = clean(item["caminho"]) if not item.get("original") else f"{clean(item['original'])} → {clean(item['caminho'])}"
                change = "binário" if item["binario"] else f"+{item['adicionadas']} −{item['removidas']} linhas"
                lines.append(f"  {name}: {change}")
            if result[key + "_total"] > len(files):
                lines.append(f"  ... e mais {result[key + '_total'] - len(files)} (mostro até {MAX_DIFF_FILES}).")
            if result[key + "_protegidos_omitidos"]:
                lines.append(f"  ({result[key + '_protegidos_omitidos']} arquivo protegido omitido.)")
    if result.get("saida_cortada"):
        lines.append(f"(A saída do Git passou do limite de {MAX_OUTPUT_BYTES} bytes e foi cortada; o resultado está incompleto.)")
    return "\n".join(lines)


def summarize(result):
    """Para o histórico do orquestrador: só referências (branch, caminhos, contagens). Sem assuntos, autores
    nem conteúdo. Os caminhos ficam na ordem mostrada, para "o primeiro arquivo" ser inequívoco."""
    summary = {"resumo": True, "consulta": result["consulta"], "raiz": result["raiz"]}
    branch = result.get("branch")
    if branch:
        summary["branch"] = clean(branch["head"], 100) if branch["head"] else None
        summary["commit"] = branch["oid"]
    if result["consulta"] == "estado":
        ordered = [i["caminho"] for key in ("staged", "unstaged") for i in result[key]] + list(result["nao_rastreados"])
        summary["arquivos_alterados"] = [clean(p, 200) for p in list(dict.fromkeys(ordered))[:20]]
    if result["consulta"] == "commits":
        summary["commits"] = [c["hash"] for c in result.get("commits", [])]
    if result["consulta"] == "alteracoes":
        ordered = [i["caminho"] for key in ("staged", "unstaged") for i in result[key]]
        summary["arquivos_alterados"] = [clean(p, 200) for p in list(dict.fromkeys(ordered))[:20]]
        summary["head"] = result.get("head")
    return summary
