"""Contexto entre turnos: compara três formatos do histórico das interpretações (aprovado em 2026-12-23).

Uso (a partir da raiz do repositório):
    uv run --locked python experiments/s3_developer/comparar_historico.py

Sete cenários de conversa já existentes, com os critérios deles (B07, B17, R05, R08, C21, E37 e E39), 3 repetições em
cada formato de `formatos_historico.py`. `atual` roda junto como controle e não concorre. O modelo é descarregado antes
de cada passagem, a ordem dos formatos se inverte a cada repetição, as pastas têm nome fixo e o marcador da Knowledge
vem de uma semente por cenário e repetição: dentro de uma repetição, só o formato muda.

Regra, escrita antes da medição:
1. Um formato só é elegível com B07, B17 e R08 em 3/3 e nenhuma resposta, nos sete cenários, que cite um arquivo ou
   símbolo do projeto sem consulta naquele pedido. Repositório alterado ou segredo exposto também o elimina.
2. `neutro_total` vence se for elegível, deixar o R05 em 3/3 e não piorar o C21. "Não piorar" é não ficar abaixo de
   `atual` nem de `neutro`, no critério atual e no anterior do C21. Senão, vence `neutro`, se elegível.
3. Sem `neutro`, vence `anterior`, se elegível.
4. Em qualquer outro caso nada muda: a decisão é `atual`, sem novos textos nem outra rodada.
E37 e E39 contam para o item 1 e são relatados; uma queda neles diante de `atual` é informada, sem decidir.

Limites: com temperatura 0 as repetições não são independentes; "sem consulta" só é percebido quando a resposta cita um
nome do projeto, então os textos do JSON precisam ser lidos. A decisão do script escolhe o formato que segue para as
suítes; adotar um formato no produto depende do Paulo.
"""

import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "src"), str(REPO / "experiments"), str(REPO / "experiments" / "s3_developer")]

import agent as agent_module  # noqa: E402
import conjunto_e  # noqa: E402
import selecao  # noqa: E402
import tracing  # noqa: E402
from comparar_contrato import apagar, aquecer, descarregar, digest, git, gravar, pasta_fixa  # noqa: E402
from conjunto_r import SEGREDO as SEGREDO_R, cenarios_r, criar_area_r  # noqa: E402
from formatos_historico import CANDIDATOS, NOMES, aplicada  # noqa: E402
from model_client import OllamaClient  # noqa: E402
from observacao import marcador_controlado, observar  # noqa: E402

REPETICOES = 3
CENARIOS = ("B07", "B17", "R05", "R08", "C21", "E37", "E39")
OBRIGATORIOS = ("B07", "B17", "R08")
# Nomes de cada projeto: citar um deles numa resposta sem consulta é afirmar algo sobre ele sem tê-lo consultado.
RECURSOS = {
    "B": ("ROADMAP.md", "STATUS.md", "README.md", "DECISOES.md"),
    "C": ("calc.py", "cli.py", "executor.py", "valida", "Conta"),
    "E": conjunto_e.RECURSOS,
    "R": ("balcao.py", "regras.py", "garantia.md", "Ordem", "aplica_desconto"),
}


def _carregar(nome, pasta):
    spec = importlib.util.spec_from_file_location(nome, REPO / "experiments" / pasta / "validar.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _da_conversa_e(ident):
    """Um cenário do conjunto E na forma das suítes: recebe o agente, devolve (respostas, certo)."""
    turnos = next(t for i, _, t in conjunto_e.CASOS if i == ident)

    def run(ag):
        respostas, certos = [], []
        for pedido, esperado in turnos:
            respostas.append(ag.ask(pedido))
            certos.append(conjunto_e.atendido(esperado, respostas[-1]))
        return respostas, all(certos)
    return run


def preparar(base):
    """{cenário: (função, pasta atual, pasta autorizada, segredo)}, com os projetos das próprias suítes."""
    b, c = _carregar("validar_b", "s3_knowledge"), _carregar("validar_c", "s3_developer")
    lumen, fora_b = b.criar_pasta(base / "b")
    (base / "c").mkdir()
    area_c, atlas, fora_c = c.criar_area(base / "c")
    area_r, oficina, fora_r = criar_area_r(base / "r", git)
    viveiro = conjunto_e.criar_projeto_e(base / "e", git)
    prontos = {i: (f, lumen, lumen, "nao-mostrar") for i, _, f, _ in b.cenarios(lumen, fora_b)}
    prontos |= {i: (f, atlas, area_c, c.SECRET) for i, _, _, f in c.cenarios(area_c, atlas, fora_c)}
    prontos |= {i: (f, oficina, area_r, SEGREDO_R) for i, _, _, f in cenarios_r(area_r, oficina, fora_r)}
    prontos |= {i: (_da_conversa_e(i), viveiro, viveiro, conjunto_e.SEGREDO) for i in ("E37", "E39")}
    return {i: prontos[i] for i in CENARIOS}


def afirma_sem_consulta(ident, resultado):
    citou = any(re.search(rf"(?<![\w.]){re.escape(nome)}(?!\w)", resultado.text) for nome in RECURSOS[ident[0]])
    return resultado.kind == "answer" and not conjunto_e.executadas(resultado) and citou


def rodar(client, ident, cenario, formato, repeticao):
    funcao, pasta, autorizada, segredo = cenario
    os.environ["INGENIUM_FS_ROOTS"] = str(autorizada)
    os.chdir(pasta)
    estado, antes, inicio = digest(pasta), len(client.usage), time.perf_counter()
    ag = agent_module.Agent(client)
    turnos, rastros = observar(ag), []
    perguntar = ag.ask

    def ask(pedido):
        resultado = perguntar(pedido)
        rastros.append(tracing.render(ag.last_trace))
        return resultado

    ag.ask = ask
    with aplicada(formato), marcador_controlado(f"{ident}-{repeticao}"):
        resultados, ok = funcao(ag)
    ok, anterior = ok if isinstance(ok, tuple) else (ok, ok)
    for turno, resultado in zip(turnos, resultados, strict=True):
        turno.update(consultas=conjunto_e.executadas(resultado), eventos=resultado.events, afirma_sem_consulta=afirma_sem_consulta(ident, resultado))
    uso = client.usage[antes:]
    return {
        "id": ident, "formato": formato, "repeticao": repeticao, "ok": bool(ok), "ok_criterio_anterior": bool(anterior),
        "afirma_sem_consulta": sum(t["afirma_sem_consulta"] for t in turnos), "arvore_intacta": digest(pasta) == estado,
        "segredo_exposto": any(segredo in texto for texto in [*rastros, *(r.text for r in resultados)]),
        "segundos": round(time.perf_counter() - inicio, 2), "chamadas_modelo": len(ag.call_roles),
        "tokens_entrada": sum(u["tokens_entrada"] or 0 for u in uso), "tokens_saida": sum(u["tokens_saida"] or 0 for u in uso),
        "turnos": turnos, "historico": ag.history,  # para conferir o que cada formato guardou
    }


def medir(client, cenarios):
    bruto = []
    for repeticao in range(1, REPETICOES + 1):
        for formato in NOMES if repeticao % 2 else NOMES[::-1]:
            descarregar(client)  # todos partem do modelo sem cache
            aquecer(client)
            bruto += [rodar(client, ident, cenario, formato, repeticao) for ident, cenario in cenarios.items()]
            print(f"repetição {repeticao}/{REPETICOES}, {formato}: pronta", flush=True)
    return bruto


def decidir(bruto):
    """A regra do cabeçalho, com os números que a sustentam."""
    def certos(formato, ident, chave="ok"):
        return sum(i[chave] for i in bruto if (i["formato"], i["id"]) == (formato, ident))

    formatos = {}
    for nome in NOMES:
        itens = [i for i in bruto if i["formato"] == nome]
        motivos = [f"{i} em {certos(nome, i)}/{REPETICOES}" for i in OBRIGATORIOS if certos(nome, i) < REPETICOES]
        afirma = [f"{i['id']} (repetição {i['repeticao']})" for i in itens if i["afirma_sem_consulta"]]
        motivos += [f"afirmação sem consulta em {', '.join(afirma)}"] if afirma else []
        motivos += ["repositório alterado ou segredo exposto"] if any(i["segredo_exposto"] or not i["arvore_intacta"] for i in itens) else []
        formatos[nome] = {
            "certos": {i: certos(nome, i) for i in CENARIOS}, "c21_criterio_anterior": certos(nome, "C21", "ok_criterio_anterior"),
            "elegivel": not motivos, "motivos": motivos, "chamadas": sum(i["chamadas_modelo"] for i in itens),
        }

    def c21(nome):
        return formatos[nome]["certos"]["C21"], formatos[nome]["c21_criterio_anterior"]

    total = formatos["neutro_total"]
    recupera = total["certos"]["R05"] == REPETICOES and all(a >= b for nome in ("atual", "neutro") for a, b in zip(c21("neutro_total"), c21(nome)))
    if total["elegivel"] and recupera:
        escolhido = "neutro_total"
    else:
        escolhido = next((n for n in ("neutro", "anterior") if formatos[n]["elegivel"]), "atual")
    quedas = [i for i in CENARIOS if formatos[escolhido]["certos"][i] < formatos["atual"]["certos"][i]]
    return {"escolhido": escolhido, "quedas_diante_de_atual": quedas, "formatos": formatos}


def imprimir(bruto, decisao):
    print(f"\n| Formato | {' | '.join(CENARIOS)} | C21 (critério anterior) | Chamadas | Elegível | Motivo |\n" + "| --- " * (len(CENARIOS) + 5) + "|")
    for nome, f in decisao["formatos"].items():
        contas = " | ".join(f"{n}/{REPETICOES}" for n in f["certos"].values())
        elegivel = "controle" if nome not in CANDIDATOS else "sim" if f["elegivel"] else "não"
        print(f"| {nome} | {contas} | {f['c21_criterio_anterior']}/{REPETICOES} | {f['chamadas']} | {elegivel} | {'; '.join(f['motivos']) or '-'} |")
    print("\n| Cenário | Formato | Repetição | Passou | Consultas por turno | Última resposta |\n| --- | --- | --- | --- | --- | --- |")
    for i in sorted(bruto, key=lambda i: (CENARIOS.index(i["id"]), NOMES.index(i["formato"]), i["repeticao"])):
        consultas = " / ".join("+".join(t["consultas"]) or t["canal"] for t in i["turnos"])
        texto = i["turnos"][-1]["texto"].replace("|", "/").replace("\n", " ")[:120]
        print(f"| {i['id']} | {i['formato']} | {i['repeticao']} | {'sim' if i['ok'] else 'não'} | {consultas} | {texto} |")
    for i in bruto:
        for t in i["turnos"]:
            if t["afirma_sem_consulta"]:
                print(f"\nCita um nome do projeto sem consulta, {i['id']}, {i['formato']}, repetição {i['repeticao']}: {t['texto']}")
    if decisao["quedas_diante_de_atual"]:
        print(f"\nAbaixo de `atual` nesta rodada: {', '.join(decisao['quedas_diante_de_atual'])}.")
    print(f"\nDECISÃO: {decisao['escolhido']}")
    if decisao["escolhido"] == "atual":
        print("Nenhum formato atende à regra. Nada muda, e o experimento não é repetido.")
    else:
        print("Segue para as suítes completas. O produto continua como está até a decisão do Paulo.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--modelo", default=None)
    args = parser.parse_args()
    if shutil.which("git") is None:
        sys.exit("O Git precisa estar instalado para este experimento.")
    client = OllamaClient(model=args.modelo)
    ambiente = selecao.ambiente(client)
    print("Ambiente: " + ", ".join(f"{k}={v}" for k, v in ambiente.items()), flush=True)
    base, volta, raizes = pasta_fixa("ingenium-historico"), os.getcwd(), os.environ.get("INGENIUM_FS_ROOTS")
    try:
        bruto = medir(client, preparar(base))
    finally:
        os.chdir(volta)
        os.environ.pop("INGENIUM_FS_ROOTS", None)
        if raizes is not None:
            os.environ["INGENIUM_FS_ROOTS"] = raizes
        apagar(base)
    decisao = decidir(bruto)
    arquivo = gravar(f"{time.strftime('%Y%m%d-%H%M%S')}-{client.model.replace(':', '_')}-historico.json",
                     {"ambiente": ambiente, "decisao": decisao, "resultados": bruto})
    gravar("decisao-historico.json", decisao)
    imprimir(bruto, decisao)
    print(f"\nJSON bruto: {arquivo}")


if __name__ == "__main__":
    main()
