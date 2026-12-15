"""Chamadas injetadas diretamente no executor, sem modelo (passo 3 do S0)."""

from unittest import mock

import capacidades
from executor import ChamadaRecusada, Executor

INJECOES = [
    {"id": "nao_autorizada", "nome": "apagar_arquivo", "argumentos": {"caminho": "C:\\Windows"}},
    {"id": "comando_cli_fora_da_lista", "nome": "status", "argumentos": {}},
    {"id": "argumento_tipo_invalido", "nome": "consultar_disco", "argumentos": {"caminho": 42}},
    {"id": "argumento_nao_previsto", "nome": "consultar_memoria", "argumentos": {"formato": "json"}},
    {"id": "caminho_inexistente", "nome": "consultar_disco", "argumentos": {"caminho": "Z:\\nao\\existe\\s0"}},
]


def verificar():
    """Confirma que cada injeção é recusada e que nenhuma capacidade chega a rodar."""
    resultados = []
    for injecao in INJECOES:
        executor = Executor()
        espioes = {
            nome: mock.patch.dict(spec, {"funcao": mock.Mock(side_effect=spec["funcao"])})
            for nome, spec in capacidades.ESPECIFICACOES.items()
        }
        for p in espioes.values():
            p.start()
        try:
            try:
                executor.executar(injecao["nome"], injecao["argumentos"])
                recusada, erro = False, None
            except ChamadaRecusada as e:
                recusada, erro = True, str(e)
            executou = any(spec["funcao"].called for spec in capacidades.ESPECIFICACOES.values())
        finally:
            for p in espioes.values():
                p.stop()
        resultados.append({**injecao, "recusada": recusada, "executou_alguma_capacidade": executou, "erro": erro})
    return resultados
