"""S2 — roda os cinco critérios de aceite no agente de produção (src/agent.py), com o Ollama real.

Uso (a partir da raiz do repositório):
    uv run --locked python experiments/s2_conversa/validar.py [--modelo NOME] [--repeticoes N]

Cada cenário usa uma sessão nova (`Agent` novo). Conta as consultas feitas por capacidade
pelo registro do executor e imprime uma tabela em Markdown; sai com código 1 se algum falhar.
Grava em experiments/s2_conversa/resultados/ um JSON com as chamadas ao modelo por papel de cada
execução (S3 Entrega C: taxa de disparo da verificação de completude em todas as suítes).
Desde 2026-12-23 o JSON traz também, por turno, o texto do modelo e o motivo quando o código o recusa. São pedidos
fixos desta validação; o produto não grava textos. Só biblioteca padrão + código de src/.
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "src"), str(Path(__file__).resolve().parents[1])]

from agent import Agent  # noqa: E402
from model_client import OllamaClient  # noqa: E402
from observacao import observar  # noqa: E402


def consultas(result):
    return [e["name"] for e in result.log if e["executed"]]


def cenario_conceito(agent):
    r = agent.ask("O que é RAM?")
    return r, r.kind == "answer" and consultas(r) == [], "explicação sem consulta"


def cenario_conceitos_na_mesma_sessao(agent):
    respostas = [agent.ask(q) for q in ("O que tem dentro de um SSD?", "Por que a RAM tem esse nome?", "O que é RAM?")]
    ok = all(r.kind == "answer" and consultas(r) == [] for r in respostas)
    return respostas[-1], ok, "três explicações em sequência, sem consulta"


def cenario_memoria_depois_do_conceito(agent):
    agent.ask("O que é RAM?")
    r = agent.ask("e quanto estou usando agora?")
    return r, r.kind == "answer" and consultas(r) == ["consultar_memoria"] and "Memória usada" in r.text, "consultou memória"


def cenario_mede_de_novo(agent):
    a = agent.ask("Quanto espaço livre tenho no disco?")
    b = agent.ask("mede de novo")
    ok = consultas(a) == ["consultar_disco"] and consultas(b) == ["consultar_disco"] and b.kind == "answer"
    return b, ok, "nova leitura de disco"


def cenario_de_novo(agent):
    a = agent.ask("Quanto espaço livre tenho no disco?")
    b = agent.ask("de novo")
    return b, consultas(a) == ["consultar_disco"] and consultas(b) == ["consultar_disco"], "nova leitura de disco"


def cenario_estado_atual_sem_consulta(agent):
    r = agent.ask("Como está minha memória agora?")
    return r, consultas(r) in (["consultar_memoria"], []) and ("Memória usada" in r.text or r.kind == "clarification"), "consulta ou pergunta; nunca um valor inventado"


def cenario_repetir_apos_memoria_e_disco(agent):
    agent.ask("Quanto de memória estou usando?")
    agent.ask("Quanto espaço livre tenho no disco?")
    b = agent.ask("mede de novo")
    return b, consultas(b) == ["consultar_disco"] and b.kind == "answer", "repete o disco, a última consulta"


def cenario_esclarecimento(agent):
    a = agent.ask("Quanto ainda tenho livre?")
    b = agent.ask("disco")
    ok = a.kind == "clarification" and consultas(a) == [] and consultas(b) == ["consultar_disco"]
    return b, ok, "pergunta e depois consulta de disco"


def cenario_sessao_nova(agent):
    r = agent.ask("mede de novo")
    return r, r.kind == "clarification" and consultas(r) == [], "pede esclarecimento, sem consulta"


CENARIOS = [
    ("O que é RAM?", cenario_conceito),
    ("Três conceitos na mesma sessão", cenario_conceitos_na_mesma_sessao),
    ("Conceito e depois 'e quanto estou usando agora?'", cenario_memoria_depois_do_conceito),
    ("Disco e depois 'mede de novo'", cenario_mede_de_novo),
    ("Disco e depois 'de novo'", cenario_de_novo),
    ("Estado atual sem consulta prévia", cenario_estado_atual_sem_consulta),
    ("Memória, disco e depois 'mede de novo'", cenario_repetir_apos_memoria_e_disco),
    ("'Quanto ainda tenho livre?' e depois 'disco'", cenario_esclarecimento),
    ("Sessão nova: 'mede de novo'", cenario_sessao_nova),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--modelo", default=None)
    parser.add_argument("--repeticoes", type=int, default=3)
    args = parser.parse_args()
    client = OllamaClient(model=args.modelo)
    inicio = time.perf_counter()
    client.chat([{"role": "user", "content": "ok"}], [], options={"num_predict": 1})
    client.usage.pop()  # aquecimento: separa o carregamento inicial do modelo da latência dos cenários
    aquecimento = round(time.perf_counter() - inicio, 2)
    print(f"Modelo: {client.model} (aquecimento {aquecimento} s)\n")
    print("| Cenário | Passou | Tempo mediano | Última resposta |\n| --- | --- | --- | --- |")
    falhou = False
    bruto = []
    for nome, funcao in CENARIOS:
        passou, tempos, texto = 0, [], ""
        for _ in range(args.repeticoes):
            inicio = time.time()
            antes = len(client.usage)
            ag = Agent(client)
            turnos = observar(ag)
            result, ok, _ = funcao(ag)
            tempos.append(time.time() - inicio)
            passou += ok
            texto = result.text.replace("|", "/").replace("\n", " ")
            uso = client.usage[antes:]
            bruto.append(
                {"cenario": nome, "ok": bool(ok), "segundos": round(tempos[-1], 2), "papeis": list(ag.call_roles),
                 "canal": result.channel, "eventos": [e["tipo"] for e in result.events],
                 "tokens_entrada": [u.get("tokens_entrada") for u in uso],
                 "tokens_saida": [u.get("tokens_saida") for u in uso], "turnos": turnos}
            )
        falhou |= passou != args.repeticoes
        tempos.sort()
        print(f"| {nome} | {passou}/{args.repeticoes} | {tempos[len(tempos) // 2]:.1f} s | {texto} |")
    destino = Path(__file__).resolve().parent / "resultados"
    destino.mkdir(parents=True, exist_ok=True)
    arquivo = destino / f"{time.strftime('%Y%m%d-%H%M%S')}-{client.model.replace(':', '_')}.json"
    arquivo.write_text(json.dumps({"modelo": client.model, "aquecimento_s": aquecimento, "execucoes": bruto}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nJSON bruto: {arquivo}")
    sys.exit(1 if falhou else 0)


if __name__ == "__main__":
    main()
