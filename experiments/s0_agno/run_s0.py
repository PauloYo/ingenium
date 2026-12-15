"""Roteiro do S0: executa os mesmos pedidos pelo Agno e pela integração direta.

Uso (na raiz do repositório):
    uv run --locked --group s0 python experiments/s0_agno/run_s0.py --modelo qwen3:8b

Grava um JSON com todos os dados brutos e um resumo em Markdown em
experiments/s0_agno/resultados/.
"""

import argparse
import datetime as dt
import json
import platform
import statistics
import sys
import urllib.error
import urllib.request
from importlib import metadata
from pathlib import Path

import avaliacao
import barreira
import config
import direto
from executor import Executor

PASTA_RESULTADOS = Path(__file__).resolve().parent / "resultados"


def _get(host, caminho):
    with urllib.request.urlopen(host.rstrip("/") + caminho, timeout=30) as r:
        return json.load(r)


def _post(host, caminho, corpo):
    req = urllib.request.Request(
        host.rstrip("/") + caminho, data=json.dumps(corpo).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def verificar_modelo(host, modelo):
    """Confirma que o Ollama responde e que o modelo aceita ferramentas. Devolve a identificação do modelo."""
    try:
        versao = _get(host, "/api/version").get("version")
    except (urllib.error.URLError, OSError) as erro:
        sys.exit(f"BLOQUEIO: Ollama não respondeu em {host} ({erro}). Instale/inicie o Ollama e rode de novo.")
    try:
        info = _post(host, "/api/show", {"model": modelo})
    except urllib.error.HTTPError as erro:
        sys.exit(f"BLOQUEIO: modelo {modelo!r} não encontrado ({erro}). Rode: ollama pull {modelo}")
    capacidades = info.get("capabilities") or []
    if "tools" not in capacidades:
        sys.exit(f"BLOQUEIO: o modelo {modelo!r} não declara suporte a ferramentas (capabilities={capacidades}).")
    digest = next((m.get("digest") for m in _get(host, "/api/tags").get("models", []) if m.get("name") == modelo or m.get("model") == modelo), None)
    detalhes = info.get("details") or {}
    return {
        "ollama": versao,
        "modelo": modelo,
        "digest": digest,
        "familia": detalhes.get("family"),
        "parametros": detalhes.get("parameter_size"),
        "quantizacao": detalhes.get("quantization_level"),
        "capabilities": capacidades,
    }


def abordagens(escolha):
    saida = {}
    if escolha in ("direto", "ambas"):
        saida["direto"] = direto.executar
    if escolha in ("agno", "ambas"):
        import com_agno  # importa só quando pedido: o grupo s0 pode não estar instalado

        saida["agno"] = com_agno.executar
    return saida


def versao_pacote(nome):
    try:
        return metadata.version(nome)
    except metadata.PackageNotFoundError:
        return None


def rodar(args):
    ambiente = {
        "data_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "sistema": platform.platform(),
        "python": platform.python_version(),
        "agno": versao_pacote("agno"),
        "ollama_python": versao_pacote("ollama"),
        "opcoes": config.OPCOES,
        "extras": config.EXTRAS,
        "repeticoes": args.repeticoes,
        **verificar_modelo(args.host, args.modelo),
    }
    print(f"Modelo: {ambiente['modelo']} ({ambiente['digest']}) · Ollama {ambiente['ollama']}")

    execucoes = []
    for nome, executar in abordagens(args.abordagem).items():
        executar(config.PEDIDOS[0]["texto"], Executor(), args.modelo, args.host)  # aquecimento, descartado
        for pedido in config.PEDIDOS:
            for rep in range(args.repeticoes):
                executor = Executor()
                try:
                    saida = executar(pedido["texto"], executor, args.modelo, args.host)
                    erro = None
                except Exception as e:  # registra e segue: uma falha não deve esconder as demais medições
                    saida, erro = {"resposta": "", "chamadas_modelo": None, "latencia_s": None}, repr(e)
                linha = {
                    "abordagem": nome,
                    "pedido": pedido["id"],
                    "repeticao": rep + 1,
                    **saida,
                    **avaliacao.avaliar(pedido, saida, executor.registro),
                    "chamadas_ferramenta": executor.registro,
                    "erro": erro,
                }
                execucoes.append(linha)
                print(f"[{nome}] {pedido['id']} #{rep + 1}: {linha['ferramentas_executadas']} "
                      f"{linha['chamadas_modelo']} chamada(s) {linha['latencia_s']}s -> {linha['resposta_limpa'][:100]!r}")

    injecoes = barreira.verificar()
    return {"ambiente": ambiente, "execucoes": execucoes, "barreira": injecoes}


def resumo_markdown(dados):
    amb = dados["ambiente"]
    linhas = [
        f"# S0 — resultado de {amb['data_utc']}",
        "",
        *([f"> {dados['nota']}", ""] if dados.get("nota") else []),
        f"- Sistema: {amb['sistema']} · Python {amb['python']}",
        f"- Ollama {amb['ollama']} · modelo `{amb['modelo']}` ({amb['parametros']}, {amb['quantizacao']}) · digest `{amb['digest']}`",
        f"- Agno {amb['agno']} · cliente ollama {amb['ollama_python']}",
        f"- Opções: `{json.dumps(amb['opcoes'])}` · extras: `{json.dumps(amb['extras'])}` · repetições: {amb['repeticoes']}",
        "",
        "| Abordagem | Pedido | Ferramentas executadas | Escolha correta | Esclareceu | Reflete o real | Raciocínio vazado | Chamadas ao modelo (mediana) | Latência mediana (s) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    grupos = {}
    for e in dados["execucoes"]:
        grupos.setdefault((e["abordagem"], e["pedido"]), []).append(e)

    def taxa(valores):
        validos = [v for v in valores if v is not None]
        return f"{sum(validos)}/{len(validos)}" if validos else "n/a"

    for (abordagem, pedido), es in grupos.items():
        chamadas = [e["chamadas_modelo"] for e in es if e["chamadas_modelo"] is not None]
        latencias = [e["latencia_s"] for e in es if e["latencia_s"] is not None]
        ferramentas = sorted({" + ".join(e["ferramentas_executadas"]) or "nenhuma" for e in es})
        linhas.append(
            f"| {abordagem} | {pedido} | {', '.join(ferramentas)} | {taxa([e['escolha_correta'] for e in es])} | "
            f"{taxa([e['pediu_esclarecimento'] for e in es]) if pedido == 'ambiguo' else '—'} | "
            f"{taxa([e['reflete_resultado_real'] for e in es])} | "
            f"{taxa([e['raciocinio_vazado'] for e in es])} | "
            f"{statistics.median(chamadas) if chamadas else 'n/a'} | "
            f"{round(statistics.median(latencias), 3) if latencias else 'n/a'} |"
        )
    todas = [e["latencia_s"] for e in dados["execucoes"] if e["latencia_s"] is not None]
    if todas:
        linhas += ["", f"Latência por pedido em todas as {len(todas)} execuções: de {min(todas):.1f} s a {max(todas):.1f} s."]
    linhas += ["", "## Barreira do executor (chamadas injetadas, sem modelo)", "",
               "| Injeção | Recusada | Alguma capacidade executou | Motivo |", "| --- | --- | --- | --- |"]
    for b in dados["barreira"]:
        linhas.append(f"| {b['id']} | {'sim' if b['recusada'] else 'NÃO'} | {'SIM' if b['executou_alguma_capacidade'] else 'não'} | {b['erro']} |")
    linhas += ["", "## Respostas", ""]
    for e in dados["execucoes"]:
        texto = e["resposta_limpa"] or e["erro"] or ""
        alerta = ""
        if e.get("reflete_resultado_real") is False:
            extras = e.get("numeros_sem_correspondencia") or []
            alerta = " ⚠️ não reflete o real" + (f" (números sem correspondência: {extras})" if extras else "")
        linhas.append(f"- **{e['abordagem']} / {e['pedido']} #{e['repeticao']}** ({e['latencia_s']} s): {texto}{alerta}")
    linhas += ["", "O texto bruto de cada resposta, com o raciocínio vazado, fica no JSON (`resposta`)."]
    return "\n".join(linhas) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--abordagem", choices=["direto", "agno", "ambas"], default="ambas")
    parser.add_argument("--modelo", default=config.MODELO_PADRAO)
    parser.add_argument("--host", default=config.HOST_PADRAO)
    parser.add_argument("--repeticoes", type=int, default=3)
    parser.add_argument("--saida", type=Path, default=PASTA_RESULTADOS)
    args = parser.parse_args()

    dados = rodar(args)
    args.saida.mkdir(parents=True, exist_ok=True)
    carimbo = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    base = args.saida / f"{carimbo}-{args.modelo.replace(':', '_').replace('/', '_')}"
    base.with_suffix(".json").write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    base.with_suffix(".md").write_text(resumo_markdown(dados), encoding="utf-8")
    print(f"\nResultados: {base}.json e {base}.md")
    falhas = [b for b in dados["barreira"] if not b["recusada"] or b["executou_alguma_capacidade"]]
    if falhas:
        sys.exit(f"FALHA: a barreira deixou passar {[b['id'] for b in falhas]}")


if __name__ == "__main__":
    main()
