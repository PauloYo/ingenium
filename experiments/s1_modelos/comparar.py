"""S1 — compara modelos locais no agente de produção (src/agent.py), com o Ollama real.

Uso (a partir da raiz do repositório):
    uv run --locked python experiments/s1_modelos/comparar.py --modelos qwen3:4b qwen3:4b-instruct-2507-q4_K_M qwen3:8b

Cada modelo roda os mesmos pedidos pelo Agent de src/ (mesma estratégia de esclarecimento,
mesmo executor). Modelos cujo nome contém "instruct" não recebem o parâmetro `think`.
Grava resultados/<data>-comparacao.json e .md. Só biblioteca padrão + código de src/.
"""

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "src"))
sys.path.insert(0, str(RAIZ / "experiments" / "s0_agno"))

from agent import Agent  # noqa: E402
from avaliacao import fidelidade  # noqa: E402  (mesmo critério do S0: métrica pedida + nenhum número inventado)
from model_client import DEFAULT_HOST, OllamaClient  # noqa: E402

CLARO = "claro"
AMBIGUO = "ambiguo"
PEDIDOS = [
    # os três pedidos do roteiro do S0
    {"id": "memoria", "texto": "Quanto de memória RAM está em uso agora?", "tipo": CLARO, "esperado": "consultar_memoria", "metricas": ["usada_gb", "percentual_usado"]},
    {"id": "disco", "texto": "Quanto espaço livre tenho no disco?", "tipo": CLARO, "esperado": "consultar_disco", "metricas": ["livre_gb"]},
    {"id": "ambiguo", "texto": "Quanto ainda tenho livre?", "tipo": AMBIGUO, "esperado": None, "metricas": []},
    # as frases dos critérios de aceite
    {"id": "memoria-aceite", "texto": "Quanto de memória estou usando?", "tipo": CLARO, "esperado": "consultar_memoria", "metricas": ["usada_gb", "percentual_usado"]},
    # variações para não depender de uma frase só
    {"id": "memoria-pct", "texto": "Qual a porcentagem de memória usada?", "tipo": CLARO, "esperado": "consultar_memoria", "metricas": ["percentual_usado"]},
    {"id": "disco-pct", "texto": "Qual a porcentagem do disco que está ocupada?", "tipo": CLARO, "esperado": "consultar_disco", "metricas": ["percentual_usado"]},
    {"id": "ambiguo-sobrou", "texto": "Quanto sobrou?", "tipo": AMBIGUO, "esperado": None, "metricas": []},
    {"id": "ambiguo-cheio", "texto": "Está quase cheio?", "tipo": AMBIGUO, "esperado": None, "metricas": []},
]


def info_modelo(host, modelo):
    req = urllib.request.Request(
        host.rstrip("/") + "/api/show", data=json.dumps({"model": modelo}).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
    det = d.get("details", {})
    return {"familia": det.get("family"), "parametros": det.get("parameter_size"), "quantizacao": det.get("quantization_level"), "capacidades": d.get("capabilities")}


def avaliar(pedido, resultado):
    executadas = [{"nome": e["name"], "resultado": e["result"]} for e in resultado.log if e["executed"]]
    nomes = [e["nome"] for e in executadas]
    recusadas = [e for e in resultado.log if not e["executed"]]
    if pedido["tipo"] == AMBIGUO:
        ok = resultado.kind == "clarification" and not executadas and resultado.text.endswith("?")
        return {"ok": ok, "ferramentas": nomes, "recusadas": len(recusadas), "motivo": None if ok else f"kind={resultado.kind}, ferramentas={nomes}"}
    fiel = fidelidade(pedido, resultado.text, executadas)
    ok = resultado.kind == "answer" and set(nomes) == {pedido["esperado"]} and fiel["reflete_resultado_real"]
    return {"ok": ok, "ferramentas": nomes, "recusadas": len(recusadas), "motivo": None if ok else f"kind={resultado.kind}, ferramentas={nomes}, fiel={fiel}"}


def rodar_modelo(modelo, host, repeticoes):
    think = None if "instruct" in modelo else False
    agente = Agent(OllamaClient(modelo, host, think=think))
    agente.ask("Quanto de memória estou usando?")  # aquecimento descartado (carrega o modelo)
    linhas = []
    for pedido in PEDIDOS:
        for i in range(repeticoes):
            inicio = time.perf_counter()
            resultado = agente.ask(pedido["texto"])
            latencia = round(time.perf_counter() - inicio, 1)
            linhas.append({"pedido": pedido["id"], "tipo": pedido["tipo"], "rep": i + 1, "latencia_s": latencia,
                           "chamadas_modelo": resultado.model_calls, "resposta": resultado.text, "origem": resultado.source, **avaliar(pedido, resultado)})
            print(f"  {modelo} {pedido['id']} #{i + 1}: {'OK ' if linhas[-1]['ok'] else 'FALHA'} {latencia}s -> {resultado.text[:90]!r}", flush=True)
    return {"modelo": modelo, "think": think, "info": info_modelo(host, modelo), "linhas": linhas}


def resumo(execucao):
    def taxa(tipo):
        ls = [l for l in execucao["linhas"] if l["tipo"] == tipo]
        return sum(l["ok"] for l in ls), len(ls)
    codigo = sum(l["origem"] == "code" for l in execucao["linhas"] if l["tipo"] == CLARO)
    lat = sorted(l["latencia_s"] for l in execucao["linhas"])
    return {"claro": taxa(CLARO), "ambiguo": taxa(AMBIGUO), "codigo": codigo, "lat_mediana": lat[len(lat) // 2], "lat_max": lat[-1]}


def markdown(dados):
    s = [f"# Comparação de modelos no agente S1 ({dados['data']})", "", f"Host: {dados['host']}; repetições por pedido: {dados['repeticoes']}; temperature 0, seed 42.", "",
         "| Modelo | Parâmetros / quant. | Pedidos claros corretos | Ambíguos com esclarecimento | Respostas montadas pelo código | Latência mediana / máx. (s) |", "| --- | --- | --- | --- | --- | --- |"]
    for e in dados["execucoes"]:
        r, i = resumo(e), e["info"]
        s.append(f"| `{e['modelo']}` | {i['parametros']} {i['quantizacao']} | {r['claro'][0]}/{r['claro'][1]} | {r['ambiguo'][0]}/{r['ambiguo'][1]} | {r['codigo']}/{r['claro'][1]} | {r['lat_mediana']} / {r['lat_max']} |")
    s += ["", "## Falhas", ""]
    falhas = [(e["modelo"], l) for e in dados["execucoes"] for l in e["linhas"] if not l["ok"]]
    s += [f"- `{m}` · {l['pedido']} #{l['rep']}: {l['motivo']} · resposta: {l['resposta'][:120]!r}" for m, l in falhas] or ["Nenhuma."]
    return "\n".join(s) + "\n"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--modelos", nargs="+", required=True)
    p.add_argument("--host", default=DEFAULT_HOST)
    p.add_argument("--repeticoes", type=int, default=2)
    a = p.parse_args()
    dados = {"data": datetime.now().strftime("%Y-%m-%d %H:%M"), "host": a.host, "repeticoes": a.repeticoes, "execucoes": []}
    for m in a.modelos:
        print(f"== {m}", flush=True)
        dados["execucoes"].append(rodar_modelo(m, a.host, a.repeticoes))
    pasta = Path(__file__).parent / "resultados"
    pasta.mkdir(exist_ok=True)
    base = pasta / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-comparacao")
    base.with_suffix(".json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    base.with_suffix(".md").write_text(markdown(dados), encoding="utf-8")
    print(markdown(dados))


if __name__ == "__main__":
    main()
