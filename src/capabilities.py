"""Registro de capacidades do agente: a lista de permissões, com o contrato de cada capacidade.

O modelo só vê o que está aqui e o executor só roda o que está aqui. Cada entrada declara:

- `domain`: domínio de atuação (chave de `DOMAINS`).
- `description`: o que a capacidade faz (vai para o modelo).
- `parameters`: contrato de entrada (esquema JSON validado pelo executor).
- `returns`: contrato de saída (campos do dict devolvido pela função).
- `read_only`: restrição de execução; o executor só roda capacidades somente leitura.
- `validate` (opcional): regra de domínio verificada pelo executor antes de executar.
- `grounded` (opcional): argumentos cujo valor precisa ter procedência: a pessoa o escreveu na conversa ou uma
  capacidade o localizou (o agente pede esclarecimento em vez de aceitar um nome inventado pelo modelo). É um dict
  {argumento: tipo}, com os tipos de `references.py`; com o tipo None o valor é conferido, mas nunca completado.
- `references` (opcional): função que extrai do resultado as referências estruturadas (arquivos, pastas e símbolos
  localizados). Só para capacidades determinísticas e só de campos preenchidos pelo Filesystem ou pelo Git: nunca
  de conteúdo, de texto do modelo, de valores declarados em manifestos nem de mensagens de commit.
- `function`: a coleta, que devolve dados estruturados.
- `render`: o texto mostrado à pessoa, montado pelo código a partir do resultado.
- `summarize` (opcional): a versão compacta do resultado que fica no histórico da sessão.
- `checks_references` (opcional): a capacidade que o agente usa para conferir um arquivo citado no pedido
  quando o modelo quer responder sem consultá-lo (a existência nunca é inferida do nome).
- `services` (opcional): recursos que o agente fornece pelo executor (o cliente do modelo e a memória de
  acompanhamento da sessão); o modelo nunca os passa como argumento.
- `locates` (opcional): a capacidade localiza ou descreve arquivos, pastas ou código sem ler nem interpretar o
  conteúdo. Se um pedido cita um arquivo e só rodaram capacidades com essa marca, o agente faz a verificação de
  completude (o pedido pode ser "encontre X e explique").
- `describes` (opcional): a capacidade descreve um projeto ou um repositório pela estrutura, pelos manifestos ou
  pelos metadados do Git, sem ler nem interpretar o conteúdo dos documentos (analisar_projeto, consultar_git).
  Para a verificação de completude ela conta como `locates`; as duas marcas ficam separadas porque a finalidade
  é outra (descrever não é localizar), e nenhuma delas presume que o pedido também quer interpretação.
- `target` (opcional): o argumento que nomeia o recurso sobre o qual o pedido fala (o símbolo procurado, o arquivo
  consultado), e não o escopo da busca (a pasta). Se o valor desse argumento aparece no próprio pedido e só rodaram
  capacidades `locates`/`describes`, a verificação de completude confere se falta alguma parte (por exemplo,
  "localize a classe X e explique"), como já acontece quando o pedido cita um arquivo pelo nome.
- `reads_content` (opcional): a capacidade lê o conteúdo de arquivos; na verificação disparada porque nada leu o
  conteúdo, só essas capacidades (e `concluir`) são oferecidas.
- `max_per_request` e `limit_message` (opcionais): quantas vezes a capacidade roda por pedido.
- `followup` (opcional): versão compacta do resultado repassada só à próxima execução da mesma capacidade
  (nunca ao modelo orquestrador).

Adicionar uma capacidade é adicionar uma entrada aqui; o agente e o executor não mudam.
"""

import os

import filesystem as fs
import code_nav
import git_local
import knowledge
import project
from diagnostics import disk_info, memory_info
from execution import RejectedCall
from references import ANY, FILE, FOLDER, SYMBOL, Reference, under

DOMAINS = {
    "diagnostico": "diagnóstico do computador (memória RAM e espaço em disco)",
    "arquivos": "arquivos e pastas, somente leitura, dentro das pastas autorizadas",
    "conhecimento": "interpretação do conteúdo de documentos de texto e Markdown (resumir, explicar, comparar)",
    "desenvolvimento": "projetos de software locais, somente leitura (estrutura, manifestos, Git e código)",
}


def _number(value, decimals=2):
    return f"{value:.{decimals}f}".replace(".", ",")


def human_size(size):
    """Tamanho legível em unidades decimais (como o disco), com vírgula."""
    for unit, factor in (("GB", 1000**3), ("MB", 1000**2), ("KB", 1000)):
        if size >= factor:
            return f"{_number(size / factor, 1)} {unit}"
    return f"{size} bytes"


# ---------- diagnóstico ----------

def _check_disk_path(arguments):
    path = arguments.get("caminho")
    if path and not os.path.isdir(path):
        raise RejectedCall(f"consultar_disco: caminho inexistente ou não é pasta: {path!r}")


def _render_memory(result):
    return f"Memória usada: {_number(result['usada_gb'])} GB (de {_number(result['total_gb'])} GB no total)."


def _render_disk(result):
    return (
        f"Espaço livre em {result['caminho']}: {_number(result['livre_gb'])} GB "
        f"(de {_number(result['total_gb'])} GB no total)."
    )


# ---------- arquivos ----------

MAX_SHOWN = 50  # linhas mostradas por listagem
MAX_REMEMBERED = 30  # itens de uma listagem que ficam no histórico


def _render_list(result):
    items = result["itens"]
    lines = [f"Pasta {result['pasta']} ({result['total']} itens):"]
    for item in items[:MAX_SHOWN]:
        if item["tipo"] == "pasta":
            lines.append(f"  {item['nome']}/")
        elif "tamanho_bytes" in item:
            lines.append(f"  {item['nome']} ({human_size(item['tamanho_bytes'])})")
        else:
            lines.append(f"  {item['nome']} ({item['tipo']})")
    shown = min(len(items), MAX_SHOWN)
    if result["total"] > shown:
        lines.append(f"  ... e mais {result['total'] - shown} itens.")
    if result.get("ocultos"):
        hidden = result["ocultos"]
        lines.append(f"  ({hidden} item protegido não listado.)" if hidden == 1 else f"  ({hidden} itens protegidos não listados.)")
    return "\n".join(lines)


def _summarize_list(result):
    return {**result, "itens": result["itens"][:MAX_REMEMBERED], "truncado": result["total"] > MAX_REMEMBERED}


def _limit_note(result):
    if result.get("limite_atingido"):
        return "\n  (Varredura interrompida no limite de itens ou de profundidade; o resultado pode estar incompleto.)"
    return ""


def _render_search(result):
    if not result["total"]:
        return f"Nenhum arquivo com '{result['padrao']}' em {result['pasta']}." + _limit_note(result)
    lines = [f"Encontrei {result['total']} arquivo(s) com '{result['padrao']}' em {result['pasta']}:"]
    lines += [f"  {item['caminho']} ({human_size(item['tamanho_bytes'])})" for item in result["encontrados"]]
    if result["truncado"]:
        lines.append(f"  ... e mais {result['total'] - len(result['encontrados'])}.")
    return "\n".join(lines) + _limit_note(result)


def _render_largest(result):
    if not result["arquivos"]:
        return f"Não encontrei arquivos em {result['pasta']}." + _limit_note(result)
    lines = [f"Maiores arquivos em {result['pasta']}:"]
    lines += [
        f"  {position}. {item['caminho']} ({human_size(item['tamanho_bytes'])})"
        for position, item in enumerate(result["arquivos"], 1)
    ]
    return "\n".join(lines) + _limit_note(result)


def _render_info(result):
    if result["tipo"] == "pasta":
        return f"{result['nome']}: pasta com {result['itens']} itens, modificada em {result['modificado_em']}."
    kind = "arquivo de texto" if result["texto"] else "arquivo"
    return f"{result['nome']}: {kind}, {human_size(result['tamanho_bytes'])}, modificado em {result['modificado_em']}."


def _render_read(result):
    summary = f"{result['nome']} ({result['linhas']} linhas, {human_size(result['tamanho_bytes'])})"
    if "conteudo" not in result:  # versão do histórico, sem o conteúdo
        return f"Mostrei o conteúdo de {summary}."
    note = f"\n[Mostrando os primeiros {len(result['conteudo'])} caracteres.]" if result["truncado"] else ""
    return f"Conteúdo de {summary}:\n-----\n{result['conteudo']}\n-----{note}"


def _summarize_read(result):
    # o conteúdo não volta ao modelo: economiza contexto e impede que instruções do arquivo cheguem a ele
    return {key: value for key, value in result.items() if key != "conteudo"}


# ---------- referências estruturadas (só nomes vindos do Filesystem, do Git e da varredura do código) ----------

def _refer_listing(result):
    items = result["itens"]
    folders = [i["nome"] for i in items if i["tipo"] == "pasta"]
    return [
        Reference(FOLDER, result["pasta"]),
        *under(result["pasta"], folders, FOLDER),
        *under(result["pasta"], [i["nome"] for i in items if i["tipo"] == "arquivo"]),
    ]


def _refer_found(key):
    return lambda result: [Reference(FOLDER, result["pasta"]), *under(result["pasta"], [i["caminho"] for i in result[key]])]


def _refer_info(result):
    return [Reference(FOLDER if result["tipo"] == "pasta" else FILE, result["caminho"])]


def _refer_read(result):
    return [Reference(FILE, result["caminho"])]


def _refer_project(result):
    detected = [e["item"] for key in ("pontos_entrada_detectados", "pontos_entrada_provaveis") for e in result[key]]
    documents = [name for name in result["documentacao"]["arquivos"] if not name.endswith("/")]
    return [
        Reference(FOLDER, result["pasta"]),
        *under(result["pasta"], [m["arquivo"] for m in result["manifestos"]] + detected + documents),
    ]


def _refer_git(result):
    changed = [i["caminho"] for key in ("staged", "unstaged") for i in result.get(key) or []]
    asked = [result["arquivo"]] if result.get("arquivo") else []
    return [Reference(FOLDER, result["raiz"]), *under(result["raiz"], asked + changed + list(result.get("nao_rastreados") or []))]


def _refer_code(result):
    folder = result["pasta"]
    defined = [r.name for r in under(folder, dict.fromkeys(d["arquivo"] for d in result["definicoes"]))]
    others = [i["arquivo"] for key in ("importacoes", "usos", "ocorrencias_textuais") for i in result[key]]
    symbol = [Reference(SYMBOL, result["simbolo"], files=tuple(defined))] if result["total"] else []
    return [*symbol, *(Reference(FILE, path) for path in defined), *under(folder, others), Reference(FOLDER, folder)]


_FOLDER = {"type": "string", "description": "Pasta, como a pessoa disse ou como apareceu na conversa. Omita para a pasta atual."}
_FILE = {"type": "string", "description": "Nome ou caminho do arquivo, como a pessoa disse ou como apareceu na conversa."}

CAPABILITIES = {
    "consultar_memoria": {
        "domain": "diagnostico",
        "description": "Consulta o uso atual de memória RAM do computador (total, usada, disponível, percentual).",
        "parameters": {"type": "object", "properties": {}, "required": []},
        "returns": "total_gb, usada_gb, disponivel_gb, percentual_usado",
        "read_only": True,
        "function": memory_info,
        "render": _render_memory,
    },
    "consultar_disco": {
        "domain": "diagnostico",
        "description": (
            "Consulta o espaço em disco (total, usado, livre, percentual) de uma unidade ou pasta. "
            "Sem argumento, consulta o disco do sistema."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "caminho": {
                    "type": "string",
                    "description": "Unidade ou pasta existente, por exemplo C:\\ ou /. Opcional.",
                }
            },
            "required": [],
        },
        "returns": "caminho, total_gb, usado_gb, livre_gb, percentual_usado",
        "read_only": True,
        "validate": _check_disk_path,
        "function": disk_info,
        "render": _render_disk,
    },
    "listar_pasta": {
        "domain": "arquivos",
        "description": "Lista os arquivos e subpastas de uma pasta (sem caminho: a pasta atual).",
        "parameters": {"type": "object", "properties": {"caminho": _FOLDER}, "required": []},
        "returns": "pasta, itens[nome, tipo, tamanho_bytes], total, ocultos, truncado",
        "read_only": True,
        "locates": True,
        "validate": fs.check_folder,
        "grounded": {"caminho": FOLDER},
        "references": _refer_listing,
        "function": fs.list_folder,
        "render": _render_list,
        "summarize": _summarize_list,
    },
    "buscar_arquivos": {
        "domain": "arquivos",
        "description": (
            "Procura arquivos pelo nome na pasta atual (ou na pasta indicada) e nas subpastas. "
            "padrao é parte do nome ou um curinga, por exemplo *.py para arquivos Python."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "padrao": {"type": "string", "description": "Parte do nome ou curinga, por exemplo *.md."},
                "caminho": _FOLDER,
            },
            "required": ["padrao"],
        },
        "returns": "pasta, padrao, encontrados[caminho, tamanho_bytes], total, truncado, limite_atingido",
        "read_only": True,
        "locates": True,
        "validate": fs.check_search,
        "grounded": {"caminho": FOLDER},
        "references": _refer_found("encontrados"),
        "function": fs.search_files,
        "render": _render_search,
    },
    "maiores_arquivos": {
        "domain": "arquivos",
        "description": "Lista os maiores arquivos da pasta atual (ou da pasta indicada), incluindo subpastas.",
        "parameters": {
            "type": "object",
            "properties": {
                "caminho": _FOLDER,
                "quantidade": {
                    "type": "integer",
                    "description": f"Quantos arquivos (1 a {fs.MAX_TOP}). Padrão {fs.DEFAULT_TOP}.",
                },
            },
            "required": [],
        },
        "returns": "pasta, arquivos[caminho, tamanho_bytes], analisados, limite_atingido",
        "read_only": True,
        "locates": True,
        "validate": fs.check_top,
        "grounded": {"caminho": FOLDER},
        "references": _refer_found("arquivos"),
        "function": fs.largest_files,
        "render": _render_largest,
    },
    "info_arquivo": {
        "domain": "arquivos",
        "description": "Consulta tamanho, tipo e data de modificação de um arquivo ou pasta.",
        "parameters": {"type": "object", "properties": {"caminho": _FILE}, "required": ["caminho"]},
        "returns": "caminho, nome, tipo, modificado_em, tamanho_bytes, extensao, texto (ou itens, para pasta)",
        "read_only": True,
        "locates": True,
        "validate": fs.check_any,
        "grounded": {"caminho": ANY},
        "references": _refer_info,
        "target": "caminho",
        "checks_references": True,
        "function": fs.file_info,
        "render": _render_info,
    },
    "ler_arquivo": {
        "domain": "arquivos",
        "description": (
            "Mostra o texto de um arquivo (texto, Markdown ou código-fonte) exatamente como está, sem resumir nem "
            "explicar. Use quando a pessoa pede para ler, abrir ou mostrar o arquivo."
        ),
        "parameters": {"type": "object", "properties": {"caminho": _FILE}, "required": ["caminho"]},
        "returns": "caminho, nome, tamanho_bytes, linhas, conteudo, truncado",
        "read_only": True,
        "validate": fs.check_file,
        "grounded": {"caminho": FILE},
        "references": _refer_read,
        "reads_content": True,
        "function": fs.read_file,
        "render": _render_read,
        "summarize": _summarize_read,
    },
    "interpretar_documentos": {
        "domain": "conhecimento",
        "description": (
            f"Lê até {knowledge.MAX_DOCUMENTS} documentos de texto, Markdown ou código e responde sobre o conteúdo deles. "
            "Use quando a pessoa pede para resumir, explicar, interpretar, analisar ou comparar documentos, ou "
            "pergunta algo que está escrito neles (propósito, decisões, objetivos, pendências, motivos). Também "
            "explica uma função ou classe (simbolo) e as alterações locais ainda não commitadas (alteracoes)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "documentos": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": (
                        f"Nomes ou caminhos dos documentos (até {knowledge.MAX_DOCUMENTS}), como a pessoa disse "
                        "ou como apareceram na conversa."
                    ),
                },
                "pergunta": {"type": "string", "description": "O que a pessoa quer saber, nas palavras dela."},
                "simbolo": {
                    "type": "string",
                    "description": "Opcional: função ou classe a explicar; sem documentos, o Ingenium encontra o arquivo.",
                },
                "alteracoes": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Opcional: arquivos cujas alterações locais explicar; [\"*\"] para todas.",
                },
            },
            "required": ["pergunta"],
        },
        "returns": (
            "documentos[rotulo, tipo, linhas_total, enviadas, parcial], pergunta, situacao, "
            "fatos[texto, documento, linhas, trecho, alteracao], inferencias, descartadas, metricas"
        ),
        "read_only": True,
        "validate": knowledge.check_request,
        "grounded": {"documentos": FILE, "simbolo": SYMBOL, "alteracoes": None},
        "reads_content": True,
        "services": ("modelo", "memoria"),
        "max_per_request": 1,
        "limit_message": (
            f"Interpreto um conjunto de até {knowledge.MAX_DOCUMENTS} documentos por pedido; "
            "peça a outra análise em seguida."
        ),
        "function": knowledge.interpret,
        "render": knowledge.render,
        "summarize": knowledge.summarize,
        "followup": knowledge.followup,
    },
    "analisar_projeto": {
        "domain": "desenvolvimento",
        "description": (
            "Analisa o projeto de software da pasta atual (ou da pasta indicada) pelos manifestos e pela estrutura: "
            "tipo de projeto, dependências e versão declaradas, comandos e scripts declarados, linguagens, pontos de "
            "entrada, testes e documentação. Não executa nada."
        ),
        "parameters": {"type": "object", "properties": {"caminho": _FOLDER}, "required": []},
        "returns": (
            "pasta, reconhecido, manifestos[arquivo, ecossistema, producao, desenvolvimento, comandos, "
            "pontos_entrada, versao_linguagem], linguagens, pontos_entrada_detectados, testes, documentacao, estrutura"
        ),
        "read_only": True,
        "validate": fs.check_folder,
        "grounded": {"caminho": FOLDER},
        "references": _refer_project,
        "describes": True,
        "function": project.analyze,
        "render": project.render,
        "summarize": project.summarize,
    },
    "consultar_git": {
        "domain": "desenvolvimento",
        "description": (
            "Consulta o repositório Git local da pasta atual (ou indicada), somente leitura. consulta: 'branch' "
            "(branch e commit atuais), 'estado' (arquivos modificados, preparados para commit e não rastreados), "
            "'commits' (últimos commits) ou 'alteracoes' (linhas adicionadas e removidas por arquivo)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "consulta": {"type": "string", "enum": ["branch", "estado", "commits", "alteracoes"]},
                "quantidade": {
                    "type": "integer",
                    "description": f"Só para commits: quantos (1 a {git_local.MAX_COMMITS}). Padrão {git_local.DEFAULT_COMMITS}.",
                },
                "arquivo": {"type": "string", "description": "Opcional, para commits ou alteracoes de um arquivo citado."},
                "caminho": _FOLDER,
            },
            "required": ["consulta"],
        },
        "returns": "consulta, raiz, branch[head, oid, upstream], staged, unstaged, nao_rastreados, commits, protegidos_omitidos",
        "read_only": True,
        "validate": git_local.check_query,
        "grounded": {"caminho": FOLDER, "arquivo": FILE},
        "references": _refer_git,
        "describes": True,
        "target": "arquivo",
        "function": git_local.query,
        "render": git_local.render,
        "summarize": git_local.summarize,
    },
    "localizar_codigo": {
        "domain": "desenvolvimento",
        "description": (
            "Procura um nome no código-fonte da pasta atual (ou indicada): onde a função, classe, constante ou módulo "
            "é definido, quais arquivos o importam e onde ele é usado, com arquivo e linha. Não explica o código."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "simbolo": {"type": "string", "description": "Nome da função, classe, constante ou módulo, como a pessoa disse."},
                "caminho": _FOLDER,
            },
            "required": ["simbolo"],
        },
        "returns": "pasta, simbolo, definicoes, importacoes, usos, ocorrencias_textuais[arquivo, linha], totais, truncado",
        "read_only": True,
        "locates": True,
        "validate": code_nav.check_symbol,
        "grounded": {"simbolo": SYMBOL, "caminho": FOLDER},
        "references": _refer_code,
        "target": "simbolo",
        "function": code_nav.locate,
        "render": code_nav.render,
        "summarize": code_nav.summarize,
    },
}
