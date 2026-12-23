"""P1.7 e P1.3, conferidos sem o modelo: pontuação de argumentos, casos e variantes dos modos da Knowledge.

- Todo caso é possível de atender nas três variantes, e os erros conhecidos (C12, C20, H03) são reprovados na medida certa.
- As variantes só existem no experimento: o registro de produção volta intacto.
- Os casos D e N estão congelados e não repetem pedidos dos conjuntos A, B, C, H e G. O conjunto G não roda com variante.
"""

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

EXPERIMENTS = Path(__file__).resolve().parents[1] / "experiments"
sys.path[:0] = [str(EXPERIMENTS), str(EXPERIMENTS / "s3_developer")]

import casos_modos  # noqa: E402
import comparar_modos  # noqa: E402
import variantes_knowledge as variantes  # noqa: E402
from agent import CONCLUDE, Agent  # noqa: E402
from capabilities import CAPABILITIES  # noqa: E402
from pontuacao import pontuar  # noqa: E402
from test_agent import call, tool_message  # noqa: E402
from test_knowledge import Client, interpretation  # noqa: E402

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="exige o Git")
I, S = "interpretar_documentos", "interpretar_alteracoes"
ALL_CASES = [(name, case) for name, group in casos_modos.CONJUNTOS.items() for case in group["casos"]]


@pytest.fixture(scope="module")
def projects(tmp_path_factory):
    base = tmp_path_factory.mktemp("modos").resolve()
    return base, {name: comparar_modos.criar_projeto(base, group) for name, group in casos_modos.CONJUNTOS.items()}


@pytest.fixture
def enter(projects, monkeypatch):
    base, roots = projects
    monkeypatch.setenv("INGENIUM_FS_ROOTS", str(base))
    return lambda name: monkeypatch.chdir(roots[name])


def ideal_calls(alternative, variant):
    """As chamadas de uma alternativa aceita, escritas no contrato da variante."""
    calls = []
    for name, rule in alternative.items():
        if rule.get("opcional"):
            continue
        arguments = {}
        for key, value in rule.get("exige", {}).items():
            if isinstance(value, tuple):
                value = value[0]
            elif callable(value):
                value = next(v for v in ("estado", "branch", *SYMBOLS) if value(v))
            arguments[key] = value
        if name == I:
            changes = arguments.pop("alteracoes", None)
            if changes and variant == "split":
                calls.append((S, {"pergunta": "x", **({} if changes == ["*"] else {"arquivos": changes})}))
            elif changes:
                arguments["alteracoes"] = changes
            if arguments:
                calls.append((I, {"pergunta": "x", **arguments}))
        else:
            calls.append((name, arguments))
    return calls


SYMBOLS = ("conta_ativas", "Barraca", "total_do_dia", "estima_duracao", "Reserva", "risco_de_chuva", "dificuldade", "vagas_restantes", "Rota",
           "check_file", "Executor")


@needs_git
@pytest.mark.parametrize("variant", variantes.NOMES)
def test_every_accepted_alternative_is_complete_in_every_variant(enter, variant):
    with variantes.aplicada(variant):
        for name, (ident, _, turns, request, accepted) in ALL_CASES:
            enter(name)
            history = comparar_modos.historico(turns)
            for alternative in accepted:
                notes = pontuar(ideal_calls(alternative, variant), accepted, request, history)
                assert notes["completa"], (variant, ident, notes)


@needs_git
@pytest.mark.parametrize(
    "ident, calls, expected",
    [
        # C12 e H02: a capacidade certa no modo errado
        ("N01", [(I, {"pergunta": "x", "documentos": ["src/trilhas/rotas.py"]})], "selecao"),
        # H03: "*" como documento não existe; C20: símbolo usado como arquivo
        ("N13", [(I, {"pergunta": "x", "documentos": ["*"]})], "selecao"),
        ("N12", [(I, {"pergunta": "x", "documentos": ["estima_duracao"]})], "selecao"),
        # modo certo, valor errado: todas as alterações quando a pessoa citou um arquivo, ou outro arquivo
        ("N02", [(I, {"pergunta": "x", "alteracoes": ["*"]})], "modo"),
        ("N02", [(I, {"pergunta": "x", "alteracoes": ["src/trilhas/rotas.py"]})], "modo"),
        # modo a mais
        ("N19", [(I, {"pergunta": "x", "documentos": ["GUIA.md"], "alteracoes": ["GUIA.md"]})], "selecao"),
        # argumento a mais ou a menos fora da Knowledge
        ("N25", [("consultar_git", {"consulta": "estado", "arquivo": "GUIA.md"})], "modo"),
        ("N27", [("consultar_git", {"consulta": "commits"})], "modo"),
        # outra capacidade
        ("N01", [("ler_arquivo", {"caminho": "src/trilhas/rotas.py"})], None),
        ("N31", [("consultar_git", {"consulta": "alteracoes"})], None),
        ("N01", [], None),
    ],
)
def test_known_mistakes_stop_at_the_right_measure(enter, ident, calls, expected):
    enter("N")
    _, _, turns, request, accepted = next(case for case in casos_modos.CONJUNTO_N["casos"] if case[0] == ident)
    notes = pontuar(calls, accepted, request, comparar_modos.historico(turns))
    reached = [m for m in ("selecao", "modo", "argumentos") if notes[m]]
    assert (reached[-1] if reached else None) == expected and not notes["completa"]


@needs_git
def test_a_right_call_the_agent_would_refuse_is_not_complete(enter):
    enter("N")
    case = lambda i: next(c for c in casos_modos.CONJUNTO_N["casos"] if c[0] == i)  # noqa: E731
    # nome que a pessoa não disse: grounding
    notes = pontuar([(I, {"pergunta": "x", "simbolo": "Reserva"})], case("N13")[4], "Descreva essa classe.")
    assert notes["argumentos"] and not notes["viavel"] and notes["motivo_inviavel"] == "grounding" and not notes["completa"]
    # duas chamadas à Knowledge onde o limite é uma por pedido (no split, são duas capacidades)
    two = [(I, {"pergunta": "x", "documentos": ["docs/SEGURANCA.md"]}), (I, {"pergunta": "x", "alteracoes": ["GUIA.md"]})]
    notes = pontuar(two, case("N34")[4], case("N34")[3])
    assert notes["argumentos"] and notes["motivo_inviavel"] == "limite por pedido"
    # esquema: `alteracoes` não existe em interpretar_documentos no split
    with variantes.aplicada("split"):
        notes = pontuar([(I, {"pergunta": "x", "alteracoes": ["GUIA.md"]})], case("N02")[4], case("N02")[3])
        assert not notes["viavel"] and "não previstos" in notes["motivo_inviavel"]


# ---------- Casos ----------

def test_cases_are_frozen():
    text = Path(casos_modos.__file__).read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert digest == "c66661de95dc59dff43a8d028a24b9242993d37cf8da44584b3eba022b113934", "Os casos D e N foram congelados antes da medição: um caso novo entra em outro conjunto, com data."


def test_requests_do_not_repeat_other_sets():
    def normal(text):
        return re.sub(r"\W+", " ", text.lower()).strip()

    others = "\n".join(
        normal((EXPERIMENTS / folder).read_text(encoding="utf-8"))
        for folder in ("s3_developer/validar.py", "s3_developer/conjunto_g.py", "s3_filesystem/validar.py", "s3_knowledge/validar.py")
    )
    requests = [case[3] for _, case in ALL_CASES]
    assert len(set(map(normal, requests))) == len(requests)
    for request in requests:
        assert normal(request) not in others, request
    new = "".join(map(json.dumps, (casos_modos.CONJUNTO_D["arquivos"], casos_modos.CONJUNTO_N["arquivos"])))
    for symbol in ("valida", "Conta", "deposita", "Executor", "dias_de_atraso", "Emprestimo", "calcula_multa"):
        assert not re.search(rf"\b{symbol}\b", new), symbol


def test_regression_cases_keep_the_historical_requests():
    groups = comparar_modos.casos_de_regressao()
    assert [case[3] for case in groups["B"]] == [p for p, _, _ in comparar_modos.selecao._b.PEDIDOS]
    assert [case[3] for case in groups["C"]] == [p for p, _, _ in comparar_modos.selecao.PEDIDOS_C]
    assert set(comparar_modos.KNOWLEDGE_C) <= {case[3] for case in groups["C"]}


# ---------- Variantes ----------

def test_variants_do_not_change_production():
    before = dict(CAPABILITIES)
    for name in variantes.NOMES:
        with variantes.aplicada(name):
            assert (S in CAPABILITIES) == (name == "split")
            changed = {n for n in before if CAPABILITIES[n] is not before[n]}
            assert changed == (set() if name == "atual" else {I})
        assert CAPABILITIES == before
    with pytest.raises(ZeroDivisionError), variantes.aplicada("split"):
        1 / 0
    assert CAPABILITIES == before


def test_desc_keeps_the_contract_and_has_no_negative_phrase():
    new, old = variantes.registro("desc")[I], CAPABILITIES[I]
    assert set(new["parameters"]["properties"]) == set(old["parameters"]["properties"]) and new["parameters"]["required"] == ["pergunta"]
    assert {k: v for k, v in new.items() if k not in ("description", "parameters")} == {
        k: v for k, v in old.items() if k not in ("description", "parameters")
    }
    texts = new["description"] + " ".join(p["description"] for p in new["parameters"]["properties"].values())
    assert not re.search(r"\b(não|nunca|sem|exceto)\b", texts, re.I)


def test_split_moves_only_the_changes_mode():
    split = variantes.registro("split")
    assert "alteracoes" not in json.dumps(split[I]["parameters"]) + split[I]["description"]
    assert set(split[I]["parameters"]["properties"]) == {"documentos", "pergunta", "simbolo"}
    for key in ("read_only", "reads_content", "services", "max_per_request", "domain"):
        assert split[S][key] == split[I][key] == CAPABILITIES[I][key]
    assert split[S]["grounded"] == ("arquivos",)


@needs_git
def test_split_answers_from_the_diff_and_keeps_the_followup(enter):
    enter("N")
    with variantes.aplicada("split"):
        client = Client(
            tool_message(call(S, {"arquivos": ["GUIA.md"], "pergunta": "O que mudou?"})),
            interpretation("encontrado", ("fato", 1, "Leve lanterna.", "O mapa saiu da lista.")),
            tool_message(call(I, {"documentos": ["GUIA.md"], "pergunta": "E as pendências?"})),
            interpretation("encontrado", ("fato", 1, "- Sinalizar a trilha do lago.", "Falta sinalizar a trilha.")),
            tool_message(call(CONCLUDE)),
        )
        agent = Agent(client)
        first = agent.ask("O que mudou no GUIA.md?")
        assert "Alterações identificadas pelo Git" in first.text and "O mapa saiu da lista." in first.text
        second = agent.ask("E quais são as pendências do GUIA.md?")
        assert "Falta sinalizar a trilha." in second.text
        follow_up = client.calls[3]["messages"][-1]["content"]
        assert "Pergunta anterior: O que mudou?" in follow_up and "O mapa saiu da lista." not in follow_up  # sem a frase do modelo


@needs_git
def test_split_does_not_accept_an_invented_file(enter):
    enter("N")
    with variantes.aplicada("split"):
        result = Agent(Client(tool_message(call(S, {"arquivos": ["segredo.txt"], "pergunta": "x"})))).ask("Explique as mudanças.")
        assert result.kind == "clarification" and result.log == []


@needs_git
def test_runner_applies_the_variant_and_normalizes_the_name(enter, tmp_path, monkeypatch, capsys):
    enter("N")
    script = tmp_path / "suite.py"
    script.write_text(
        "import sys\nfrom agent import Agent\nfrom test_agent import call, tool_message\nfrom test_knowledge import Client, interpretation\n"
        "c = Client(tool_message(call('interpretar_alteracoes', {'pergunta': 'x'})), interpretation('encontrado', ('fato', 1, 'Leve lanterna.', 'y')))\n"
        "a = Agent(c)\nr = a.ask('Resuma o que mudou.')\n"
        "print(sys.argv[1:], r.log[0]['name'], r.log[0]['arguments']['alteracoes'], a.last_trace['acoes'][0]['capacidade'])\n",
        encoding="utf-8",
    )
    original = Agent.ask
    monkeypatch.setattr(sys, "argv", ["x", "split", str(script), "--repeticoes", "3"])
    variantes.main()
    assert "['--repeticoes', '3'] interpretar_documentos ['*'] interpretar_alteracoes" in capsys.readouterr().out
    assert Agent.ask is original and S not in CAPABILITIES


@pytest.mark.parametrize("extra", [["--conjunto", "g"], ["--conjunto=g"]])
def test_runner_refuses_the_g_set(monkeypatch, extra):
    monkeypatch.setattr(sys, "argv", ["x", "desc", "experiments/s3_developer/validar.py", *extra])
    with pytest.raises(SystemExit, match="conjunto G"):
        variantes.main()


# ---------- Medição completa, com modelo simulado ----------

class _Ideal:
    """Acerta tudo nas variantes novas; na atual, erra o modo das alterações, como no C12."""

    model = "simulado"

    def __init__(self, cases):
        self.cases, self.usage = {c[3]: c for c in cases}, []

    def chat(self, messages, tools, **kwargs):
        self.usage.append({"tokens_entrada": 10, "tokens_saida": 1, "duracao_s": 0.1})
        request, names = messages[-1]["content"], {t["function"]["name"] for t in tools}
        if request not in self.cases:
            return {"content": "ok"}
        variant = "split" if S in names else "desc" if CAPABILITIES[I]["description"].startswith("Explica") else "atual"
        case = self.cases[request]
        calls = ideal_calls(case[4][0], variant)
        if variant == "atual" and case[1] == "alteracoes":
            calls = [(I, {"pergunta": "x", "documentos": ["GUIA.md"]})]
        return tool_message(*(call(n, a) for n, a in calls)) if calls else {"content": "Explicação."}


@needs_git
def test_measurement_reports_gains_and_applies_the_rule(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("INGENIUM_FS_ROOTS", str(tmp_path))
    groups = {**{k: v["casos"] for k, v in casos_modos.CONJUNTOS.items()}, **comparar_modos.casos_de_regressao()}
    sets = ["N", "B", "C"]
    raw = comparar_modos.medir(_Ideal([c for s in sets for c in groups[s]]), sets, 1, tmp_path.resolve())
    summary = comparar_modos.resumir(raw)
    assert len(raw) == 3 * sum(len(groups[s]) for s in sets)
    wins, losses = comparar_modos.comparar(summary, "N", "desc")
    assert wins == [f"N{n:02d}" for n in range(1, 12)] and losses == []
    # nos conjuntos B e C, a chamada ideal só preenche os argumentos anotados
    failed = [(r["variante"], r["id"], r["chamadas"], r["notas"]) for r in raw
              if r["variante"] != "atual" and not r["notas"]["completa" if r["conjunto"] == "N" else "argumentos"]]
    assert not failed, failed[:3]
    assert all(ok for _, ok, _ in comparar_modos.regra(summary, "split"))
    comparar_modos.imprimir(raw, 1)
    assert "| 1. alteracoes no N: +3 casos | split | sim | +11 −0 |" in capsys.readouterr().out
