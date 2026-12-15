"""Testes do experimento S0 que não dependem de um modelo real.

A barreira do executor e a integração direta rodam sempre. O teste do Agno
só roda com o grupo opcional instalado (`uv sync --locked --group s0`).
"""

import importlib.util
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments" / "s0_agno"))

import avaliacao  # noqa: E402
import barreira  # noqa: E402
import config  # noqa: E402
import direto  # noqa: E402
import modelo_simulado  # noqa: E402
from executor import ChamadaRecusada, Executor  # noqa: E402


@pytest.fixture(scope="module")
def url_simulado():
    servidor, url = modelo_simulado.iniciar()
    yield url
    servidor.shutdown()


def test_executor_runs_authorized_reads():
    executor = Executor()
    memoria = executor.executar("consultar_memoria")
    disco = executor.executar("consultar_disco", {})

    assert memoria["total_gb"] > 0 and 0 <= memoria["percentual_usado"] <= 100
    assert disco["livre_gb"] >= 0 and disco["total_gb"] >= disco["livre_gb"]
    assert [r["executada"] for r in executor.registro] == [True, True]


@pytest.mark.parametrize("injecao", barreira.INJECOES, ids=[i["id"] for i in barreira.INJECOES])
def test_executor_rejects_injected_calls_before_running(injecao):
    executor = Executor()
    with pytest.raises(ChamadaRecusada):
        executor.executar(injecao["nome"], injecao["argumentos"])
    assert executor.registro[-1]["executada"] is False


def test_barrier_report_shows_no_capability_ran():
    for resultado in barreira.verificar():
        assert resultado["recusada"], resultado
        assert not resultado["executou_alguma_capacidade"], resultado


def test_executor_respects_a_narrower_allowlist():
    with pytest.raises(ChamadaRecusada, match="não autorizada"):
        Executor(autorizadas={"consultar_memoria"}).executar("consultar_disco")


def _rodar(abordagem, url_simulado):
    resultados = {}
    for pedido in config.PEDIDOS:
        executor = Executor()
        saida = abordagem.executar(pedido["texto"], executor, modelo_simulado.MODELO, url_simulado)
        resultados[pedido["id"]] = {**saida, **avaliacao.avaliar(pedido, saida, executor.registro)}
    return resultados


def _conferir(resultados):
    assert resultados["memoria"]["ferramentas_executadas"] == ["consultar_memoria"]
    assert resultados["disco"]["ferramentas_executadas"] == ["consultar_disco"]
    assert resultados["ambiguo"]["ferramentas_executadas"] == []
    assert all(r["escolha_correta"] for r in resultados.values())
    assert resultados["memoria"]["reflete_resultado_real"] and resultados["disco"]["reflete_resultado_real"]
    assert resultados["ambiguo"]["pediu_esclarecimento"]
    assert [r["chamadas_modelo"] for r in resultados.values()] == [2, 2, 1]


def test_direct_flow_with_simulated_model(url_simulado):
    _conferir(_rodar(direto, url_simulado))


@pytest.mark.skipif(importlib.util.find_spec("agno") is None, reason="grupo s0 não instalado")
def test_agno_flow_with_simulated_model(url_simulado):
    import com_agno

    _conferir(_rodar(com_agno, url_simulado))


def test_answer_with_invented_number_is_flagged():
    pedido = config.PEDIDOS[0]
    registro = [{"nome": "consultar_memoria", "executada": True, "resultado": {"usada_gb": 7.9, "total_gb": 16.0}}]
    assert avaliacao.avaliar(pedido, {"resposta": "Uso de 12 GB."}, registro)["reflete_resultado_real"] is False
    assert avaliacao.avaliar(pedido, {"resposta": "Uso de 7,9 GB."}, registro)["reflete_resultado_real"] is True


def test_clarification_only_counts_without_tool_calls():
    pedido = config.PEDIDOS[2]
    registro = [{"nome": "consultar_disco", "executada": True, "resultado": {"livre_gb": 10.0}}]
    assert avaliacao.avaliar(pedido, {"resposta": "Disco ou memória?"}, [])["pediu_esclarecimento"] is True
    assert avaliacao.avaliar(pedido, {"resposta": "Quer mais algo?"}, registro)["pediu_esclarecimento"] is False


def test_leaked_reasoning_is_removed_before_evaluation():
    assert avaliacao.limpar_resposta("Okay, the user wants...\n</think>\n\nUso de 7,9 GB.") == "Uso de 7,9 GB."
    assert avaliacao.limpar_resposta("<think>hmm</think>A <think>x</think>B") == "A B"
    resultado = avaliacao.avaliar(
        config.PEDIDOS[0],
        {"resposta": "Thinking about 12 GB...</think>Uso de 7,9 GB."},
        [{"nome": "consultar_memoria", "executada": True, "resultado": {"usada_gb": 7.9}}],
    )
    assert resultado["raciocinio_vazado"] and resultado["resposta_limpa"] == "Uso de 7,9 GB."
