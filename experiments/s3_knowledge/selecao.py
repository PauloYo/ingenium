"""S3 Entrega B — mede a escolha do orquestrador entre mostrar e interpretar documentos, por variante de contrato.

Uso (a partir da raiz do repositório):
    uv run --locked python experiments/s3_knowledge/selecao.py [--modelo NOME] [--repeticoes N]

Na 1ª rodada com o modelo real, pedidos como "Resuma o README.md" e "Explique o notas.md" foram para
`ler_arquivo` (mostrar o texto) em vez de `interpretar_documentos`. Antes de qualquer regra no código, este
script mede só a primeira chamada do orquestrador (sem executar nada) com variantes das descrições e dos
rótulos de domínio, sobre um conjunto de pedidos que vai além dos cenários B: frases de interpretação, de
exibição e compostas. Imprime o acerto por variante e por pedido e grava o JSON em resultados/.
Só biblioteca padrão + código de src/.
"""

import argparse
import copy
import json
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

import agent as agent_module  # noqa: E402
import capabilities  # noqa: E402
from model_client import OllamaClient  # noqa: E402

I, L, B, F, D = "interpretar_documentos", "ler_arquivo", "buscar_arquivos", "info_arquivo", "consultar_disco"

# (pedido, capacidades esperadas, tipo)
PEDIDOS = [
    ("Resuma o README.md.", {I}, "interpretar"),
    ("Explique o propósito do documento notas_estudo.txt.", {I}, "interpretar"),
    ("Explique o conteúdo do notas.md.", {I}, "interpretar"),
    ("Resuma o manual.md.", {I}, "interpretar"),
    ("Do que trata o STATUS.md?", {I}, "interpretar"),
    ("Me dê um resumo do ROADMAP.md.", {I}, "interpretar"),
    ("O que o DECISOES.md diz sobre banco de dados?", {I}, "interpretar"),
    ("Analise o STATUS.md e diga o que falta fazer.", {I}, "interpretar"),
    ("Faça uma síntese do README.md.", {I}, "interpretar"),
    ("Quais são os pontos principais do ROADMAP.md?", {I}, "interpretar"),
    ("Leia o README.md.", {L}, "mostrar"),
    ("Mostre o conteúdo do ROADMAP.md.", {L}, "mostrar"),
    ("Abra o notas.md.", {L}, "mostrar"),
    ("Exiba o STATUS.md.", {L}, "mostrar"),
    ("Leia o arquivo DECISOES.md desta pasta.", {L}, "mostrar"),
    ("Encontre o README.md e explique o propósito do projeto.", {B, I}, "composto"),
    ("Qual é o tamanho do ROADMAP.md e quais são seus principais objetivos?", {F, I}, "composto"),
    ("Resuma o README.md e informe quanto espaço livre tenho no disco.", {D, I}, "composto"),
    ("Encontre o STATUS.md e diga o que falta fazer.", {B, I}, "composto"),
    ("Qual é o tamanho do README.md?", {F}, "mostrar"),
    ("Encontre os arquivos Markdown desta pasta.", {B}, "mostrar"),
]

LER_V1 = capabilities.CAPABILITIES[L]["description"]
BUSCAR_V4 = capabilities.CAPABILITIES[B]["description"]
INFO_V4 = capabilities.CAPABILITIES[F]["description"]
BUSCAR_V1 = (
    "Procura arquivos pelo nome na pasta atual (ou na pasta indicada) e nas subpastas. "
    "padrao é parte do nome ou um curinga, por exemplo *.py para arquivos Python."
)
INFO_V1 = "Consulta tamanho, tipo e data de modificação de um arquivo ou pasta."
INTERPRETAR_V1 = capabilities.CAPABILITIES[I]["description"]
LER_V0 = "Mostra o conteúdo de um arquivo de texto, Markdown ou código-fonte, como está, sem interpretar."
INTERPRETAR_V0 = (
    "Lê até 3 documentos de texto ou Markdown e responde uma pergunta sobre o conteúdo: resumir, explicar o "
    "propósito, extrair decisões, objetivos ou pendências, responder uma dúvida sobre o documento ou comparar "
    "documentos. Para só mostrar o texto do arquivo, use ler_arquivo."
)
DOMINIOS_V2 = {
    "arquivos": "arquivos e pastas: localizar, listar, ver tamanho e datas, e mostrar o texto como está",
    "conhecimento": "entender o conteúdo de documentos: resumir, explicar, extrair informações e comparar",
}


def variantes():
    """nome -> (descrições, rótulos de domínio, renomear ler_arquivo para)."""
    # 2ª rodada: V0 10/18, V1 16/18, V2 15/18, V3 13/18 (ver docs/STATUS.md); ficam V1 e a variante atual
    return {
        "V1 (2ª e 3ª rodadas)": ({L: LER_V1, I: INTERPRETAR_V1, B: BUSCAR_V1, F: INFO_V1}, {}, None),
        "V4 (V1 + buscar/info dizem que não leem o conteúdo, código atual)": (
            {L: LER_V1, I: INTERPRETAR_V1, B: BUSCAR_V4, F: INFO_V4}, {}, None
        ),
    }


def aplicar(descricoes, dominios, renomear):
    """Muda o registro no próprio objeto (o agente usa o mesmo dict) e devolve o estado para restaurar."""
    caps, doms = capabilities.CAPABILITIES, capabilities.DOMAINS
    salvo = (copy.copy(caps), copy.copy(doms))
    for nome, texto in descricoes.items():
        caps[nome] = {**caps[nome], "description": texto}
    doms.update(dominios)
    if renomear:
        caps[renomear] = caps.pop(L)
    return salvo


def restaurar(salvo):
    caps, doms = salvo
    capabilities.CAPABILITIES.clear()
    capabilities.CAPABILITIES.update(caps)
    capabilities.DOMAINS.clear()
    capabilities.DOMAINS.update(doms)


def escolha(client, pedido):
    messages = [{"role": "system", "content": agent_module.instructions()}, {"role": "user", "content": pedido}]
    message = client.chat(messages, agent_module._tools())
    return sorted({agent_module._function(c)[0] for c in message.get("tool_calls") or [] if isinstance(c, dict)})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--modelo", default=None)
    parser.add_argument("--repeticoes", type=int, default=1)
    args = parser.parse_args()
    client = OllamaClient(model=args.modelo)
    bruto = []
    print("| Variante | Interpretar | Mostrar | Composto | Total | Tokens entrada (mediana) |")
    print("| --- | --- | --- | --- | --- | --- |")
    detalhes = {}
    for nome, (descricoes, dominios, renomear) in variantes().items():
        salvo = aplicar(descricoes, dominios, renomear)
        acertos = {"interpretar": 0, "mostrar": 0, "composto": 0}
        totais = dict.fromkeys(acertos, 0)
        antes = len(client.usage)
        try:
            for pedido, esperado, tipo in PEDIDOS:
                if renomear:
                    esperado = {renomear if c == L else c for c in esperado}
                for _ in range(args.repeticoes):
                    obtido = escolha(client, pedido)
                    ok = set(obtido) == esperado
                    acertos[tipo] += ok
                    totais[tipo] += 1
                    detalhes.setdefault(pedido, {})[nome] = obtido
                    bruto.append({"variante": nome, "pedido": pedido, "esperado": sorted(esperado), "obtido": obtido, "ok": ok})
        finally:
            restaurar(salvo)
        tokens = sorted(u["tokens_entrada"] or 0 for u in client.usage[antes:])
        celulas = [f"{acertos[t]}/{totais[t]}" for t in acertos]
        total = f"{sum(acertos.values())}/{sum(totais.values())}"
        print(f"| {nome} | {' | '.join(celulas)} | {total} | {tokens[len(tokens) // 2] if tokens else '-'} |", flush=True)
    print("\n| Pedido | " + " | ".join(variantes()) + " |")
    print("| --- |" + " --- |" * len(variantes()))
    for pedido, por_variante in detalhes.items():
        print(f"| {pedido} | " + " | ".join(", ".join(por_variante.get(v, [])) or "nenhuma" for v in variantes()) + " |")
    destino = REPO / "experiments" / "s3_knowledge" / "resultados"
    destino.mkdir(parents=True, exist_ok=True)
    arquivo = destino / f"{time.strftime('%Y%m%d-%H%M%S')}-{client.model.replace(':', '_')}-selecao.json"
    arquivo.write_text(json.dumps({"modelo": client.model, "resultados": bruto}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nJSON bruto: {arquivo}")


if __name__ == "__main__":
    main()
