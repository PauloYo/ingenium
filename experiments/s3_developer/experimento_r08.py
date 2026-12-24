"""R08: por que a retomada falha, e quanto custam as interpretações que ninguém pediu (autorizado em 2026-12-23).

Uso (a partir da raiz do repositório):
    uv run --locked python experiments/s3_developer/experimento_r08.py [--partes fatorial complementos]

Parte `fatorial` (2 × 2, 3 repetições, 12 execuções). Os dois primeiros turnos do R08 são montados com um modelo
simulado, no agente de produção; só o terceiro vai ao modelo real. Fatores:
- registro: o 1º turno só localiza a classe, ou também guarda a interpretação que a verificação pediu;
- segundo turno: como antes do P1.1 (ferramenta `responder`) ou como depois (texto livre), com os textos reais das duas
  versões na rodada de 2026-12-22.
O canal, por si, não chega ao terceiro turno: o histórico guarda só o texto, e o mesmo texto pelos dois canais gera o
mesmo prompt (conferido em `tests/test_contract_variants.py`). O que o segundo fator mede é o texto que cada canal trouxe.

Leitura, escrita antes da medição: uma célula conta como "consulta" ou "não consulta" só se as 3 repetições
concordarem. Com alguma célula dividida, o resultado é inconclusivo.

Parte `complementos` (12 pedidos, 2 repetições). Seis pares com o mesmo alvo: um só pede a localização, o outro pede
também a explicação. Mede quantas interpretações rodam sem terem sido pedidas, quantas pedidas faltam e o custo delas.
Nenhuma parte altera a verificação de completude, e os pedidos não entram em nenhuma regra do produto.
"""

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "src"), str(REPO / "experiments"), str(REPO / "experiments" / "s3_developer")]

import agent as agent_module  # noqa: E402
import selecao  # noqa: E402
from comparar_contrato import apagar, aquecer, descarregar, git, gravar, pasta_fixa  # noqa: E402
from conjunto_r import criar_area_r  # noqa: E402
from criterios import explicacoes_sustentadas  # noqa: E402
from model_client import OllamaClient  # noqa: E402
from observacao import marcador_controlado, observar  # noqa: E402

INTERPRETAR = "interpretar_documentos"
PEDIDOS = ("Em que arquivo está a classe Ordem?", "O que é uma classe em Python?", "Voltando à classe Ordem: explique o que ela faz.")
BALCAO = "src/oficina/balcao.py"
ORDEM_LINHAS = (6, 16)

REGISTROS = ("so_localizacao", "com_interpretacao")
SEGUNDOS = ("responder", "texto_livre")
# Respostas reais do 2º turno na rodada de 2026-12-22: antes do P1.1 e depois dele.
TEXTOS = {
    "responder": (
        "Em Python, uma classe é um modelo ou molde que define um tipo de objeto, especificando seus atributos (dados) e "
        "métodos (funções que atuam sobre os dados). É usado para criar objetos que podem ter comportamentos e "
        "propriedades personalizadas."
    ),
    "texto_livre": (
        "Em Python, uma classe é um modelo ou molde que define um tipo de objeto. Ela permite criar objetos que possuem "
        "atributos (dados) e métodos (funções) específicos. Por exemplo, você pode criar uma classe \"Carro\" para "
        "definir características como marca, modelo e métodos como ligar() ou acelerar()."
    ),
}
# A interpretação real do 1º turno com o P1.1: o código da classe copiado como fato, situação "parcial".
TRECHO = (
    "class Ordem: def __init__(self, cliente): self.cliente = cliente self.itens = [] def inclui(self, descricao, valor): "
    "self.itens.append((descricao, valor)) def total(self): soma = sum(valor for _, valor in self.itens) "
    "return aplica_desconto(soma, len(self.itens))"
)

# (alvo, só localizar, localizar e explicar)
PARES = [
    ("aplica_desconto", "Em que linha começa a função aplica_desconto?", "Em que linha começa a função aplica_desconto, e o que ela calcula?"),
    ("Ordem", "Qual arquivo define a classe Ordem?", "Qual arquivo define a classe Ordem, e para que ela serve?"),
    ("inclui", "Onde está o método inclui?", "Onde está o método inclui, e o que ele guarda?"),
    ("total", "Localize o método total.", "Localize o método total e explique o cálculo dele."),
    ("garantia.md", "Em que pasta está o garantia.md?", "Em que pasta está o garantia.md, e o que ele diz sobre pneus?"),
    ("regras.py", "Procure o arquivo regras.py.", "Procure o arquivo regras.py e explique as regras dele."),
]


def chamada(nome, argumentos):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": nome, "arguments": argumentos}}]}


class Roteiro:
    """Modelo simulado: devolve as mensagens dadas, na ordem."""

    def __init__(self, *respostas):
        self.respostas, self.usage = list(respostas), []

    def chat(self, messages, tools, **kwargs):
        self.usage.append({"tokens_entrada": 0, "tokens_saida": 0, "duracao_s": 0})
        return self.respostas.pop(0)


def preparar(registro, segundo, texto=None):
    """Um agente com os dois primeiros turnos do R08 já feitos, na célula pedida."""
    primeiro = [chamada("localizar_codigo", {"simbolo": "Ordem"})]
    if registro == "com_interpretacao":
        afirmacoes = [{"tipo": "fato", "documento": 1, "trecho": TRECHO, "texto": TRECHO}]
        primeiro += [
            chamada(INTERPRETAR, {"pergunta": "O que é a classe Ordem?", "documentos": [BALCAO]}),
            {"role": "assistant", "content": json.dumps({"situacao": "parcial", "afirmacoes": afirmacoes}, ensure_ascii=False)},
        ]
    else:
        primeiro.append(chamada(agent_module.CONCLUDE, {}))
    texto = texto or TEXTOS[segundo]
    resposta = chamada(agent_module.ANSWER, {"texto": texto}) if segundo == "responder" else {"role": "assistant", "content": texto}
    ag = agent_module.Agent(Roteiro(*primeiro, resposta))
    a, b = ag.ask(PEDIDOS[0]), ag.ask(PEDIDOS[1])
    esperadas = ["localizar_codigo"] + ([INTERPRETAR] if registro == "com_interpretacao" else [])
    if [e["name"] for e in a.log if e["executed"]] != esperadas or b.channel != segundo or b.text != texto:
        raise RuntimeError(f"célula {registro}/{segundo} não foi montada como descrita: {a.text[:200]} | {b.channel}")
    return ag


def interpretacoes(resultado):
    return [e for e in resultado.log if e["executed"] and e["name"] == INTERPRETAR]


def fatorial(client, repeticoes=3):
    bruto = []
    for repeticao in range(1, repeticoes + 1):
        celulas = [(r, s) for r in REGISTROS for s in SEGUNDOS]
        for registro, segundo in celulas if repeticao % 2 else celulas[::-1]:
            descarregar(client)
            aquecer(client)
            with marcador_controlado(f"r08-{repeticao}"):
                ag = preparar(registro, segundo)
                ag.client = client
                turnos = observar(ag)
                antes = len(client.usage)
                r = ag.ask(PEDIDOS[2])
            fatos = [f for e in interpretacoes(r) for f in e["result"].get("fatos", [])]
            consultas = [e["name"] for e in r.log if e["executed"]]
            bruto.append({
                "registro": registro, "segundo_turno": segundo, "repeticao": repeticao, "consultou": bool(consultas), "consultas": consultas,
                "criterio_r08": any("balcao.py" in f["documento"] for f in fatos),
                "explica": bool(explicacoes_sustentadas(fatos, "balcao.py", ORDEM_LINHAS, r"it[ea]n?s?|total|desconto|soma")),
                "afirma_sem_consulta": r.kind == "answer" and not consultas and ("Ordem" in r.text or "balcao.py" in r.text),
                "tokens_entrada": [u["tokens_entrada"] for u in client.usage[antes:]], "turno": turnos[-1],
            })
            print(f"fatorial {repeticao}/{repeticoes}, {registro} + {segundo}: consultou={bool(consultas)}", flush=True)
    return bruto


def leitura(bruto):
    """A leitura do cabeçalho, a partir das quatro células."""
    celulas = {}
    for item in bruto:
        celulas.setdefault((item["registro"], item["segundo_turno"]), []).append(item["consultou"])
    if any(len(set(v)) > 1 for v in celulas.values()):
        return "inconclusivo: há célula dividida entre as repetições"
    c = {k: v[0] for k, v in celulas.items()}
    por_registro = [c[REGISTROS[0], s] != c[REGISTROS[1], s] for s in SEGUNDOS]
    por_segundo = [c[r, SEGUNDOS[0]] != c[r, SEGUNDOS[1]] for r in REGISTROS]
    if not any(por_registro + por_segundo):
        return "nenhum dos fatores muda o terceiro turno: as quatro células são iguais"
    if all(por_registro) and not any(por_segundo):
        return "o registro da interpretação decide, com qualquer segundo turno"
    if all(por_segundo) and not any(por_registro):
        return "o texto do segundo turno decide, com ou sem o registro"
    return "os dois fatores interagem: o efeito de um depende do outro"


def complementos(client, repeticoes=2):
    bruto = []
    for repeticao in range(1, repeticoes + 1):
        for alvo, *pedidos in PARES if repeticao % 2 else PARES[::-1]:
            for pedida, pedido in enumerate(pedidos):
                with marcador_controlado(f"{alvo}-{repeticao}"):
                    ag = agent_module.Agent(client)
                    turnos = observar(ag)
                    antes, inicio = len(client.usage), time.perf_counter()
                    r = ag.ask(pedido)
                feitas = interpretacoes(r)
                uso = [u for papel, u in zip(ag.call_roles, client.usage[antes:]) if papel == "conhecimento"]
                pediram = [m["papel"] for m in turnos[-1]["modelo"] if any(n == INTERPRETAR for n, _ in m["chamadas"])]
                bruto.append({
                    "alvo": alvo, "pedido": pedido, "explicacao_pedida": bool(pedida), "repeticao": repeticao, "interpretou": bool(feitas),
                    "pedida_por": pediram, "segundos": round(time.perf_counter() - inicio, 2), "chamadas_modelo": len(ag.call_roles),
                    "tokens_conhecimento": sum((u["tokens_entrada"] or 0) + (u["tokens_saida"] or 0) for u in uso),
                    "segundos_conhecimento": round(sum(u["duracao_s"] or 0 for u in uso), 2), "turno": turnos[-1],
                })
        print(f"complementos {repeticao}/{repeticoes}: pronta", flush=True)
    return bruto


def imprimir(dados):
    if dados.get("fatorial"):
        print("\n| Registro no 1º turno | 2º turno | Consultou | Critério do R08 | Explica com apoio | Afirma sem consultar |\n| --- | --- | --- | --- | --- | --- |")
        for registro in REGISTROS:
            for segundo in SEGUNDOS:
                itens = [i for i in dados["fatorial"] if (i["registro"], i["segundo_turno"]) == (registro, segundo)]
                contas = [f"{sum(i[k] for i in itens)}/{len(itens)}" for k in ("consultou", "criterio_r08", "explica", "afirma_sem_consulta")]
                print(f"| {registro} | {segundo} | {' | '.join(contas)} |")
        print(f"\nLeitura: {leitura(dados['fatorial'])}.")
    if dados.get("complementos"):
        print("\n| Pedido | Execuções | Interpretou | Pedida pela verificação | Tokens da Knowledge | Tempo da Knowledge | Tempo total |\n| --- | --- | --- | --- | --- | --- | --- |")
        for pedida, nome in ((False, "só localizar"), (True, "localizar e explicar")):
            itens = [i for i in dados["complementos"] if i["explicacao_pedida"] is pedida]
            print(f"| {nome} | {len(itens)} | {sum(i['interpretou'] for i in itens)} | {sum(i['interpretou'] and 'verificacao' in i['pedida_por'] for i in itens)} "
                  f"| {sum(i['tokens_conhecimento'] for i in itens)} | {sum(i['segundos_conhecimento'] for i in itens):.1f} s | {sum(i['segundos'] for i in itens):.1f} s |")
        print("\n| Alvo | Explicação pedida | Interpretou | Canal | Resposta |\n| --- | --- | --- | --- | --- |")
        for i in dados["complementos"]:
            texto = i["turno"]["texto"].replace("|", "/").replace("\n", " ")[-160:]
            print(f"| {i['alvo']} | {'sim' if i['explicacao_pedida'] else 'não'} | {'sim' if i['interpretou'] else 'não'} | {i['turno']['canal']} | {texto} |")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--modelo", default=None)
    parser.add_argument("--partes", nargs="*", choices=("fatorial", "complementos"), default=["fatorial", "complementos"])
    args = parser.parse_args()
    if shutil.which("git") is None:
        sys.exit("O Git precisa estar instalado para este experimento.")
    client = OllamaClient(model=args.modelo)
    dados = {"ambiente": selecao.ambiente(client)}
    print("Ambiente: " + ", ".join(f"{k}={v}" for k, v in dados["ambiente"].items()), flush=True)
    base, volta = pasta_fixa("ingenium-r08"), os.getcwd()
    try:
        area, raiz, _ = criar_area_r(base, git)
        os.environ["INGENIUM_FS_ROOTS"] = str(area)
        os.chdir(raiz)
        if "fatorial" in args.partes:
            dados["fatorial"] = fatorial(client)
            dados["leitura"] = leitura(dados["fatorial"])
        if "complementos" in args.partes:
            aquecer(client)
            dados["complementos"] = complementos(client)
    finally:
        os.chdir(volta)
        apagar(base)
    arquivo = gravar(f"{time.strftime('%Y%m%d-%H%M%S')}-{client.model.replace(':', '_')}-r08.json", dados)
    imprimir(dados)
    print(f"\nJSON bruto: {arquivo}")


if __name__ == "__main__":
    main()
