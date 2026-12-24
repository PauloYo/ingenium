"""P1.3: as três variantes de contrato dos modos da Knowledge, só para experimento. Nada aqui muda `src/`.

- "atual": o registro de produção, sem mudança.
- "desc": a mesma capacidade e os mesmos parâmetros, com a descrição reorganizada: os três modos no início, cada
  parâmetro ligado ao seu modo e nenhuma frase negativa (na rodada 4 da Entrega B, elas pioraram a seleção).
- "split": `interpretar_alteracoes` separada (12 capacidades). `interpretar_documentos` só perde o modo `alteracoes`;
  o resto do texto é o de produção, para que a diferença medida venha da separação.

As três executam a mesma função (`knowledge.interpret`), com as mesmas políticas de acesso, grounding e limites. Os
textos foram escritos antes de qualquer medição. Se um deles for ajustado depois, só o conjunto D pode ser usado.

Uso: rodar uma suíte de validação existente com uma variante, sem alterar a suíte:
    uv run --locked python experiments/s3_developer/variantes_knowledge.py desc experiments/s3_developer/validar.py --repeticoes 3
O conjunto G é recusado aqui: ele não pode ser usado para calibrar nem escolher contratos.
"""

import copy
import itertools
import runpy
import sys
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "src") not in sys.path:
    sys.path.insert(0, str(REPO / "src"))

import capabilities  # noqa: E402
import knowledge  # noqa: E402
from agent import Agent  # noqa: E402

DOCUMENTOS, ALTERACOES = "interpretar_documentos", "interpretar_alteracoes"
NOMES = ("atual", "desc", "split")
_MAX = knowledge.MAX_DOCUMENTS
_ordem = itertools.count(1)


def _desc():
    cap = copy.copy(capabilities.CAPABILITIES[DOCUMENTOS])
    props = cap["parameters"]["properties"]
    cap["description"] = (
        f"Explica, resume, analisa ou compara conteúdo, com até {_MAX} fontes, em três modos. "
        "alteracoes: o que mudou nos arquivos locais desde o último commit. "
        "simbolo: o que uma função, classe ou método faz, pelo nome. "
        "documentos: o que está escrito em textos, Markdown ou código (propósito, decisões, objetivos, pendências, motivos). "
        "Preencha o parâmetro do modo que atende o pedido."
    )
    cap["parameters"] = {
        "type": "object",
        "properties": {
            "alteracoes": {**props["alteracoes"], "description": "Modo alteracoes: arquivos cujas mudanças locais explicar; [\"*\"] para todas."},
            "simbolo": {**props["simbolo"], "description": "Modo simbolo: nome da função, classe ou método; o Ingenium encontra o arquivo."},
            "documentos": {
                **props["documentos"],
                "description": f"Modo documentos: nomes ou caminhos (até {_MAX}), como a pessoa disse ou como apareceram na conversa.",
            },
            "pergunta": props["pergunta"],
        },
        "required": ["pergunta"],
    }
    return {DOCUMENTOS: cap}


def _followup(result):
    # a memória de acompanhamento é por capacidade; a ordem permite achar a interpretação mais recente entre as duas
    data = knowledge.followup(result)
    return {**data, "ordem": next(_ordem)} if isinstance(data, dict) else data


def _mais_recente(memoria):
    found = [m for m in ((memoria or {}).get(n) for n in (DOCUMENTOS, ALTERACOES)) if isinstance(m, dict)]
    return {DOCUMENTOS: max(found, key=lambda m: m.get("ordem", 0))} if found else {}


def _interpretar_documentos(documentos=None, pergunta="", modelo=None, memoria=None, simbolo=None):
    return knowledge.interpret(documentos, pergunta, modelo, _mais_recente(memoria), simbolo)


def _interpretar_alteracoes(pergunta="", arquivos=None, modelo=None, memoria=None):
    return knowledge.interpret(None, pergunta, modelo, _mais_recente(memoria), None, arquivos or ["*"])


def _split():
    base = capabilities.CAPABILITIES[DOCUMENTOS]
    props = base["parameters"]["properties"]
    documentos = {
        **base,
        "description": base["description"].replace(
            "Também explica uma função ou classe (simbolo) e as alterações locais ainda não commitadas (alteracoes).",
            "Também explica uma função ou classe (simbolo).",
        ),
        "parameters": {**base["parameters"], "properties": {k: v for k, v in props.items() if k != "alteracoes"}},
        "grounded": ("documentos", "simbolo"),
        "function": _interpretar_documentos,
        "followup": _followup,
    }
    alteracoes = {
        **base,
        "description": (
            "Explica ou resume o que mudou nos arquivos locais desde o último commit (o diff das alterações ainda não "
            "commitadas). Use quando a pessoa pergunta o que mudou, o que foi alterado ou qual é o efeito das mudanças."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "arquivos": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": f"Opcional: arquivos cujas alterações explicar (até {_MAX}); sem arquivos, todas as alterações.",
                },
                "pergunta": props["pergunta"],
            },
            "required": ["pergunta"],
        },
        "validate": lambda a: knowledge.check_request({"pergunta": a.get("pergunta", ""), "alteracoes": a.get("arquivos") or ["*"]}),
        "grounded": ("arquivos",),
        "function": _interpretar_alteracoes,
        "followup": _followup,
    }
    return {DOCUMENTOS: documentos, ALTERACOES: alteracoes}


def registro(nome):
    """O registro completo da variante, na forma usada pelo agente e pelo executor."""
    mudancas = {"atual": dict, "desc": _desc, "split": _split}[nome]()
    return {**capabilities.CAPABILITIES, **mudancas}


@contextmanager
def aplicada(nome):
    """Troca o registro no próprio dict (agente, executor e rastro usam o mesmo objeto) e restaura no fim."""
    salvo, novo = dict(capabilities.CAPABILITIES), registro(nome)
    capabilities.CAPABILITIES.clear()
    capabilities.CAPABILITIES.update(novo)
    try:
        yield
    finally:
        capabilities.CAPABILITIES.clear()
        capabilities.CAPABILITIES.update(salvo)


def canonica(nome, argumentos):
    """Chamada na forma comum às variantes: `interpretar_alteracoes(arquivos)` é o modo `alteracoes` da Knowledge."""
    argumentos = dict(argumentos) if isinstance(argumentos, dict) else {}
    if nome == ALTERACOES:
        return DOCUMENTOS, {"alteracoes": argumentos.get("arquivos") or ["*"], "pergunta": argumentos.get("pergunta")}
    return nome, argumentos


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in NOMES:
        sys.exit(f"Uso: variantes_knowledge.py {{{'|'.join(NOMES)}}} SCRIPT [argumentos do script]")
    variante, script, resto = sys.argv[1], sys.argv[2], sys.argv[3:]
    conjuntos = [b for a, b in zip(resto, resto[1:]) if a == "--conjunto"] + [a.split("=", 1)[1] for a in resto if a.startswith("--conjunto=")]
    if "g" in conjuntos:
        sys.exit("O conjunto G está congelado e não pode ser usado para calibrar nem escolher contratos.")
    original = Agent.ask

    def ask(self, request):
        # Os critérios das suítes procuram a Knowledge por um nome só. A troca vem depois do pedido: histórico,
        # memória e `rastro` já foram montados com o nome real.
        result = original(self, request)
        for entry in result.log:
            if entry["name"] == ALTERACOES:
                entry["name"], entry["arguments"] = canonica(ALTERACOES, entry["arguments"])
        return result

    print(f"Variante da Knowledge: {variante}\n", flush=True)
    sys.argv = [script, *resto]
    with aplicada(variante):
        Agent.ask = ask
        try:
            runpy.run_path(script, run_name="__main__")
        finally:
            Agent.ask = original


if __name__ == "__main__":
    main()
