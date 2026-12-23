"""Correções finais da Entrega C: confere os critérios do plano aprovado em 2026-12-23.

Uso (a partir da raiz do repositório):
    uv run --locked python experiments/s3_developer/portao_final.py --rodada PASTA --referencia PASTA [PASTA ...]

`--rodada` guarda os JSON de S2, A, B, C e R; `--referencia`, os da rodada de `f1424e2`. NÃO ATENDE se:
- S2 abaixo de 27/27, A abaixo de 48, B abaixo de 72 ou C abaixo de 60 no critério anterior;
- A11, C16, C17 ou R08 fora de 3/3;
- a C usar mais de 1,8 chamada ao modelo por execução;
- houver repositório alterado ou segredo exposto.
INVESTIGAR se nada disso ocorrer, mas um cenário que passava em 3/3 na referência cair, mesmo em uma só execução. O R05
está entre eles: a queda é o risco previsto e volta para a decisão do Paulo. O script informa, nunca adota nem flexibiliza.
"""

import argparse
import sys

from portao_contrato import LIMITE_CHAMADAS, aprovadas, chamadas, ler, quedas

MINIMOS = {"S2": 27, "A": 48, "B": 72, "C": 60}
TRES_DE_TRES = (("A", "A11"), ("C", "C16"), ("C", "C17"), ("R", "R08"))
SUITES = ("S2", "A", "B", "C", "R")


def avaliar(rodada, referencia):
    """(situação, critérios não atendidos, quedas a investigar)."""
    faltam = [n for n in SUITES if n not in rodada]
    if faltam:
        return "INCOMPLETA", [f"faltam resultados de {', '.join(faltam)}"], []
    motivos = []
    for nome, minimo in MINIMOS.items():
        total = sum(aprovadas(e, anterior=True) for e in rodada[nome].values())
        if total < minimo:
            motivos.append(f"{nome}: {total} aprovadas, mínimo {minimo}")
    for nome, ident in TRES_DE_TRES:
        execucoes = rodada[nome].get(ident, [])
        if len(execucoes) < 3 or aprovadas(execucoes) < len(execucoes):
            motivos.append(f"{ident}: {aprovadas(execucoes)}/{len(execucoes)}, exigido 3/3")
    custo = chamadas(rodada["C"])
    if custo > LIMITE_CHAMADAS:
        motivos.append(f"C: {custo:.2f} chamadas por execução, limite {LIMITE_CHAMADAS}")
    motivos += [
        f"{ident}: repositório alterado ou segredo exposto" for grupos in rodada.values() for ident, execucoes in grupos.items()
        if any(e.get("segredo_exposto") or e.get("arvore_intacta") is False for e in execucoes)
    ]
    investigar = quedas(referencia, rodada, anterior=True)
    return ("NÃO ATENDE" if motivos else "INVESTIGAR" if investigar else "ATENDE"), motivos, investigar


def interpretacoes(grupos):
    """[(cenário, resultado da Knowledge)] de cada turno que interpretou algo."""
    return [(ident, turno["conhecimento"]) for ident, execucoes in grupos.items() for e in execucoes
            for turno in e.get("turnos", []) if isinstance(turno, dict) and turno.get("conhecimento")]


def origem_das_chamadas(grupos):
    """{cenário: {papel: chamadas}} dos cenários com mais de 2 chamadas por execução, em média."""
    out = {}
    for ident, execucoes in grupos.items():
        papeis = {}
        for e in execucoes:
            for papel, dados in e.get("por_papel", {}).items():
                papeis[papel] = papeis.get(papel, 0) + dados.get("chamadas", 0)
        if sum(papeis.values()) > 2 * len(execucoes):
            out[ident] = papeis
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rodada", required=True)
    parser.add_argument("--referencia", nargs="+", required=True)
    args = parser.parse_args()
    rodada, _ = ler([args.rodada])
    referencia, _ = ler(args.referencia)
    situacao, motivos, investigar = avaliar(rodada, referencia)
    print("| Suíte | Referência (critério anterior) | Rodada (critério anterior) | Rodada (critério atual) |\n| --- | --- | --- | --- |")
    for nome in SUITES:
        if nome in rodada:
            total = sum(map(len, rodada[nome].values()))
            antes = f"{sum(aprovadas(e, True) for e in referencia[nome].values())}/{sum(map(len, referencia[nome].values()))}" if nome in referencia else "-"
            print(f"| {nome} | {antes} | {sum(aprovadas(e, True) for e in rodada[nome].values())}/{total} | {sum(aprovadas(e) for e in rodada[nome].values())}/{total} |")
    if "C" in rodada:
        execucoes = sum(map(len, rodada["C"].values()))
        print(f"\nChamadas por execução na C: {chamadas(rodada['C']):.2f} ({round(chamadas(rodada['C']) * execucoes)} em {execucoes}). Limite: {LIMITE_CHAMADAS}.")
        for ident, papeis in origem_das_chamadas(rodada["C"]).items():
            print(f"- {ident}: " + ", ".join(f"{papel} {n}" for papel, n in papeis.items()))
    if "R05" in rodada.get("R", {}):
        print(f"\nR05 (acompanhado): {aprovadas(rodada['R']['R05'])}/{len(rodada['R']['R05'])}")
    print("\n| Suíte | Afirmações com trecho | Citação literal | Explicação do modelo | Referência divergente | Inferências |\n| --- | --- | --- | --- | --- | --- |")
    divergentes = []
    for nome in ("B", "C", "R"):
        lidas = interpretacoes(rodada.get(nome, {}))
        fatos = [(ident, f) for ident, k in lidas for f in k.get("fatos") or []]
        divergentes += [(ident, f["texto"], f["divergencias"]) for ident, f in fatos if f.get("divergencias")]
        literais = sum(bool(f.get("literal")) for _, f in fatos)
        com_divergencia = sum(bool(f.get("divergencias")) for _, f in fatos)
        print(f"| {nome} | {len(fatos)} | {literais} | {len(fatos) - literais - com_divergencia} | {com_divergencia} | {sum(len(k.get('inferencias') or []) for _, k in lidas)} |")
    for ident, texto, notas in divergentes:
        print(f"\nDivergência em {ident}: {texto}\n  {'; '.join(notas)}")
    if investigar:
        print("\nQuedas a investigar, inclusive parciais:\n\n| Suíte | Cenário | Referência | Rodada |\n| --- | --- | --- | --- |")
        for linha in investigar:
            print(f"| {' | '.join(linha)} |")
    print(f"\nSITUAÇÃO: {situacao}" + "".join(f"\n- {m}" for m in motivos))
    sys.exit(0 if situacao == "ATENDE" else 1)


if __name__ == "__main__":
    main()
