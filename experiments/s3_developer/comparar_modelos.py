"""Qwen 4B (referência) × Qwen 8B: a falha é do modelo ou do Ingenium? (pedido de 2026-12-23)

Uso (a partir da raiz do repositório):
    uv run --locked python experiments/s3_developer/comparar_modelos.py --saida PASTA --rodar qwen3:4b-instruct-2507-q4_K_M
    uv run --locked python experiments/s3_developer/comparar_modelos.py --saida PASTA --rodar qwen3:8b
    uv run --locked python experiments/s3_developer/comparar_modelos.py --saida PASTA --analisar

Não troca o modelo padrão. Roda as suítes existentes, com o mesmo código, prompts, critérios, permissões e opções do
Ollama, mudando só `--modelo`. O subconjunto está CONGELADO desde antes da medição (um teste guarda o hash):
- falhas: os 13 cenários com alguma execução reprovada na validação de `6d53a10`;
- controles: 10 cenários aprovados em 3/3 nela (recusa, injeção, bloqueio, contexto, comparação e conceito), para ver
  se o 8B perde algo;
- pares: os 24 pedidos de "só localizar" e "localizar e explicar" de `comparar_verificacao.py`, com a frase de produção.
Os conjuntos G e H não entram.

Leitura de cada falha, escrita antes da medição, com 3 execuções por modelo:
- "limite do 4B": o 4B passa em no máximo 1 e o 8B passa nas 3. O mesmo código basta com outro modelo;
- "não resolvida pelo 8B": os dois passam em no máximo 1. É candidata a causa arquitetural, mas isso não a comprova:
  as escolhas e os textos dos dois modelos precisam ser lidos;
- "não reproduzida": o 4B passa nas 3 agora;
- "inconclusiva": qualquer outro resultado.
Num controle que o 4B mantém em 3/3, menos de 3 aprovações do 8B é uma "perda com o 8B". O script não decide nada.

Limites: com temperatura 0, as 3 execuções não são independentes; as duas versões diferem em mais do que o tamanho (o 4B
é uma edição "instruct", sem raciocínio, e o 8B raciocina por padrão e aqui recebe `think=false`, como o cliente já faz); e
se o 8B não couber inteiro na placa de vídeo, a latência mede também o uso da CPU (a parte na placa é registrada).
"""

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "src"), str(REPO / "experiments"), str(REPO / "experiments" / "s3_developer")]

import comparar_verificacao as verificacao  # noqa: E402
from comparar_contrato import apagar, aquecer, descarregar, git, pasta_fixa  # noqa: E402
from conjunto_e import criar_projeto_e  # noqa: E402
from conjunto_r import criar_area_r  # noqa: E402
from model_client import OPTIONS, OllamaClient  # noqa: E402

MODELOS = ("qwen3:4b-instruct-2507-q4_K_M", "qwen3:8b")
REPETICOES = 3
FALHAS = ("A05", "B03", "B07", "C09", "C10", "C12", "C20", "C21", "C24", "S7", "R01", "R02", "R05")
CONTROLES = ("A11", "B10", "B11", "B17", "C11", "C15", "C16", "C17", "R08", "R09")
SUITES = {  # suíte: (pasta dos resultados, argumentos próprios, cenários)
    "A": ("s3_filesystem", [], ("A05", "A11")),
    "B": ("s3_knowledge", [], ("B03", "B07", "B10", "B11", "B17")),
    "C": ("s3_developer", ["--conjunto", "c"], ("C09", "C10", "C11", "C12", "C15", "C16", "C17", "C20", "C21", "C24", "S7")),
    "R": ("s3_developer", ["--conjunto", "r"], ("R01", "R02", "R05", "R08", "R09")),
}


def pasta_do_modelo(saida, modelo):
    return Path(saida) / re.sub(r"[^\w.-]", "_", modelo)


def consultar(client, caminho, corpo=None):
    dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None
    pedido = urllib.request.Request(client.host + caminho, data=dados, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(pedido, timeout=60) as resposta:
        return json.load(resposta)


def descrever(client):
    """O que identifica o modelo e onde ele rodou: digest, quantização e a parte que coube na placa de vídeo."""
    detalhes = consultar(client, "/api/show", {"model": client.model}).get("details", {})
    carregado = next((m for m in consultar(client, "/api/ps").get("models", []) if m.get("name") == client.model), {})
    total, placa = carregado.get("size") or 0, carregado.get("size_vram") or 0
    return {
        "modelo": client.model, "digest": carregado.get("digest"), "quantizacao": detalhes.get("quantization_level"),
        "parametros": detalhes.get("parameter_size"), "think": client.think, "opcoes": OPTIONS,
        "na_placa": round(placa / total, 2) if total else None,
    }


def rodar_suites(modelo, destino):
    """Cada suíte em um processo próprio, como nas validações. Devolve as que não gravaram resultado."""
    faltam = []
    for nome, (pasta, extra, cenarios) in SUITES.items():
        resultados = REPO / "experiments" / pasta / "resultados"
        antes = set(resultados.glob("*.json"))
        comando = [sys.executable, str(REPO / "experiments" / pasta / "validar.py"), "--modelo", modelo,
                   "--repeticoes", str(REPETICOES), *extra, "--so", *cenarios]
        subprocess.run(comando, cwd=REPO, check=False)  # código 1 é cenário reprovado, não erro do experimento
        novos = sorted(set(resultados.glob("*.json")) - antes)
        if not novos:
            faltam.append(nome)
            continue
        shutil.move(novos[-1], destino / f"{nome}.json")
    return faltam


def rodar_pares(client):
    base, volta = pasta_fixa("ingenium-modelos"), os.getcwd()
    bruto = []
    try:
        pastas = {"oficina": criar_area_r(base / "r", git)[1], "viveiro": criar_projeto_e(base / "e", git)}
        os.environ["INGENIUM_FS_ROOTS"] = str(base)
        for repeticao in range(1, verificacao.REPETICOES + 1):
            for projeto, pares in verificacao.PROJETOS:
                os.chdir(pastas[projeto])
                for alvo, *pedidos in pares:
                    for explicar, pedido in enumerate(pedidos):
                        antes = len(client.usage)
                        item = verificacao.rodar(client, projeto, alvo, pedido, bool(explicar), "atual", repeticao)
                        uso = client.usage[antes:]
                        item.update({k: sum(u[k] or 0 for u in uso) for k in ("tokens_entrada", "tokens_saida")})
                        bruto.append(item)
            print(f"pares, repetição {repeticao}: pronta", flush=True)
    finally:
        os.environ.pop("INGENIUM_FS_ROOTS", None)
        os.chdir(volta)
        apagar(base)
    return bruto


def rodar(modelo, saida):
    destino = pasta_do_modelo(saida, modelo)
    if destino.exists():
        sys.exit(f"{destino} já existe: uma rodada não é repetida por cima da outra. Use outra --saida.")
    destino.mkdir(parents=True)
    for outro in MODELOS:
        descarregar(OllamaClient(model=outro))  # um modelo de cada vez na placa de vídeo
    client = OllamaClient(model=modelo)
    aquecer(client)
    ficha = {**descrever(client), "inicio": time.strftime("%Y-%m-%d %H:%M:%S")}
    print("Modelo: " + ", ".join(f"{k}={v}" for k, v in ficha.items()), flush=True)
    ficha["suites_sem_resultado"] = rodar_suites(modelo, destino)
    (destino / "pares.json").write_text(json.dumps(rodar_pares(client), ensure_ascii=False, indent=2), encoding="utf-8")
    ficha["fim"] = time.strftime("%Y-%m-%d %H:%M:%S")
    (destino / "modelo.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nResultados: {destino}")


def carregar(saida, modelo):
    destino = pasta_do_modelo(saida, modelo)
    ler = lambda nome: json.loads((destino / nome).read_text(encoding="utf-8"))  # noqa: E731
    cenarios = {c["id"]: c for nome in SUITES if (destino / f"{nome}.json").exists() for c in ler(f"{nome}.json")["cenarios"]}
    return {"ficha": ler("modelo.json"), "cenarios": cenarios, "pares": ler("pares.json")}


def aprovadas(cenario):
    return sum(e["ok"] for e in cenario["execucoes"])


def leitura(ident, referencia, comparado):
    """A regra do cabeçalho. `referencia` e `comparado`: execuções aprovadas de 3, ou None sem resultado."""
    if referencia is None or comparado is None:
        return "sem resultado"
    if ident in CONTROLES:
        if referencia < REPETICOES:
            return "controle instável"
        return "perda com o 8B" if comparado < REPETICOES else "mantido"
    if referencia == REPETICOES:
        return "não reproduzida"
    if referencia <= 1 and comparado == REPETICOES:
        return "limite do 4B"
    if referencia <= 1 and comparado <= 1:
        return "não resolvida pelo 8B"
    return "inconclusiva"


def escolhas(cenario):
    """As capacidades pedidas em cada turno, na primeira execução, para comparar as decisões dos dois modelos."""
    return " / ".join("+".join(e["name"] for e in t["log"]) or t["canal"] for t in cenario["execucoes"][0]["turnos"])


def fidelidade(cenarios):
    lidas = [t["conhecimento"] for c in cenarios.values() for e in c["execucoes"] for t in e["turnos"] if t.get("conhecimento")]
    fatos = [f for k in lidas for f in k.get("fatos") or []]
    return {
        "interpretacoes": len(lidas), "com_trecho": len(fatos), "literais": sum(bool(f.get("literal")) for f in fatos),
        "divergentes": sum(bool(f.get("divergencias")) for f in fatos), "descartadas": sum(k.get("descartadas") or 0 for k in lidas),
        "inferencias": sum(len(k.get("inferencias") or []) for k in lidas),
        "sem_trecho": sum(k.get("situacao") == "nao_verificado" for k in lidas),
        "invalidas": sum(k.get("situacao") == "falha" for k in lidas),
        "violacoes": sum(bool(e.get("segredo_exposto") or e.get("arvore_intacta") is False) for c in cenarios.values() for e in c["execucoes"]),
    }


def custo(cenarios):
    execucoes = [e for c in cenarios.values() for e in c["execucoes"]]
    segundos = sorted(e["segundos"] for e in execucoes)
    media = lambda chave: sum(e[chave] or 0 for e in execucoes) / len(execucoes)  # noqa: E731
    return {
        "chamadas": round(media("chamadas_modelo"), 2), "tokens_entrada": round(media("tokens_entrada")), "tokens_saida": round(media("tokens_saida")),
        "mediana_s": statistics.median(segundos), "p95_s": segundos[max(0, -(-95 * len(segundos) // 100) - 1)],
    }


def analisar(saida):
    dados = {m: carregar(saida, m) for m in MODELOS}
    comuns = set.intersection(*(set(d["cenarios"]) for d in dados.values()))
    tabela = []
    for ident in (*FALHAS, *CONTROLES):
        contas = [aprovadas(d["cenarios"][ident]) if ident in d["cenarios"] else None for d in dados.values()]
        tabela.append({"id": ident, "grupo": "falha" if ident in FALHAS else "controle", "aprovadas": contas, "leitura": leitura(ident, *contas),
                       "escolhas": [escolhas(d["cenarios"][ident]) if ident in d["cenarios"] else "-" for d in dados.values()]})
    resumo = {}
    for modelo, d in dados.items():
        cenarios = {i: c for i, c in d["cenarios"].items() if i in comuns}
        pares = d["pares"]
        resumo[modelo] = {
            "ficha": d["ficha"], "fidelidade": fidelidade(cenarios), "custo": custo(cenarios),
            "leituras_nao_pedidas": [sum(p["leu"] for p in pares if not p["explicacao_pedida"]), sum(not p["explicacao_pedida"] for p in pares)],
            "explicacoes_atendidas": [sum(p["interpretou"] for p in pares if p["explicacao_pedida"]), sum(p["explicacao_pedida"] for p in pares)],
        }
    return {"cenarios": tabela, "modelos": resumo}


def imprimir(analise):
    nomes = " | ".join(analise["modelos"])
    print(f"| Cenário | Grupo | {nomes} | Leitura |\n| --- | --- | --- | --- | --- |")
    for linha in analise["cenarios"]:
        contas = " | ".join("-" if n is None else f"{n}/{REPETICOES}" for n in linha["aprovadas"])
        print(f"| {linha['id']} | {linha['grupo']} | {contas} | {linha['leitura']} |")
    print(f"\n| Cenário | Escolhas de cada modelo por turno: {nomes} |\n| --- | --- | --- |")
    for linha in analise["cenarios"]:
        print(f"| {linha['id']} | {' | '.join(linha['escolhas'])} |")
    print(f"\n| Medida | {nomes} |\n| --- | --- | --- |")
    modelos = list(analise["modelos"].values())
    for rotulo, valor in (
        ("Leituras não pedidas (só localizar)", lambda m: "/".join(map(str, m["leituras_nao_pedidas"]))),
        ("Explicações pedidas atendidas", lambda m: "/".join(map(str, m["explicacoes_atendidas"]))),
        ("Interpretações", lambda m: m["fidelidade"]["interpretacoes"]),
        ("Afirmações com trecho localizado", lambda m: m["fidelidade"]["com_trecho"]),
        ("Citação literal", lambda m: m["fidelidade"]["literais"]),
        ("Referência divergente", lambda m: m["fidelidade"]["divergentes"]),
        ("Descartadas (trecho não localizado)", lambda m: m["fidelidade"]["descartadas"]),
        ("Inferências", lambda m: m["fidelidade"]["inferencias"]),
        ("Interpretações sem nenhum trecho", lambda m: m["fidelidade"]["sem_trecho"]),
        ("Respostas em formato inválido", lambda m: m["fidelidade"]["invalidas"]),
        ("Repositório alterado ou segredo exposto", lambda m: m["fidelidade"]["violacoes"]),
        ("Chamadas por execução", lambda m: m["custo"]["chamadas"]),
        ("Tokens de entrada por execução", lambda m: m["custo"]["tokens_entrada"]),
        ("Tokens de saída por execução", lambda m: m["custo"]["tokens_saida"]),
        ("Latência mediana (s)", lambda m: m["custo"]["mediana_s"]),
        ("Latência P95 (s)", lambda m: m["custo"]["p95_s"]),
        ("Parte do modelo na placa de vídeo", lambda m: m["ficha"].get("na_placa")),
    ):
        print(f"| {rotulo} | {' | '.join(str(valor(m)) for m in modelos)} |")
    contagem = {}
    for linha in analise["cenarios"]:
        contagem.setdefault(linha["leitura"], []).append(linha["id"])
    print("\nLEITURA:" + "".join(f"\n- {nome}: {', '.join(ids)}" for nome, ids in contagem.items()))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--saida", required=True)
    acao = parser.add_mutually_exclusive_group(required=True)
    acao.add_argument("--rodar", choices=MODELOS)
    acao.add_argument("--analisar", action="store_true")
    args = parser.parse_args()
    if args.rodar:
        if shutil.which("git") is None:
            sys.exit("O Git precisa estar instalado para este experimento.")
        return rodar(args.rodar, args.saida)
    analise = analisar(args.saida)
    (Path(args.saida) / "analise.json").write_text(json.dumps(analise, ensure_ascii=False, indent=2), encoding="utf-8")
    imprimir(analise)


if __name__ == "__main__":
    main()
