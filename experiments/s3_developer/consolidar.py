"""S3 Entrega C — consolida as métricas das suítes de validação com o modelo real (S2, A, B, C).

Uso (a partir da raiz do repositório):
    uv run --locked python experiments/s3_developer/consolidar.py ARQUIVO.json [ARQUIVO.json ...]
    (aceita padrões como experiments/*/resultados/*.json, também no PowerShell)

Aceita os JSON gravados por experiments/s2_conversa, s3_filesystem, s3_knowledge e s3_developer (validar.py).
Para cada arquivo: execuções, aprovadas, taxa de disparo da verificação de completude (execuções com ao
menos uma chamada de papel "verificacao"), custo médio por disparo (tokens de entrada da verificação),
chamadas ao modelo por execução e latência (mediana, P95 e máxima). Só biblioteca padrão.

Bloco P0 (2026-12-22): também o aquecimento do modelo (carregamento inicial, fora da latência dos cenários), as
recuperações por execução (nova tentativa, chamada textual normalizada, conferência pelo Filesystem), as recusas
de grounding, as consultas complementares não concluídas e, por arquivo, a lista dos cenários com alguma execução reprovada (a média não esconde falhas).
"Critério anterior" conta as execuções pelos critérios de antes do endurecimento de A11, C16 e C17 (2026-12-22); em
JSON sem esse campo, os dois números são o mesmo.
"""

RECUPERACOES = {"nova_tentativa", "chamada_textual_normalizada", "conferencia_pelo_filesystem"}

import glob
import json
import sys
from pathlib import Path


def percentil(values, p):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    return values[min(len(values) - 1, int(round(p * (len(values) - 1))))]


def eventos(e):
    """Tipos de evento de uma execução (P0.1); vazio em JSON anteriores ao bloco P0."""
    if "eventos" in e and isinstance(e["eventos"], list):  # S2: lista de tipos
        return [x if isinstance(x, str) else x.get("tipo") for x in e["eventos"]]
    return [x.get("tipo") for t in e.get("turnos", []) for x in (t.get("eventos") or [])]


def execucoes(data):
    """(ok, segundos, chamadas por papel, tokens de entrada da verificação, tokens de entrada totais, eventos, id,
    aprovada pelo critério anterior)."""
    if "execucoes" in data:  # S2
        for e in data["execucoes"]:
            papeis = e["papeis"]
            verif = sum(t or 0 for p, t in zip(papeis, e["tokens_entrada"]) if p == "verificacao")
            yield (e["ok"], e["segundos"], {p: papeis.count(p) for p in set(papeis)}, verif,
                   sum(t or 0 for t in e["tokens_entrada"]), eventos(e), e["cenario"], e["ok"])
        return
    for cenario in data["cenarios"]:
        for e in cenario["execucoes"]:
            papeis = e.get("por_papel") or {}
            contagem = {p: v["chamadas"] for p, v in papeis.items()}
            if not contagem:  # JSON antigo da suíte A: contagem por turno, sem tokens por papel
                for turno in e.get("turnos", []):
                    for p, n in (turno.get("chamadas_por_papel") or {}).items():
                        contagem[p] = contagem.get(p, 0) + n
            verif = (papeis.get("verificacao") or {}).get("tokens_entrada")
            yield e["ok"], e["segundos"], contagem, verif, e.get("tokens_entrada"), eventos(e), cenario["id"], e.get("ok_criterio_anterior", e["ok"])


def main():
    print("| Arquivo | Execuções | Aprovadas | Critério anterior | Disparo da verificação | Tokens por disparo (média) | Chamadas por execução "
          "| Recuperações por execução | Recusas de grounding | Complementos não concluídos | Aquecimento | Latência mediana | P95 | Máxima | Cenários com reprovação |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    nomes = [n for arg in sys.argv[1:] for n in (sorted(glob.glob(arg)) or [arg])]
    for nome in nomes:
        data = json.loads(Path(nome).read_text(encoding="utf-8"))
        if "execucoes" not in data and "cenarios" not in data:
            continue  # seleção ou calibração: não são execuções de cenários
        runs = list(execucoes(data))
        disparos = [r for r in runs if r[2].get("verificacao")]
        custo = [r[3] for r in disparos if r[3]]
        segundos = [r[1] for r in runs]
        chamadas = sum(sum(r[2].values()) for r in runs) / len(runs) if runs else 0
        recuperacoes = sum(sum(t in RECUPERACOES for t in r[5]) for r in runs) / len(runs) if runs else 0
        recusas = sum(r[5].count("recusa_grounding") for r in runs)
        complementos = sum(r[5].count("complemento_nao_concluido") for r in runs)
        aquecimento = (data.get("ambiente") or {}).get("aquecimento_s", data.get("aquecimento_s"))
        reprovados = sorted({r[6] for r in runs if not r[0]})
        print(
            f"| {Path(nome).name} | {len(runs)} | {sum(r[0] for r in runs)} | {sum(r[7] for r in runs)} | {len(disparos)}/{len(runs)} "
            f"({100 * len(disparos) / max(len(runs), 1):.0f}%) | {round(sum(custo) / len(custo)) if custo else '-'} "
            f"| {chamadas:.2f} | {recuperacoes:.2f} | {recusas} | {complementos} | {aquecimento if aquecimento is not None else '-'} s "
            f"| {percentil(segundos, 0.5)} s | {percentil(segundos, 0.95)} s | {max(segundos) if segundos else '-'} s "
            f"| {', '.join(reprovados) or 'nenhum'} |"
        )


if __name__ == "__main__":
    main()
