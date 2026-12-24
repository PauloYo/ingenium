"""P1.6: variantes das descrições de `responder` e `pedir_esclarecimento`, só para experimento. Nada muda em `src/`.

- "atual": o contrato de produção.
- "resp": só a descrição de `responder` muda.
- "escl": só a descrição de `pedir_esclarecimento` muda.
- "ambas": as duas mudam.

As instruções gerais, as 11 capacidades e os parâmetros são os mesmos em todas. Os textos foram aprovados em 2026-12-23,
antes de qualquer medição, e um teste guarda o hash: se nenhuma variante passar, o contrato atual fica e o experimento
é registrado, sem novos ajustes de texto.

Uso: rodar uma suíte existente com uma variante, sem alterar a suíte:
    uv run --locked python experiments/s3_developer/variantes_contrato.py escl experiments/s3_developer/validar.py --repeticoes 3
Os conjuntos G e H são recusados aqui.
"""

import copy
import runpy
import sys
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

import agent as agent_module  # noqa: E402

RESPONDER = (
    "Use para explicar um conceito de conhecimento geral ou para dizer que o pedido está fora do que o Ingenium faz. "
    "Não cite valores medidos nem números deste computador."
)
ESCLARECER = (
    "Use quando o pedido e a conversa deixam em aberto qual consulta fazer ou qual é o alvo dela. "
    "Faz uma pergunta curta à pessoa em vez de consultar."
)
VARIANTES = {
    "atual": {},
    "resp": {agent_module.ANSWER: RESPONDER},
    "escl": {agent_module.CLARIFY: ESCLARECER},
    "ambas": {agent_module.ANSWER: RESPONDER, agent_module.CLARIFY: ESCLARECER},
}
NOMES = tuple(VARIANTES)
CONGELADOS = {"g", "h"}


def ferramentas(nome, producao=agent_module._tools):
    """As ferramentas do orquestrador com as descrições da variante."""
    tools = copy.deepcopy(producao())
    for tool in tools:
        funcao = tool["function"]
        funcao["description"] = VARIANTES[nome].get(funcao["name"], funcao["description"])
    return tools


def texto_alterado(nome):
    """Quantos caracteres de descrição a variante reescreve: o desempate fica com a que muda menos."""
    return sum(len(texto) for texto in VARIANTES[nome].values())


@contextmanager
def aplicada(nome):
    original = agent_module._tools
    agent_module._tools = lambda: ferramentas(nome, original)
    try:
        yield
    finally:
        agent_module._tools = original


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in NOMES:
        sys.exit(f"Uso: variantes_contrato.py {{{'|'.join(NOMES)}}} SCRIPT [argumentos do script]")
    variante, script, resto = sys.argv[1], sys.argv[2], sys.argv[3:]
    conjuntos = {b for a, b in zip(resto, resto[1:]) if a == "--conjunto"} | {a.split("=", 1)[1] for a in resto if a.startswith("--conjunto=")}
    if conjuntos & CONGELADOS:
        sys.exit("Os conjuntos G e H estão congelados e não podem ser usados para escolher contratos.")
    print(f"Variante do contrato: {variante}\n", flush=True)
    sys.argv = [script, *resto]
    with aplicada(variante):
        runpy.run_path(script, run_name="__main__")


if __name__ == "__main__":
    main()
