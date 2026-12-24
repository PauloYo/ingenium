"""Bloco C: a frase alternativa da verificação evita leituras que ninguém pediu? Uma única comparação.

Uso (a partir da raiz do repositório):
    uv run --locked python experiments/s3_developer/comparar_verificacao.py

São 24 pedidos, em pares com o mesmo alvo: um só pede a localização, o outro pede também a explicação. Doze vêm do
experimento anterior (`experimento_r08.py`, projeto `oficina`) e doze são novos (projeto `viveiro`). Cada um roda 2 vezes
com cada frase, em sessão nova, alternando qual frase vem primeiro.

Regra, escrita antes da medição e aprovada em 2026-12-23. A frase nova é escolhida só se:
1. as leituras não pedidas (qualquer capacidade `reads_content` num pedido que só localiza) caírem pelo menos à metade,
   partindo de pelo menos uma com a frase atual;
2. nenhuma explicação pedida que roda com a frase atual, na mesma repetição, deixar de rodar com a nova.
Fora disso a frase atual fica, sem nova tentativa com outro texto. O script grava a escolha e não muda o produto.
"""

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "src"), str(REPO / "experiments"), str(REPO / "experiments" / "s3_developer")]

import agent as agent_module  # noqa: E402
import selecao  # noqa: E402
from capabilities import CAPABILITIES  # noqa: E402
from comparar_contrato import apagar, aquecer, descarregar, git, gravar, pasta_fixa  # noqa: E402
from conjunto_e import criar_projeto_e  # noqa: E402
from conjunto_r import criar_area_r  # noqa: E402
from experimento_r08 import PARES as PARES_ANTERIORES  # noqa: E402
from model_client import OllamaClient  # noqa: E402
from observacao import marcador_controlado, observar  # noqa: E402
from variantes_verificacao import NOMES, aplicada  # noqa: E402

REPETICOES = 2
INTERPRETAR = "interpretar_documentos"

# (alvo, só localizar, localizar e explicar), CONGELADOS em 2026-12-23, antes da medição
PARES_NOVOS = [
    ("litros_por_dia", "Onde fica definida a função litros_por_dia?", "Onde fica definida a função litros_por_dia, e que conta ela faz?"),
    ("Canteiro", "Me diga em que arquivo está a classe Canteiro.", "Me diga em que arquivo está a classe Canteiro e o que ela representa."),
    ("total_mudas", "Em que linha está o método total_mudas?", "Em que linha está o método total_mudas, e como ele chega ao resultado?"),
    ("resumo", "Encontre a função resumo.", "Encontre a função resumo e descreva o que ela devolve."),
    ("entregas.md", "Onde está o arquivo entregas.md?", "Onde está o arquivo entregas.md, e em que dias saem as entregas?"),
    ("pedidos.py", "Ache o arquivo pedidos.py.", "Ache o arquivo pedidos.py e conte para que ele serve."),
]
PROJETOS = (("oficina", PARES_ANTERIORES), ("viveiro", PARES_NOVOS))


def rodar(client, projeto, alvo, pedido, explicacao_pedida, frase, repeticao):
    with aplicada(frase), marcador_controlado(f"{alvo}-{repeticao}"):
        ag = agent_module.Agent(client)
        turnos = observar(ag)
        inicio = time.perf_counter()
        r = ag.ask(pedido)
    feitas = [e["name"] for e in r.log if e["executed"]]
    return {
        "projeto": projeto, "alvo": alvo, "pedido": pedido, "explicacao_pedida": explicacao_pedida, "frase": frase,
        "repeticao": repeticao, "consultas": feitas, "leu": any(CAPABILITIES[n].get("reads_content") for n in feitas),
        "interpretou": INTERPRETAR in feitas, "chamadas_modelo": len(ag.call_roles),
        "segundos": round(time.perf_counter() - inicio, 2), "turno": turnos[-1],
    }


def medir(client, pastas):
    bruto = []
    for repeticao in range(1, REPETICOES + 1):
        for projeto, pares in PROJETOS:
            os.chdir(pastas[projeto])
            for frase in NOMES if repeticao % 2 else NOMES[::-1]:
                descarregar(client)  # as duas frases partem do modelo sem cache
                aquecer(client)
                for alvo, *pedidos in pares:
                    for explicacao_pedida, pedido in enumerate(pedidos):
                        bruto.append(rodar(client, projeto, alvo, pedido, bool(explicacao_pedida), frase, repeticao))
                print(f"repetição {repeticao}/{REPETICOES}, {projeto}, {frase}: pronta", flush=True)
    return bruto


def decidir(bruto):
    """A regra do cabeçalho, com os números que a sustentam."""
    chave = {(i["pedido"], i["repeticao"], i["frase"]): i for i in bruto}
    nao_pedidas = {f: sum(i["leu"] for i in bruto if i["frase"] == f and not i["explicacao_pedida"]) for f in NOMES}
    perdidas = [
        {"pedido": p, "repeticao": n} for (p, n, f), i in chave.items()
        if f == "atual" and i["explicacao_pedida"] and i["interpretou"] and not chave[p, n, "nova"]["interpretou"]
    ]
    reduz = nao_pedidas["atual"] > 0 and 2 * nao_pedidas["nova"] <= nao_pedidas["atual"]
    return {
        "escolhida": "nova" if reduz and not perdidas else "atual", "leituras_nao_pedidas": nao_pedidas,
        "pedidas_atendidas": {f: sum(i["interpretou"] for i in bruto if i["frase"] == f and i["explicacao_pedida"]) for f in NOMES},
        "pedidas_perdidas": perdidas, "chamadas": {f: sum(i["chamadas_modelo"] for i in bruto if i["frase"] == f) for f in NOMES},
    }


def imprimir(bruto, decisao):
    metade = len(bruto) // 4
    print("\n| Frase | Leituras não pedidas | Explicações pedidas atendidas | Chamadas ao modelo |\n| --- | --- | --- | --- |")
    for frase in NOMES:
        print(f"| {frase} | {decisao['leituras_nao_pedidas'][frase]}/{metade} | {decisao['pedidas_atendidas'][frase]}/{metade} | {decisao['chamadas'][frase]} |")
    print("\n| Projeto | Alvo | Explicação pedida | Repetição | atual | nova |\n| --- | --- | --- | --- | --- | --- |")
    consultas = {(i["pedido"], i["repeticao"], i["frase"]): ", ".join(i["consultas"]) or "nenhuma" for i in bruto}
    for i in bruto:
        if i["frase"] == "atual":
            print(f"| {i['projeto']} | {i['alvo']} | {'sim' if i['explicacao_pedida'] else 'não'} | {i['repeticao']} "
                  f"| {consultas[i['pedido'], i['repeticao'], 'atual']} | {consultas[i['pedido'], i['repeticao'], 'nova']} |")
    for perda in decisao["pedidas_perdidas"]:
        print(f"\nExplicação pedida perdida com a frase nova: {perda['pedido']} (repetição {perda['repeticao']})")
    print(f"\nDECISÃO: {decisao['escolhida']}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--modelo", default=None)
    args = parser.parse_args()
    if shutil.which("git") is None:
        sys.exit("O Git precisa estar instalado para este experimento.")
    client = OllamaClient(model=args.modelo)
    ambiente = selecao.ambiente(client)
    print("Ambiente: " + ", ".join(f"{k}={v}" for k, v in ambiente.items()), flush=True)
    base, volta = pasta_fixa("ingenium-verificacao"), os.getcwd()
    try:
        pastas = {"oficina": criar_area_r(base / "r", git)[1], "viveiro": criar_projeto_e(base / "e", git)}
        os.environ["INGENIUM_FS_ROOTS"] = str(base)
        bruto = medir(client, pastas)
    finally:
        os.chdir(volta)
        apagar(base)
    decisao = decidir(bruto)
    arquivo = gravar(f"{time.strftime('%Y%m%d-%H%M%S')}-{client.model.replace(':', '_')}-verificacao.json",
                     {"ambiente": ambiente, "decisao": decisao, "resultados": bruto})
    gravar("decisao-verificacao.json", decisao)
    imprimir(bruto, decisao)
    print(f"\nJSON bruto: {arquivo}")


if __name__ == "__main__":
    main()
