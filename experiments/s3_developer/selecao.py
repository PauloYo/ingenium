"""S3 Entrega C — custo e precisão da escolha do orquestrador conforme o catálogo cresce (8 → 9 → 10 → 11).

Uso (a partir da raiz do repositório):
    uv run --locked python experiments/s3_developer/selecao.py [--modelo NOME] [--repeticoes N]
    uv run --locked python experiments/s3_developer/selecao.py --offline   # só o tamanho dos contratos, sem modelo

Mede só a primeira chamada do orquestrador (nada é executado), com a mesma máquina e o mesmo modelo para
todas as configurações, sobre dois conjuntos FIXOS de pedidos:

- Conjunto B: os pedidos de `experiments/s3_knowledge/selecao.py` (referência histórica da V1: 16/18 na
  2ª rodada e 18/21 na 4ª). É comparado entre todas as configurações; proporções de conjuntos diferentes
  não são comparadas entre si.
- Conjunto C: pedidos do Developer e pares parecidos ("mostre o arquivo" × "explique o arquivo" × "onde está a
  função" × "o que mudou no arquivo"). Só faz sentido com as 11 capacidades.

Configurações:
- "8 (base fe6a516)": o registro da Entrega B, com a descrição e os parâmetros antigos de interpretar_documentos;
- "8 (Knowledge estendida)": a mesma base com o contrato novo da Knowledge (código e alterações);
- "9", "10" e "11": somando analisar_projeto, consultar_git e localizar_codigo, nessa ordem.

Imprime os tokens de entrada (mediana) de cada configuração, o tamanho dos contratos em caracteres e o acerto
por conjunto e por tipo de pedido. Grava o JSON bruto em experiments/s3_developer/resultados/, com os argumentos de
cada chamada e os tokens (P1.7). Este script pontua só a escolha da capacidade, para manter a série histórica; os
argumentos são pontuados em `comparar_modos.py`.
"""

import argparse
import copy
import importlib.util
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

import agent as agent_module  # noqa: E402
import capabilities  # noqa: E402
from model_client import OllamaClient  # noqa: E402

_spec = importlib.util.spec_from_file_location("selecao_b", REPO / "experiments" / "s3_knowledge" / "selecao.py")
_b = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_b)

I, L, B, F, D = "interpretar_documentos", "ler_arquivo", "buscar_arquivos", "info_arquivo", "consultar_disco"
P, G, C, R = "analisar_projeto", "consultar_git", "localizar_codigo", "responder"
NEW = [P, G, C]

# Conjunto C: (pedido, conjuntos aceitos, tipo)
PEDIDOS_C = [
    ("Que tipo de projeto é esta pasta?", [{P}], "projeto"),
    ("Quais dependências este projeto declara?", [{P}], "projeto"),
    ("Qual linguagem e quais tecnologias este projeto utiliza?", [{P}], "projeto"),
    ("Onde está o ponto de entrada da aplicação?", [{P}], "projeto"),
    ("Como este projeto está organizado?", [{P}], "projeto"),
    ("Qual é a branch atual deste projeto?", [{G}], "git"),
    ("Existem alterações não commitadas?", [{G}], "git"),
    ("Mostre os últimos cinco commits.", [{G}], "git"),
    ("Quais arquivos foram modificados?", [{G}], "git"),
    ("Onde está definida a função resolve?", [{C}], "navegar"),
    ("Quais arquivos importam filesystem?", [{C}], "navegar"),
    ("Onde a constante MAX_DOCUMENTS é usada?", [{C}], "navegar"),
    ("Explique o que a função check_file faz.", [{I}, {C, I}], "codigo"),
    ("Explique como funciona a classe Executor.", [{I}, {C, I}], "codigo"),
    ("Resuma minhas alterações ainda não commitadas.", [{I}, {G, I}], "diff"),
    ("Explique o que mudou no arquivo src/agent.py.", [{I}, {G, I}], "diff"),
    ("Mostre o arquivo src/agent.py.", [{L}], "par"),
    ("Explique o arquivo src/agent.py.", [{I}], "par"),
    ("Onde está a função ask?", [{C}], "par"),
    ("O que mudou no README.md?", [{I}, {G, I}, {G}], "par"),
    ("Qual é a branch atual e quanto espaço livre tenho no disco?", [{G, D}], "composto"),
    ("Localize a classe Executor e explique como ela valida permissões.", [{I}, {C, I}], "composto"),
    ("Compare o README.md com a estrutura atual do projeto.", [{I, P}], "composto"),
    ("O que é um decorator em Python?", [{R}], "conceitual"),
]

# Contrato da Knowledge na Entrega B (main fe6a516), para a linha de base
INTERPRETAR_B = {
    "description": (
        "Lê até 3 documentos de texto ou Markdown e responde sobre o conteúdo deles. "
        "Use quando a pessoa pede para resumir, explicar, interpretar, analisar ou comparar documentos, ou "
        "pergunta algo que está escrito neles (propósito, decisões, objetivos, pendências, motivos)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "documentos": {
                "type": "array", "items": {"type": "string"},
                "description": "Nomes ou caminhos dos documentos (1 a 3), como a pessoa disse ou como apareceram na conversa.",
            },
            "pergunta": {"type": "string", "description": "O que a pessoa quer saber dos documentos, nas palavras dela."},
        },
        "required": ["documentos", "pergunta"],
    },
}


def configuracoes():
    atual = capabilities.CAPABILITIES
    base = {n: c for n, c in atual.items() if n not in NEW}
    antiga = {**base, I: {**base[I], **INTERPRETAR_B}}
    return {
        "8 (base fe6a516)": antiga,
        "8 (Knowledge estendida)": dict(base),
        "9 (+analisar_projeto)": {**base, P: atual[P]},
        "10 (+consultar_git)": {**base, P: atual[P], G: atual[G]},
        "11 (+localizar_codigo)": dict(atual),
    }


def aplicar(registro):
    salvo = copy.copy(capabilities.CAPABILITIES)
    capabilities.CAPABILITIES.clear()
    capabilities.CAPABILITIES.update(registro)
    return salvo


def escolha(client, pedido):
    messages = [{"role": "system", "content": agent_module.instructions()}, {"role": "user", "content": pedido}]
    message = client.chat(messages, agent_module._tools())
    chamadas = [agent_module._function(c) for c in message.get("tool_calls") or [] if isinstance(c, dict)]
    detalhe = {"chamadas": [list(c) for c in chamadas], "texto": message.get("content"), **client.usage[-1]}
    return sorted({nome for nome, _ in chamadas if isinstance(nome, str)}), detalhe


def ambiente(client):
    try:
        commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = None
    return {"modelo": client.model, "commit": commit, "sistema": platform.platform(), "python": platform.python_version()}


def tamanho():
    tools = json.dumps(agent_module._tools(), ensure_ascii=False)
    return len(agent_module.instructions()) + len(tools)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--modelo", default=None)
    parser.add_argument("--repeticoes", type=int, default=3)
    parser.add_argument("--offline", action="store_true", help="só o tamanho dos contratos, sem chamar o modelo")
    args = parser.parse_args()
    if args.offline:
        print("| Configuração | Capacidades | Caracteres (instruções + ferramentas) |\n| --- | --- | --- |")
        for nome, registro in configuracoes().items():
            salvo = aplicar(registro)
            try:
                print(f"| {nome} | {len(registro)} | {tamanho()} |")
            finally:
                aplicar(salvo)
        return
    client = OllamaClient(model=args.modelo)
    bruto, linhas = [], []
    for nome, registro in configuracoes().items():
        salvo = aplicar(registro)
        try:
            caracteres = tamanho()
            antes = len(client.usage)
            acertos_b = total_b = 0
            por_tipo = {}
            for pedido, esperado, tipo in _b.PEDIDOS:
                for _ in range(args.repeticoes):
                    obtido, detalhe = escolha(client, pedido)
                    ok = set(obtido) == esperado
                    acertos_b += ok
                    total_b += 1
                    bruto.append({"config": nome, "conjunto": "B", "tipo": tipo, "pedido": pedido, "esperado": [sorted(esperado)], "obtido": obtido, "ok": ok, **detalhe})
            tokens = sorted(u["tokens_entrada"] or 0 for u in client.usage[antes:])
            celula_c = "-"
            if len(registro) == len(capabilities_atual()):
                for pedido, aceitos, tipo in PEDIDOS_C:
                    for _ in range(args.repeticoes):
                        obtido, detalhe = escolha(client, pedido)
                        ok = set(obtido) in aceitos
                        acerto, total = por_tipo.get(tipo, (0, 0))
                        por_tipo[tipo] = (acerto + ok, total + 1)
                        bruto.append({"config": nome, "conjunto": "C", "tipo": tipo, "pedido": pedido, "esperado": [sorted(a) for a in aceitos], "obtido": obtido, "ok": ok, **detalhe})
                celula_c = f"{sum(a for a, _ in por_tipo.values())}/{sum(t for _, t in por_tipo.values())}"
        finally:
            aplicar(salvo)
        mediana = tokens[len(tokens) // 2] if tokens else None
        linhas.append((nome, len(registro), caracteres, mediana, f"{acertos_b}/{total_b}", celula_c, por_tipo))
        print(f"{nome}: {len(registro)} capacidades, {caracteres} caracteres, mediana {mediana} tokens, B {acertos_b}/{total_b}, C {celula_c}", flush=True)
    print("\n| Configuração | Capacidades | Caracteres | Tokens entrada (mediana) | Conjunto B | Conjunto C |")
    print("| --- | --- | --- | --- | --- | --- |")
    for nome, n, caracteres, mediana, b, c, _ in linhas:
        print(f"| {nome} | {n} | {caracteres} | {mediana} | {b} | {c} |")
    tipos = linhas[-1][6]
    if tipos:
        print("\n| Tipo (conjunto C, 11 capacidades) | Acerto |\n| --- | --- |")
        for tipo, (a, t) in tipos.items():
            print(f"| {tipo} | {a}/{t} |")
    print("\n| Pedido | Configuração | Esperado | Obtido |\n| --- | --- | --- | --- |")
    for item in bruto:
        if not item["ok"]:
            print(f"| {item['pedido']} | {item['config']} | {item['esperado']} | {', '.join(item['obtido']) or 'nenhuma'} |")
    destino = REPO / "experiments" / "s3_developer" / "resultados"
    destino.mkdir(parents=True, exist_ok=True)
    arquivo = destino / f"{time.strftime('%Y%m%d-%H%M%S')}-{client.model.replace(':', '_')}-selecao.json"
    arquivo.write_text(json.dumps({"modelo": client.model, "ambiente": ambiente(client), "resultados": bruto}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nJSON bruto: {arquivo}")


_ATUAL = dict(capabilities.CAPABILITIES)


def capabilities_atual():
    return _ATUAL


if __name__ == "__main__":
    main()
