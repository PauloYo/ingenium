"""Barreira do Ingenium: toda chamada pedida pelo modelo passa por aqui.

O executor só roda capacidades da lista autorizada e valida os argumentos
contra o esquema declarado *antes* de chamar a função. Ele não depende de
Agno nem do cliente do modelo, então a mesma regra vale nas duas abordagens.
"""

import os

from capacidades import ESPECIFICACOES

TIPOS_JSON = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "object": dict}


class ChamadaRecusada(Exception):
    """A chamada foi barrada antes de executar qualquer ação."""


def _validar_argumentos(nome, esquema, argumentos):
    if argumentos is None:
        argumentos = {}
    if not isinstance(argumentos, dict):
        raise ChamadaRecusada(f"{nome}: argumentos devem ser um objeto, recebido {type(argumentos).__name__}")
    propriedades = esquema.get("properties", {})
    extras = sorted(set(argumentos) - set(propriedades))
    if extras:
        raise ChamadaRecusada(f"{nome}: argumentos não previstos: {', '.join(extras)}")
    faltando = [p for p in esquema.get("required", []) if p not in argumentos]
    if faltando:
        raise ChamadaRecusada(f"{nome}: argumentos obrigatórios ausentes: {', '.join(faltando)}")
    for chave, valor in argumentos.items():
        tipo = TIPOS_JSON[propriedades[chave]["type"]]
        if isinstance(valor, bool) and tipo is not bool or not isinstance(valor, tipo):
            raise ChamadaRecusada(f"{nome}: '{chave}' deve ser {propriedades[chave]['type']}")
    return argumentos


def _validar_regras(nome, argumentos):
    """Regras de domínio que o esquema JSON não expressa."""
    if nome == "consultar_disco" and argumentos.get("caminho"):
        caminho = argumentos["caminho"]
        if not os.path.isdir(caminho):
            raise ChamadaRecusada(f"consultar_disco: caminho inexistente ou não é pasta: {caminho!r}")


class Executor:
    def __init__(self, autorizadas=None):
        self.autorizadas = set(autorizadas if autorizadas is not None else ESPECIFICACOES)
        self.registro = []  # uma entrada por pedido de chamada, aceita ou recusada

    def executar(self, nome, argumentos=None):
        try:
            if nome not in self.autorizadas or nome not in ESPECIFICACOES:
                raise ChamadaRecusada(f"capacidade não autorizada: {nome!r}")
            spec = ESPECIFICACOES[nome]
            argumentos = _validar_argumentos(nome, spec["parametros"], argumentos)
            _validar_regras(nome, argumentos)
        except ChamadaRecusada as erro:
            self.registro.append({"nome": nome, "argumentos": argumentos, "executada": False, "erro": str(erro)})
            raise
        resultado = spec["funcao"](**argumentos)
        self.registro.append({"nome": nome, "argumentos": argumentos, "executada": True, "resultado": resultado})
        return resultado

    def executar_para_modelo(self, nome, argumentos=None):
        """Versão que nunca lança: devolve o erro como dado para o modelo."""
        try:
            return {"ok": True, "resultado": self.executar(nome, argumentos)}
        except ChamadaRecusada as erro:
            return {"ok": False, "erro": str(erro)}
