"""O que o histórico do orquestrador guarda de uma interpretação: três formatos, só para experimento (2026-12-23).

`neutro` foi adotado no produto em 2026-12-23, depois da medição no commit `4ebb42d`. Os outros continuam aqui só para
reproduzir a comparação. Todos guardam referências (documentos, linhas enviadas e pergunta); nenhum guarda conteúdo,
trecho, explicação ou inferência. Nenhum tem frase nova.

| Formato         | Interpretação pedida pela pessoa          | Pedida só pela verificação       |
| --------------- | ----------------------------------------- | -------------------------------- |
| `atual`         | referências + "não guardado; consulte..."  | fora do histórico                |
| `neutro`        | referências                               | fora do histórico                |
| `neutro_total`  | referências                               | referências, na mesma forma      |
| `anterior`      | referências + situação dita pelo modelo    | fora do histórico                |

`atual` é o que o produto fazia até `4ebb42d` e servia só de controle. A situação de `anterior` ("encontrado", "parcial") é uma avaliação do modelo
que ninguém verificou: é o ponto fraco desse formato. O rastro e o que a próxima interpretação recebe não mudam.

Uso: rodar uma suíte existente com um dos formatos, sem alterar a suíte nem adotar o formato:
    uv run --locked python experiments/s3_developer/formatos_historico.py neutro experiments/s3_developer/validar.py --repeticoes 3
Os conjuntos G e H são recusados aqui.
"""

import sys
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [p for p in (str(REPO / "src"), str(REPO / "experiments" / "s3_developer")) if p not in sys.path]

import agent as agent_module  # noqa: E402
import knowledge  # noqa: E402
from variantes_verificacao import executar  # noqa: E402

INTERPRETAR = "interpretar_documentos"
NAO_GUARDADO = "não guardado; consulte de novo para responder sobre ele"
CANDIDATOS = ("neutro", "neutro_total", "anterior")
NOMES = ("atual", *CANDIDATOS)


@contextmanager
def aplicada(nome):
    if nome not in NOMES:
        raise ValueError(f"formato desconhecido: {nome}")
    capacidade = agent_module.CAPABILITIES[INTERPRETAR]
    originais, fora = {k: capacidade[k] for k in ("summarize", "render")}, agent_module._outside_history

    def resumir(resultado):
        extra = {"atual": {"conteudo": NAO_GUARDADO}, "anterior": {"situacao": resultado["situacao"]}}
        return {**knowledge.summarize(resultado), **extra.get(nome, {})}

    def mostrar(resultado):
        texto = knowledge.render(resultado)
        if "fatos" in resultado:  # a resposta que a pessoa vê não muda
            return texto
        if nome == "anterior":
            return texto.removesuffix(").") + f"; situação: {resultado['situacao']})."
        return f"{texto} Conteúdo {resultado['conteudo']}." if nome == "atual" else texto

    capacidade.update(summarize=resumir, render=mostrar)
    if nome == "neutro_total":
        agent_module._outside_history = lambda entry: False
    try:
        yield
    finally:
        capacidade.update(originais)
        agent_module._outside_history = fora


if __name__ == "__main__":
    executar(NOMES, aplicada, "Formato do histórico")
