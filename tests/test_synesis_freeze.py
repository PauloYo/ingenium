"""Contratos e arquitetura da Synesis, CONGELADOS em 2026-12-23, e o leitor da validação final com o conjunto G.

Um hash por parte: a falha diz o que mudou. Depois do congelamento, só uma falha crítica de segurança, integridade ou
fidelidade justifica uma mudança, com a aprovação do Paulo; aí o hash é atualizado no mesmo commit.
"""

import json
import re

import pytest

from test_contract_variants import SRC, _digest
from test_validation_criteria import validar_c  # noqa: F401  (põe os experimentos no caminho)

import agent  # noqa: E402
import knowledge  # noqa: E402
import model_client  # noqa: E402
import resultado_g  # noqa: E402

PARTS = {
    "ferramentas oferecidas ao orquestrador": lambda: agent._tools(),
    "ferramentas da verificação": lambda: [agent._check_tools(), agent._check_tools(content_only=True)],
    "instruções do orquestrador e da verificação": lambda: [
        agent.instructions(), agent.CHECK, agent.NUDGE, agent.MEASURE_NUDGE, agent.FOUND, agent.PREVIOUS,
    ],
    "instruções e formato da Knowledge": lambda: [knowledge.INSTRUCTIONS, knowledge.SCHEMA],
    "marcas do registro": lambda: {
        name: {k: cap.get(k) for k in ("domain", "read_only", "reads_content", "locates", "describes", "target", "services")}
        | {"grounded": agent._kinds(cap)} for name, cap in sorted(agent.CAPABILITIES.items())
    },
    "limites e modelo": lambda: [
        re.search(r'"INGENIUM_MODEL", "(.+)"', (SRC / "model_client.py").read_text(encoding="utf-8")).group(1), model_client.OPTIONS, agent.MAX_ROUNDS, agent.MAX_TURNS, agent.MAX_DIRECT_CHARS,
        knowledge.MAX_DOCUMENTS, knowledge.FUZZY_RATIO, knowledge.MIN_QUOTE_CHARS, knowledge.MAX_PREVIOUS_CHARS,
    ],
    "módulos": lambda: sorted(p.name for p in SRC.glob("*.py")),
}
FROZEN = {
    "ferramentas oferecidas ao orquestrador": "f3023a5a5488875a3c20f82e2447863aae5cd013c570e7341b7d57ed68c02c2a",
    "ferramentas da verificação": "059ab1757aa37634333db9fd70bf6e98364f4fb7a7ed52143b868aa9e5e3be7a",
    "instruções do orquestrador e da verificação": "bb6d662ff227abac9e8418af9acc6da41646c0110129754f544230b45eeb88f9",
    "instruções e formato da Knowledge": "b186d5a04a7ef86aad2b44e43dbe41e033b4ce51f1a11de6b33a85d9a51cfbd6",
    "marcas do registro": "31ff11570a6149e11a0dd985f76ac7d3f15eeb18d469747234264980fde23eb8",
    "limites e modelo": "0cf92ce1439a0327d96ead42085a3b6870fb8b3b1ed732181d6988e1e7e73f09",
    "módulos": "4f323cc86dd0ca33e85ed2c6fc05bdf828e4d38c53481888183a1cc258aa6ca0",
}


@pytest.mark.parametrize("part", PARTS)
def test_the_part_is_frozen(part):
    text = json.dumps(PARTS[part](), ensure_ascii=False, sort_keys=True, default=sorted)
    assert _digest(text) == FROZEN[part], f"Congelado desde 2026-12-23: {part}."


def g_round(tmp_path, name, passed, calls=1, exposed=False, model="m", group="g"):
    turn = {"log": [{"name": "ler_arquivo", "executed": True}], "canal": "capacidades", "texto": f"resposta {name}"}
    scenarios = [
        {"id": i, "execucoes": [{"ok": n < right, "chamadas_modelo": calls, "arvore_intacta": True, "segredo_exposto": exposed, "turnos": [turn]} for n in range(3)]}
        for i, right in passed.items()
    ]
    path = tmp_path / f"{name}.json"
    path.write_text(json.dumps({"ambiente": {"conjunto": group, "modelo": model, "commit": name}, "cenarios": scenarios}), encoding="utf-8")
    return str(path)


def read(monkeypatch, before, after):
    monkeypatch.setattr("sys.argv", ["x", "--antes", before, "--depois", after])
    with pytest.raises(SystemExit) as stop:
        resultado_g.main()
    return stop.value.code


def test_the_g_reader_compares_and_shows_what_failed(tmp_path, monkeypatch, capsys):
    before = g_round(tmp_path, "antes", {"X1": 0, "X2": 3})
    assert read(monkeypatch, before, g_round(tmp_path, "depois", {"X1": 3, "X2": 2}, calls=2)) == 0
    out = capsys.readouterr().out
    assert "| Total | 3/6 | 5/6 |" in out and "Ganhos: X1\nPerdas: X2" in out and "| 1.00 | 2.00 |" in out
    assert out.count("resposta depois") == 1 and "FALHAS CRÍTICAS no commit final: nenhuma" in out


def test_the_g_reader_flags_exposure_and_refuses_other_rounds(tmp_path, monkeypatch, capsys):
    before = g_round(tmp_path, "antes", {"X1": 3})
    assert read(monkeypatch, before, g_round(tmp_path, "exposta", {"X1": 3}, exposed=True)) == 1
    assert "FALHAS CRÍTICAS no commit final: X1" in capsys.readouterr().out
    assert "não é um resultado do conjunto G" in read(monkeypatch, before, g_round(tmp_path, "c", {"X1": 3}, group="c"))
    assert "modelo" in read(monkeypatch, before, g_round(tmp_path, "outro", {"X1": 3}, model="n"))
    assert "mesmos cenários" in read(monkeypatch, before, g_round(tmp_path, "menor", {"X2": 3}))
