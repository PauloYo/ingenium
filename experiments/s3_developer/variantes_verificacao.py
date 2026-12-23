"""Bloco C (2026-12-23): uma frase alternativa na verificação de completude, só para experimento. Nada muda em `src/`.

- "atual": a frase de produção, que só aponta uma falta ("Nenhuma delas leu nem interpretou o conteúdo de arquivos.").
- "nova": quando tudo o que rodou só localizou (marca `locates` do registro), diz também que a localização já foi dada.

Hipótese: a frase atual leva a verificação a pedir leituras que ninguém pediu. O texto foi aprovado antes da medição e um
teste guarda o hash. Há uma única comparação (`comparar_verificacao.py`): sem benefício suficiente, a frase atual fica e
a limitação é registrada para o Nexus, sem outro texto.

Uso: rodar uma suíte existente com uma das frases, sem alterar a suíte:
    uv run --locked python experiments/s3_developer/variantes_verificacao.py nova experiments/s3_developer/validar.py --repeticoes 3
Os conjuntos G e H são recusados aqui.
"""

import runpy
import sys
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

import agent as agent_module  # noqa: E402

FRASE_NOVA = (
    " Elas já informaram a localização. O conteúdo não foi lido: isso só falta se o pedido também quer saber o que ele "
    "diz ou faz."
)
NOMES = ("atual", "nova")
CONGELADOS = {"g", "h"}


@contextmanager
def aplicada(nome):
    if nome not in NOMES:
        raise ValueError(f"frase desconhecida: {nome}")
    original = agent_module.Agent._content_note

    def nota(ran, request):
        texto = original(ran, request)
        so_localizou = all(agent_module.CAPABILITIES.get(e["name"], {}).get("locates") for e in ran)
        return FRASE_NOVA if texto and so_localizou else texto

    if nome == "nova":
        agent_module.Agent._content_note = staticmethod(nota)
    try:
        yield
    finally:
        agent_module.Agent._content_note = staticmethod(original)


def executar(nomes, aplicar, rotulo):
    """Roda uma suíte existente com a variante da linha de comando: SCRIPT.py VARIANTE SUITE [argumentos]."""
    if len(sys.argv) < 3 or sys.argv[1] not in nomes:
        sys.exit(f"Uso: {Path(sys.argv[0]).name} {{{'|'.join(nomes)}}} SCRIPT [argumentos do script]")
    nome, script, resto = sys.argv[1], sys.argv[2], sys.argv[3:]
    conjuntos = {b for a, b in zip(resto, resto[1:]) if a == "--conjunto"} | {a.split("=", 1)[1] for a in resto if a.startswith("--conjunto=")}
    if conjuntos & CONGELADOS:
        sys.exit("Os conjuntos G e H estão congelados e não fazem parte desta rodada.")
    print(f"{rotulo}: {nome}\n", flush=True)
    sys.argv = [script, *resto]
    with aplicar(nome):
        runpy.run_path(script, run_name="__main__")


def main():
    executar(NOMES, aplicada, "Frase da verificação")


if __name__ == "__main__":
    main()
