"""Executor do Ingenium (módulo `execution`, para não colidir com o executor do experimento S0): toda ação proposta pelo modelo passa por aqui.

Só roda capacidades da lista autorizada e valida os argumentos contra o
esquema declarado *antes* de chamar a função. Não depende do cliente do modelo.
"""

import os

from capabilities import CAPABILITIES

JSON_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "object": dict}


class RejectedCall(Exception):
    """A chamada foi barrada antes de executar qualquer ação."""


def _validate_arguments(name, schema, arguments):
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise RejectedCall(f"{name}: argumentos devem ser um objeto, recebido {type(arguments).__name__}")
    properties = schema.get("properties", {})
    extra = sorted(set(arguments) - set(properties))
    if extra:
        raise RejectedCall(f"{name}: argumentos não previstos: {', '.join(extra)}")
    missing = [p for p in schema.get("required", []) if p not in arguments]
    if missing:
        raise RejectedCall(f"{name}: argumentos obrigatórios ausentes: {', '.join(missing)}")
    for key, value in arguments.items():
        expected = JSON_TYPES[properties[key]["type"]]
        if isinstance(value, bool) and expected is not bool or not isinstance(value, expected):
            raise RejectedCall(f"{name}: '{key}' deve ser {properties[key]['type']}")
    return arguments


def _validate_rules(name, arguments):
    """Regras de domínio que o esquema JSON não expressa."""
    if name == "consultar_disco" and arguments.get("caminho"):
        path = arguments["caminho"]
        if not os.path.isdir(path):
            raise RejectedCall(f"consultar_disco: caminho inexistente ou não é pasta: {path!r}")


class Executor:
    def __init__(self, allowed=None, capabilities=None):
        self.capabilities = capabilities if capabilities is not None else CAPABILITIES
        self.allowed = set(allowed if allowed is not None else self.capabilities)
        self.log = []  # uma entrada por pedido de chamada, aceita ou recusada

    def execute(self, name, arguments=None):
        try:
            if not isinstance(name, str) or name not in self.allowed or name not in self.capabilities:
                raise RejectedCall(f"capacidade não autorizada: {name!r}")
            capability = self.capabilities[name]
            arguments = _validate_arguments(name, capability["parameters"], arguments)
            _validate_rules(name, arguments)
        except RejectedCall as error:
            self.log.append({"name": name, "arguments": arguments, "executed": False, "error": str(error)})
            raise
        result = capability["function"](**arguments)
        self.log.append({"name": name, "arguments": arguments, "executed": True, "result": result})
        return result

    def execute_for_model(self, name, arguments=None):
        """Nunca lança: devolve o erro como dado para o modelo."""
        try:
            return {"ok": True, "resultado": self.execute(name, arguments)}
        except RejectedCall as error:
            return {"ok": False, "erro": str(error)}
        except Exception as error:  # falha da própria consulta: o modelo recebe o erro, a CLI não cai
            return {"ok": False, "erro": f"{name}: falha ao executar ({type(error).__name__})"}
