"""Executor do Ingenium (módulo `execution`, para não colidir com o executor do experimento S0): toda ação proposta pelo modelo passa por aqui.

Só roda capacidades do registro autorizado, marcadas como somente leitura, e valida os
argumentos contra o esquema declarado e a regra `validate` da capacidade *antes* de chamar
a função. Não depende do cliente do modelo nem conhece capacidades específicas.
"""

JSON_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "object": dict}


class RejectedCall(Exception):
    """A chamada foi barrada antes de executar qualquer ação (chamada inválida: o modelo pode tentar de novo)."""


class Refused(RejectedCall):
    """Recusa definitiva por política (fora das pastas autorizadas, inexistente, binário...).

    A mensagem é escrita para a pessoa: o agente a mostra sem pedir outra tentativa ao modelo.
    """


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


class Executor:
    def __init__(self, allowed=None, capabilities=None):
        if capabilities is None:
            from capabilities import CAPABILITIES as capabilities  # import tardio: as capacidades usam Refused
        self.capabilities = capabilities
        self.allowed = set(allowed if allowed is not None else self.capabilities)
        self.log = []  # uma entrada por pedido de chamada, aceita ou recusada

    def execute(self, name, arguments=None):
        capability = {}
        try:
            if not isinstance(name, str) or name not in self.allowed or name not in self.capabilities:
                raise RejectedCall(f"capacidade não autorizada: {name!r}")
            capability = self.capabilities[name]
            if capability.get("read_only") is not True:
                raise RejectedCall(f"{name}: só capacidades somente leitura podem rodar")
            arguments = _validate_arguments(name, capability["parameters"], arguments)
            if capability.get("validate"):
                capability["validate"](arguments)  # regra de domínio que o esquema JSON não expressa
            result = capability["function"](**arguments)  # a função repete as verificações de segurança
        except RejectedCall as error:
            self.log.append(
                {
                    "name": name,
                    "domain": capability.get("domain"),
                    "arguments": arguments,
                    "executed": False,
                    "refused": isinstance(error, Refused),
                    "error": str(error),
                }
            )
            raise
        self.log.append(
            {"name": name, "domain": capability.get("domain"), "arguments": arguments, "executed": True, "result": result}
        )
        return result

    def execute_for_model(self, name, arguments=None):
        """Nunca lança: devolve o erro como dado para o modelo."""
        try:
            return {"ok": True, "resultado": self.execute(name, arguments)}
        except RejectedCall as error:
            return {"ok": False, "erro": str(error)}
        except Exception as error:  # falha da própria consulta: o modelo recebe o erro, a CLI não cai
            return {"ok": False, "erro": f"{name}: falha ao executar ({type(error).__name__})"}
