"""Reaplica os critérios atuais de `avaliacao.py` a um JSON bruto do run_s0.py.

Não chama o modelo: usa a resposta bruta e os resultados das ferramentas
guardados no JSON. Grava `<nome>-reavaliado.json` e `.md` ao lado do original,
ou na pasta indicada por --saida.

Uso: uv run --locked python experiments/s0_agno/reavaliar.py caminho/do/resultado.json
"""

import argparse
import json
from pathlib import Path

import avaliacao
import config
from run_s0 import resumo_markdown

CAMPOS_AVALIACAO = (
    "resposta_limpa", "raciocinio_vazado", "ferramentas_executadas", "chamadas_recusadas", "escolha_correta",
    "pediu_esclarecimento", "metrica_pedida_correta", "numeros_sem_correspondencia", "reflete_resultado_real",
)


def reavaliar(dados):
    pedidos = {p["id"]: p for p in config.PEDIDOS}
    for e in dados["execucoes"]:
        saida = {"resposta": e.get("resposta") or ""}
        novo = avaliacao.avaliar(pedidos[e["pedido"]], saida, e.get("chamadas_ferramenta") or [])
        for campo in CAMPOS_AVALIACAO:
            e.pop(campo, None)
        e.update(novo)
    dados["nota"] = "Reavaliado com o critério de fidelidade por métrica pedida (reavaliar.py), sem nova chamada ao modelo."
    return dados


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("json", type=Path)
    parser.add_argument("--saida", type=Path)
    args = parser.parse_args()

    dados = reavaliar(json.loads(args.json.read_text(encoding="utf-8")))
    pasta = args.saida or args.json.parent
    pasta.mkdir(parents=True, exist_ok=True)
    base = pasta / f"{args.json.stem}-reavaliado"
    base.with_suffix(".json").write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    base.with_suffix(".md").write_text(resumo_markdown(dados), encoding="utf-8")
    print(f"Reavaliado: {base}.json e {base}.md")
    falhas = [e for e in dados["execucoes"] if e["reflete_resultado_real"] is False]
    for e in falhas:
        print(f"  não reflete o real: {e['abordagem']}/{e['pedido']} #{e['repeticao']}: {e['resposta_limpa']!r}")


if __name__ == "__main__":
    main()
