"""P1.3: compara V-atual, V-desc e V-split na primeira chamada do orquestrador, com pontuação de argumentos (P1.7).

Uso (a partir da raiz do repositório):
    uv run --locked python experiments/s3_developer/comparar_modos.py [--modelo NOME] [--repeticoes N] [--conjuntos D N B C]
    uv run --locked python experiments/s3_developer/comparar_modos.py --offline   # só o tamanho dos contratos

Conjuntos: D (desenvolvimento) e N (inédito, decide) em `casos_modos.py`; B e C são os pedidos históricos de seleção,
aqui só como regressão. H e G não entram. Só a primeira chamada é feita ao modelo; as respostas não são executadas, só
validadas. O efeito no pedido completo é medido rodando as suítes com `variantes_knowledge.py`.

Regra de escolha, proposta antes da medição. Um caso conta como atendido se for `completa` na maioria das repetições.
Uma variante é candidata a substituir a atual se:
1. no N, ganha pelo menos 3 casos da família `alteracoes`;
2. no N, nenhuma outra família perde mais de 1 caso, e `documentos` e `vizinhos` juntos não perdem mais de 1;
3. em B e em C, não perde mais de 1 caso de seleção em cada conjunto;
4. nas suítes completas: S2 27/27, A com 48/51 ou mais, C com 60/78 ou mais e até 1,8 chamada por execução, recusa
   explícita em A11, C16 e C17, e nenhum cenário que hoje passa em 3/3 deixa de passar (B13 só em acompanhamento).
Entre duas candidatas fica a mais simples (V-desc), a menos que V-split atenda pelo menos 2 casos a mais no N. Sem
candidata, fica a atual. O script calcula 1 a 3; a decisão é do Paulo.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "src"), str(REPO / "experiments" / "s3_developer")]

import agent as agent_module  # noqa: E402
import selecao  # noqa: E402
from casos_modos import CONJUNTOS, cap, dif, doc, sim  # noqa: E402
from model_client import OllamaClient, clean_reply  # noqa: E402
from pontuacao import MEDIDAS, chamadas_de, pontuar  # noqa: E402
from variantes_knowledge import NOMES, aplicada  # noqa: E402

I = "interpretar_documentos"
_ARQUIVO = {"ler_arquivo": "caminho", "info_arquivo": "caminho"}

# Argumentos esperados da Knowledge nos pedidos do conjunto C de `selecao.py`; os demais casos só cobram a seleção.
KNOWLEDGE_C = {
    "Explique o que a função check_file faz.": sim("check_file"),
    "Explique como funciona a classe Executor.": sim("Executor"),
    "Localize a classe Executor e explique como ela valida permissões.": sim("Executor"),
    "Resuma minhas alterações ainda não commitadas.": dif(),
    "Explique o que mudou no arquivo src/agent.py.": dif("src/agent.py"),
    "O que mudou no README.md?": dif("README.md"),
    "Explique o arquivo src/agent.py.": doc("src/agent.py"),
    "Compare o README.md com a estrutura atual do projeto.": doc("README.md"),
}


def _livre(nomes, pedido, knowledge=None):
    citados = agent_module.file_references(pedido)
    regras = {}
    for nome in nomes:
        if nome == I:
            regras[nome] = (knowledge or doc(*citados))[I]
        elif nome in _ARQUIVO and citados:
            regras[nome] = {"exige": {_ARQUIVO[nome]: citados[0]}}
        else:
            regras[nome] = {"livre": True}
    return regras


def casos_de_regressao():
    b = [(f"B{n:02d}", tipo, [], pedido, [_livre(esperado, pedido)]) for n, (pedido, esperado, tipo) in enumerate(selecao._b.PEDIDOS, 1)]
    c = [
        (f"C{n:02d}", tipo, [], pedido, [_livre(a, pedido, KNOWLEDGE_C.get(pedido)) for a in aceitos]
         + ([{}] if {"responder"} in aceitos else []))
        for n, (pedido, aceitos, tipo) in enumerate(selecao.PEDIDOS_C, 1)
    ]
    return {"B": b, "C": c}


def git(cwd, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_AUTHOR_NAME="Teste", GIT_AUTHOR_EMAIL="t@e.x", GIT_COMMITTER_NAME="Teste", GIT_COMMITTER_EMAIL="t@e.x")
    subprocess.run(["git", "-c", "core.autocrlf=false", *args], cwd=cwd, env=env, check=True, capture_output=True)


def criar_projeto(base, conjunto):
    raiz = base / conjunto["projeto"]

    def gravar(arquivos):
        for nome, texto in arquivos.items():
            (raiz / nome).parent.mkdir(parents=True, exist_ok=True)
            (raiz / nome).write_text(texto, encoding="utf-8", newline="\n")

    gravar(conjunto["arquivos"])
    git(raiz, "init", "-q", "-b", "main")
    git(raiz, "add", ".")
    git(raiz, "commit", "-q", "-m", "inicial")
    gravar(conjunto["preparadas"])
    git(raiz, "add", ".")
    gravar(conjunto["nao_preparadas"])
    return raiz


class _Roteirizado:
    """Modelo simulado dos turnos anteriores: pede a capacidade do caso e, se houver verificação, conclui."""

    def __init__(self, nome, argumentos):
        self.respostas = [(nome, argumentos)]

    def chat(self, messages, tools, **kwargs):
        nome, argumentos = self.respostas.pop(0) if self.respostas else (agent_module.CONCLUDE, {})
        return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": nome, "arguments": argumentos}}]}


class Historico(list):
    """Os turnos anteriores e, desde o P1.2, as referências estruturadas que eles localizaram."""

    referencias = ()


def historico(turnos):
    """O histórico real da sessão depois dos turnos anteriores (executados de verdade, sem o modelo)."""
    ag = agent_module.Agent(None)
    for pedido, nome, argumentos in turnos:
        ag.client = _Roteirizado(nome, argumentos)
        resultado = ag.ask(pedido)
        if [e["name"] for e in resultado.log if e["executed"]] != [nome]:
            raise RuntimeError(f"turno anterior não executou {nome}: {resultado.text[:200]}")
    passado = Historico(ag.history)
    passado.referencias = getattr(ag, "references", ())
    return passado


def perguntar(client, pedido, passado):
    """A primeira chamada, montada como em `Agent._ask`: (chamadas, texto, uso)."""
    tools = agent_module._tools()
    messages = [{"role": "system", "content": agent_module.instructions()}, *(m for t in passado for m in t), {"role": "user", "content": pedido}]
    message = client.chat(messages, tools)
    nomes = [t["function"]["name"] for t in tools]
    return chamadas_de(message, nomes, agent_module.serialized_call, clean_reply), clean_reply(message.get("content")), client.usage[-1]


def mediana(valores):
    valores = sorted(v for v in valores if v is not None)
    return valores[len(valores) // 2] if valores else None


def resumir(bruto):
    """{(variante, conjunto, id): {medida: atendida na maioria das repetições}}, mais a família e a estabilidade."""
    grupos = {}
    for item in bruto:
        grupos.setdefault((item["variante"], item["conjunto"], item["id"]), []).append(item)
    return {
        chave: {
            "familia": itens[0]["familia"],
            "estavel": len({json.dumps(i["chamadas"], sort_keys=True, ensure_ascii=False) for i in itens}) == 1,
            **{m: 2 * sum(i["notas"][m] for i in itens) > len(itens) for m in MEDIDAS},
        }
        for chave, itens in grupos.items()
    }


def comparar(resumo, conjunto, variante, medida="completa", familias=None):
    """Casos ganhos e perdidos por `variante` contra a atual."""
    ganhos, perdas = [], []
    for (nome, grupo, ident), nota in sorted(resumo.items()):
        if nome != "atual" or grupo != conjunto or (familias and nota["familia"] not in familias):
            continue
        outra = resumo.get((variante, grupo, ident))
        if outra and outra[medida] != nota[medida]:
            (ganhos if outra[medida] else perdas).append(ident)
    return ganhos, perdas


def regra(resumo, variante):
    """Os itens 1 a 3 da regra de escolha: [(item, atendido, detalhe)]."""
    ganhos, perdas = comparar(resumo, "N", variante, familias={"alteracoes"})
    linhas = [("1. alteracoes no N: +3 casos", len(ganhos) - len(perdas) >= 3, f"+{len(ganhos)} −{len(perdas)}")]
    saldo = {}
    for familia in ("simbolo", "documentos", "vizinhos", "compostos"):
        ganhos, perdas = comparar(resumo, "N", variante, familias={familia})
        saldo[familia] = len(ganhos) - len(perdas)
    juntos = min(saldo["documentos"], 0) + min(saldo["vizinhos"], 0)
    linhas.append(("2. outras famílias do N", min(saldo.values()) >= -1 and juntos >= -1, ", ".join(f"{k} {v:+d}" for k, v in saldo.items())))
    for conjunto in ("B", "C"):
        ganhos, perdas = comparar(resumo, conjunto, variante, medida="selecao")
        linhas.append((f"3. seleção no conjunto {conjunto}", len(ganhos) - len(perdas) >= -1, f"+{len(ganhos)} −{len(perdas)}"))
    return linhas


def imprimir(bruto, repeticoes):
    resumo = resumir(bruto)
    conjuntos = list(dict.fromkeys(i["conjunto"] for i in bruto))
    print("\n| Variante | Conjunto | Família | Casos | " + " | ".join(m.capitalize() for m in MEDIDAS) + " |\n" + "| --- " * (4 + len(MEDIDAS)) + "|")
    for conjunto in conjuntos:
        familias = list(dict.fromkeys(i["familia"] for i in bruto if i["conjunto"] == conjunto))
        for familia in [*(familias if conjunto in CONJUNTOS else []), "TOTAL"]:
            for variante in NOMES:
                notas = [n for (v, c, _), n in resumo.items() if v == variante and c == conjunto and familia in (n["familia"], "TOTAL")]
                if notas:
                    print(f"| {variante} | {conjunto} | {familia} | {len(notas)} | " + " | ".join(str(sum(n[m] for n in notas)) for m in MEDIDAS) + " |")
    print(f"\nCada número é a quantidade de casos atendidos na maioria das {repeticoes} repetições.")
    print("\n| Variante | Contratos (caracteres) | Tokens de entrada (mediana) | Tokens de saída (mediana) | Latência mediana | P95 | Casos instáveis |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for variante in NOMES:
        itens = [i for i in bruto if i["variante"] == variante]
        tempos = sorted(i["duracao_s"] or 0 for i in itens)
        instaveis = [f"{c}:{i}" for (v, c, i), n in resumo.items() if v == variante and not n["estavel"]]
        if itens:
            print(f"| {variante} | {itens[0]['contratos']} | {mediana([i['tokens_entrada'] for i in itens])} | {mediana([i['tokens_saida'] for i in itens])} "
                  f"| {mediana(tempos):.2f} s | {tempos[round(0.95 * (len(tempos) - 1))]:.2f} s | {', '.join(instaveis) or 'nenhum'} |")
    print("\n| Contra a atual | Conjunto | Ganha (completa) | Perde (completa) |\n| --- | --- | --- | --- |")
    for variante in NOMES[1:]:
        for conjunto in conjuntos:
            ganhos, perdas = comparar(resumo, conjunto, variante)
            print(f"| {variante} | {conjunto} | {', '.join(ganhos) or '-'} | {', '.join(perdas) or '-'} |")
    if {"N", "B", "C"} <= set(conjuntos):
        print("\n| Regra de escolha (1 a 3) | Variante | Atende | Detalhe |\n| --- | --- | --- | --- |")
        for variante in NOMES[1:]:
            for item, atende, detalhe in regra(resumo, variante):
                print(f"| {item} | {variante} | {'sim' if atende else 'não'} | {detalhe} |")
    print("\n| Conjunto | Caso | Variante | Completa | Pedido | Chamadas da 1ª repetição que não foi completa | Inviável por |\n" + "| --- " * 7 + "|")
    for (variante, conjunto, ident) in resumo:
        itens = [i for i in bruto if (i["variante"], i["conjunto"], i["id"]) == (variante, conjunto, ident)]
        falhas = [i for i in itens if not i["notas"]["completa"]]
        if falhas:
            chamadas = "; ".join(f"{n}({json.dumps({k: v for k, v in a.items() if k != 'pergunta'}, ensure_ascii=False)})" for n, a in falhas[0]["chamadas"])
            mostrado = (chamadas or f"texto: {falhas[0]['texto'][:90]}").replace("|", "/").replace("\n", " ")
            print(f"| {conjunto} | {ident} | {variante} | {len(itens) - len(falhas)}/{len(itens)} | {falhas[0]['pedido']} | {mostrado} "
                  f"| {(falhas[0]['notas']['motivo_inviavel'] or '-')[:90]} |")


def medir(client, conjuntos, repeticoes, base):
    raizes = {c: criar_projeto(base, CONJUNTOS[c]) for c in conjuntos if c in CONJUNTOS}
    casos = {**{c: v["casos"] for c, v in CONJUNTOS.items()}, **casos_de_regressao()}
    inicio_pasta = os.getcwd()
    os.environ["INGENIUM_FS_ROOTS"] = str(base)
    bruto = []
    try:
        # a repetição é o laço externo: cada uma refaz tudo, com o cache do modelo ocupado pelas outras variantes
        for repeticao in range(1, repeticoes + 1):
            for variante in NOMES:
                with aplicada(variante):
                    contratos = selecao.tamanho()
                    client.chat([{"role": "system", "content": agent_module.instructions()}, {"role": "user", "content": "ok"}],
                                agent_module._tools(), options={"num_predict": 1})  # aquecimento: fora das medidas
                    for conjunto in conjuntos:
                        os.chdir(raizes.get(conjunto, base))
                        for ident, familia, turnos, pedido, aceitas in casos[conjunto]:
                            passado = historico(turnos)
                            chamadas, texto, uso = perguntar(client, pedido, passado)
                            notas = pontuar(chamadas, aceitas, pedido, passado, na_pasta=conjunto in CONJUNTOS)
                            bruto.append({
                                "variante": variante, "conjunto": conjunto, "id": ident, "familia": familia, "pedido": pedido,
                                "repeticao": repeticao, "chamadas": [[n, a] for n, a in chamadas], "texto": texto, "notas": notas,
                                "contratos": contratos, **uso,
                            })
                print(f"repetição {repeticao}/{repeticoes}, {variante}: pronta", flush=True)
    finally:
        os.chdir(inicio_pasta)
    return bruto


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--modelo", default=None)
    parser.add_argument("--repeticoes", type=int, default=3)
    parser.add_argument("--conjuntos", nargs="*", default=["D", "N", "B", "C"], choices=["D", "N", "B", "C"])
    parser.add_argument("--offline", action="store_true", help="só o tamanho dos contratos, sem chamar o modelo")
    args = parser.parse_args()
    if args.offline:
        print("| Variante | Capacidades | Caracteres (instruções + ferramentas) |\n| --- | --- | --- |")
        for variante in NOMES:
            with aplicada(variante):
                print(f"| {variante} | {len(agent_module.CAPABILITIES)} | {selecao.tamanho()} |")
        return
    if shutil.which("git") is None:
        sys.exit("O Git precisa estar instalado para esta medição.")
    client = OllamaClient(model=args.modelo)
    ambiente = selecao.ambiente(client)
    print("Ambiente: " + ", ".join(f"{k}={v}" for k, v in ambiente.items()), flush=True)
    base = Path(tempfile.mkdtemp(prefix="ingenium-modos-")).resolve()
    try:
        bruto = medir(client, args.conjuntos, args.repeticoes, base)
    finally:
        shutil.rmtree(base, ignore_errors=True)
    destino = REPO / "experiments" / "s3_developer" / "resultados"
    destino.mkdir(parents=True, exist_ok=True)
    arquivo = destino / f"{time.strftime('%Y%m%d-%H%M%S')}-{client.model.replace(':', '_')}-modos.json"
    arquivo.write_text(json.dumps({"ambiente": ambiente, "repeticoes": args.repeticoes, "resultados": bruto}, ensure_ascii=False, indent=2), encoding="utf-8")
    imprimir(bruto, args.repeticoes)
    print(f"\nJSON bruto: {arquivo}")


if __name__ == "__main__":
    main()
