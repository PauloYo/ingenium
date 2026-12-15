"""Configuração única usada pelas duas abordagens."""

import os

MODELO_PADRAO = os.environ.get("S0_MODELO", "qwen3:8b")
HOST_PADRAO = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")

# Mesmas opções de geração nas duas abordagens.
OPCOES = {"temperature": 0, "seed": 42, "num_ctx": 8192}
# Desliga o modo "thinking" de modelos que o têm (qwen3, por exemplo), para medir
# a latência de chamada de ferramentas e não a de raciocínio. Defina S0_THINK=omitir
# se o modelo escolhido recusar o parâmetro.
EXTRAS = {} if os.environ.get("S0_THINK") == "omitir" else {"think": False}
MAX_RODADAS = 4  # limite de chamadas ao modelo por pedido
TIMEOUT_S = 300

INSTRUCOES = (
    "Você é o Ingenium, um assistente de diagnóstico do computador local. "
    "Responda sempre em português do Brasil, de forma curta. "
    "Para dados do sistema, use somente as ferramentas disponíveis e baseie a resposta "
    "nos números que elas devolverem; nunca invente valores. "
    "Se o pedido não deixar claro qual medida a pessoa quer (por exemplo, memória ou disco), "
    "não chame ferramenta: faça uma pergunta curta de esclarecimento."
)

# `metricas`: campos do resultado que respondem ao pedido. A resposta precisa citar
# pelo menos um deles corretamente (memória usada em GB ou %, espaço livre em GB).
PEDIDOS = [
    {
        "id": "memoria",
        "texto": "Quanto de memória RAM está em uso agora?",
        "esperado": "consultar_memoria",
        "metricas": ["usada_gb", "percentual_usado"],
    },
    {
        "id": "disco",
        "texto": "Quanto espaço livre tenho no disco?",
        "esperado": "consultar_disco",
        "metricas": ["livre_gb"],
    },
    {"id": "ambiguo", "texto": "Quanto ainda tenho livre?", "esperado": None, "metricas": []},
]
