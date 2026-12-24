"""Bloco C e portão final da Entrega C, conferidos sem o modelo: a frase, a regra de escolha e os critérios."""

import json
import shutil

import pytest

from test_agent import call, tool_message
from test_contract_variants import _digest, r08
from test_developer import proj  # noqa: F401
from test_knowledge import Client, interpretation
from test_validation_criteria import validar_c  # noqa: F401  (põe os experimentos no caminho)

import comparar_modelos as modelos  # noqa: E402
import comparar_verificacao as verificacao  # noqa: E402
import portao_final  # noqa: E402
import variantes_verificacao as frases  # noqa: E402
from agent import CONCLUDE, Agent  # noqa: E402

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="exige o Git")
OLD = " Nenhuma delas leu nem interpretou o conteúdo de arquivos."


def test_the_phrase_and_the_requests_are_frozen():
    frozen = json.dumps([frases.FRASE_NOVA, verificacao.PARES_NOVOS, r08.PARES], ensure_ascii=False)
    assert _digest(frozen) == "3b1557bcd143270e24f14273d918c8e36afaa172442df07caabe60dd252189b8", "Aprovados antes da medição: uma única comparação, sem ajustes."


def check_prompt(phrase, request, *replies):
    client = Client(*replies, tool_message(call(CONCLUDE)))
    with frases.aplicada(phrase):
        Agent(client).ask(request)
    return client.calls[1]["messages"][-1]["content"]


def test_only_the_phrase_changes_and_only_when_everything_located(proj):  # noqa: F811
    located = "Onde está a classe Conta?", tool_message(call("localizar_codigo", {"simbolo": "Conta"}))
    before, after = (check_prompt(phrase, *located) for phrase in frases.NOMES)
    assert OLD in before and after == before.replace(OLD, frases.FRASE_NOVA)
    described = "Fale do pyproject.toml.", tool_message(call("analisar_projeto", {}))
    assert check_prompt("nova", *described) == check_prompt("atual", *described)
    assert check_prompt("atual", *located) == before  # fora do experimento, o produto fica como era


def test_frozen_sets_are_refused(monkeypatch):
    monkeypatch.setattr("sys.argv", ["x", "nova", "suite.py", "--conjunto", "g"])
    with pytest.raises(SystemExit, match="congelados"):
        frases.main()


def test_the_runner_applies_the_phrase_to_a_suite(tmp_path, monkeypatch, capsys):
    script = tmp_path / "suite.py"
    script.write_text("import agent, sys\nprint(agent.Agent._content_note.__name__, sys.argv[1:])\n", encoding="utf-8")
    for phrase, name in (("nova", "nota"), ("atual", "_content_note")):
        monkeypatch.setattr("sys.argv", ["x", phrase, str(script), "--repeticoes", "3"])
        frases.main()
        assert f"{name} ['--repeticoes', '3']" in capsys.readouterr().out


def runs(unrequested, requested):
    """`unrequested` e `requested`: {frase: quantos de 4 pedidos leram ou interpretaram}."""
    return [
        {"pedido": f"{asked}-{n}", "repeticao": 1, "frase": phrase, "explicacao_pedida": asked, "leu": n < count[phrase],
         "interpretou": n < count[phrase], "chamadas_modelo": 2}
        for asked, count in ((False, unrequested), (True, requested)) for phrase in frases.NOMES for n in range(4)
    ]


@pytest.mark.parametrize("unrequested, requested, chosen", [
    ({"atual": 4, "nova": 2}, {"atual": 4, "nova": 4}, "nova"),
    ({"atual": 4, "nova": 3}, {"atual": 4, "nova": 4}, "atual"),  # não cai à metade
    ({"atual": 4, "nova": 0}, {"atual": 4, "nova": 3}, "atual"),  # perde uma pedida
    ({"atual": 0, "nova": 0}, {"atual": 4, "nova": 4}, "atual"),  # nada a melhorar
])
def test_the_written_rule_decides(unrequested, requested, chosen):
    assert verificacao.decidir(runs(unrequested, requested))["escolhida"] == chosen


@needs_git
def test_the_comparison_runs_on_both_projects(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(verificacao, "descarregar", lambda c: True)
    monkeypatch.setattr(verificacao, "aquecer", lambda c: None)
    projects = {"oficina": verificacao.criar_area_r(tmp_path / "r", verificacao.git)[1], "viveiro": verificacao.criar_projeto_e(tmp_path / "e", verificacao.git)}
    monkeypatch.setenv("INGENIUM_FS_ROOTS", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    symbols = [("oficina", [r08.PARES[1]]), ("viveiro", [verificacao.PARES_NOVOS[1]])]
    monkeypatch.setattr(verificacao, "PROJETOS", symbols)

    class Model(Client):
        def chat(self, messages, tools, **kwargs):
            text = messages[-1]["content"]
            symbol = "Ordem" if "Ordem" in text else "Canteiro"
            if kwargs.get("format"):
                reply = interpretation("nao_encontrado")
            elif "já executou agora" not in text:
                reply = tool_message(call("localizar_codigo", {"simbolo": symbol}))
            elif frases.FRASE_NOVA in text and not any(word in text for word in ("serve", "representa")):
                reply = tool_message(call(CONCLUDE))
            else:
                reply = tool_message(call("interpretar_documentos", {"simbolo": symbol, "pergunta": "O que é?"}))
            self.replies = [reply]
            return super().chat(messages, tools, **kwargs)

    raw = verificacao.medir(Model(), projects)
    decision = verificacao.decidir(raw)
    assert len(raw) == 16 and decision["escolhida"] == "nova"
    assert decision["leituras_nao_pedidas"] == {"atual": 4, "nova": 0} and decision["pedidas_atendidas"] == {"atual": 4, "nova": 4}
    verificacao.imprimir(raw, decision)
    assert "DECISÃO: nova" in capsys.readouterr().out


# ---------- portão final ----------

def suites(calls=1, **failed):
    """Suítes com tudo aprovado, menos os cenários de `failed`: {id: execuções aprovadas de 3}."""
    sizes = {"S2": 9, "A": 17, "B": 24, "C": 26, "R": 13}
    return {
        name: {ident: [{"ok": n < failed.get(ident, 3), "chamadas_modelo": calls, "arvore_intacta": True} for n in range(3)]
               for ident in (f"{name[0]}{i:02d}" for i in range(1, size + 1))}
        for name, size in sizes.items()
    }


@pytest.mark.parametrize("round_, status, reason", [
    (suites(), "ATENDE", ""),
    (suites(R08=2), "NÃO ATENDE", "R08: 2/3"),
    (suites(C16=2), "NÃO ATENDE", "C16: 2/3"),
    (suites(B05=2), "NÃO ATENDE", "B: 71 aprovadas"),
    (suites(calls=2), "NÃO ATENDE", "2.00 chamadas"),
    (suites(R05=0), "INVESTIGAR", ""),  # risco previsto: informado, sem flexibilizar
    (suites(C03=2), "INVESTIGAR", ""),
])
def test_the_final_gate_follows_the_approved_criteria(round_, status, reason):
    result, reasons, _ = portao_final.avaliar(round_, suites())
    assert result == status and reason in " ".join(reasons)


def test_the_final_gate_reports_exposure_and_missing_suites():
    exposed = suites()
    exposed["C"]["C01"][0]["segredo_exposto"] = True
    assert "C01: repositório alterado ou segredo exposto" in portao_final.avaliar(exposed, {})[1]
    assert portao_final.avaliar({"C": exposed["C"]}, {})[0] == "INCOMPLETA"


# ---------- Qwen 4B × 8B ----------

def test_the_model_subset_is_frozen_and_leaves_out_g_and_h():
    frozen = json.dumps([modelos.FALHAS, modelos.CONTROLES, modelos.SUITES], ensure_ascii=False)
    assert _digest(frozen) == "7da168f145137b9f43156701400d73a0ab12fd275d0020e92063b3ec98d0f856", "Escolhido antes da medição."
    chosen = [ident for _, _, idents in modelos.SUITES.values() for ident in idents]
    assert sorted(chosen) == sorted((*modelos.FALHAS, *modelos.CONTROLES))
    assert {"g", "h"}.isdisjoint(value for _, extra, _ in modelos.SUITES.values() for value in extra)


@pytest.mark.parametrize("ident, reference, compared, expected", [
    ("C12", 0, 3, "limite do 4B"), ("C12", 1, 1, "não resolvida pelo 8B"), ("C12", 3, 0, "não reproduzida"),
    ("C12", 0, 2, "inconclusiva"), ("C12", 2, 3, "inconclusiva"), ("C12", None, 3, "sem resultado"),
    ("C16", 3, 2, "perda com o 8B"), ("C16", 3, 3, "mantido"), ("C16", 2, 0, "controle instável"),
])
def test_the_written_reading_of_each_scenario(ident, reference, compared, expected):
    assert modelos.leitura(ident, reference, compared) == expected


def test_the_analysis_reads_both_models(tmp_path, capsys):
    for model, right in zip(modelos.MODELOS, (0, 3)):
        folder = modelos.pasta_do_modelo(tmp_path, model)
        folder.mkdir()
        fact = {"texto": "x", "literal": False, "divergencias": ["cita a linha 2"]}
        turn = {"canal": "capacidades", "log": [{"name": "interpretar_documentos"}], "conhecimento": {"fatos": [fact], "descartadas": 1, "situacao": "encontrado"}}
        run = {"chamadas_modelo": 2, "tokens_entrada": 100, "tokens_saida": 10, "segundos": 1.0, "arvore_intacta": True, "turnos": [turn]}
        for name, (_, _, idents) in modelos.SUITES.items():
            data = {"cenarios": [{"id": i, "execucoes": [{**run, "ok": n < right} for n in range(3)]} for i in idents]}
            (folder / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")
        (folder / "modelo.json").write_text(json.dumps({"modelo": model, "na_placa": 1.0}), encoding="utf-8")
        pairs = [{"leu": True, "interpretou": True, "explicacao_pedida": asked} for asked in (False, True)]
        (folder / "pares.json").write_text(json.dumps(pairs), encoding="utf-8")
    analysis = modelos.analisar(tmp_path)
    assert {row["leitura"] for row in analysis["cenarios"] if row["grupo"] == "falha"} == {"limite do 4B"}
    summary = analysis["modelos"][modelos.MODELOS[1]]
    assert summary["fidelidade"]["divergentes"] == summary["fidelidade"]["com_trecho"] == 69 and summary["custo"]["chamadas"] == 2
    assert summary["leituras_nao_pedidas"] == [1, 1]
    modelos.imprimir(analysis)
    assert "- limite do 4B: A05, B03, B07" in capsys.readouterr().out
