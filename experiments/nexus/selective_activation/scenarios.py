"""Cenários rotulados PRÉ-REGISTRADOS (N0.4-C). Congelados antes de qualquer execução da política.

``gold`` = conjunto de capacidades que a TAREFA exige (rótulo humano), não o que as relações
alcançam. Entradas (``seeds``/``known``) são fornecidas externamente: nenhum modelo as infere.
Não editar depois de rodar a avaliação; uma nova política exige nova rodada e novos casos
reservados (PREREGISTRATION.md). Divisão: ``dev`` pode orientar a depuração; ``reserved`` só
entra na rodada final de avaliação.
"""

from __future__ import annotations

import hashlib
import json

# Estrutura: id, split, graph (FX|LAB), task, seeds [[id, força]], gold [ids], tags, rationale
SCENARIOS = [
    {"id": "D01", "split": "dev", "graph": "FX", "seeds": [["domain:arquivos", 1000]],
     "task": "Trabalhar com arquivos numa pasta autorizada: listar, buscar, ranquear por tamanho, ver metadados e ler.",
     "gold": ["cap:buscar_arquivos", "cap:info_arquivo", "cap:ler_arquivo", "cap:listar_pasta", "cap:maiores_arquivos"],
     "tags": ["one_hop"],
     "rationale": "A tarefa cobre exatamente as cinco operações de arquivo; nenhuma outra capacidade é exigida."},
    {"id": "D02", "split": "dev", "graph": "LAB", "seeds": [["cap:email_send", 1000]],
     "task": "Enviar um e-mail preenchido com dados de uma fatura de cliente.",
     "gold": ["cap:email_send", "cap:invoice_lookup", "cap:template_fill"],
     "tags": ["multihop"],
     "rationale": "Enviar exige o modelo preenchido; o modelo exige os dados da fatura (duas dependências em cadeia)."},
    {"id": "D03", "split": "dev", "graph": "LAB", "seeds": [["domain:inventory", 1000]],
     "task": "Verificar o status de pagamento de uma fatura e o imposto aplicado.",
     "gold": ["cap:invoice_lookup", "cap:payment_status", "cap:tax_calc"],
     "tags": ["incorrect_seed"],
     "rationale": "O chamador forneceu semente de domínio errado (estoque); a tarefa é de faturamento."},
    {"id": "D04", "split": "dev", "graph": "LAB", "seeds": [["cap:stock_query", 1000]],
     "task": "Consultar o nível de estoque de um item e identificar seu fornecedor.",
     "gold": ["cap:stock_query", "cap:supplier_lookup"],
     "tags": ["cycle"],
     "rationale": "Consulta de estoque e de fornecedor se referenciam mutuamente (ciclo de 2); nada mais é exigido."},
    {"id": "D05", "split": "dev", "graph": "FX", "seeds": [["domain:conhecimento", 1000]],
     "task": "Traduzir um documento para o francês.",
     "gold": [],
     "tags": ["no_relevant"],
     "rationale": "Nenhuma capacidade do catálogo traduz; o resultado correto é não devolver candidatos."},
    {"id": "D06", "split": "dev", "graph": "LAB", "seeds": [["cap:invoice_lookup", 1000], ["cap:supplier_lookup", 400]],
     "task": "Consultar uma fatura e ver se foi paga.",
     "gold": ["cap:invoice_lookup", "cap:payment_status"],
     "tags": ["ambiguous_seeds"],
     "rationale": "Dois nós de rótulo 'Lookup' competem; a evidência externa favorece o de fatura (1000 x 400)."},
    {"id": "R01", "split": "reserved", "graph": "LAB", "seeds": [["cap:report_build", 1000]],
     "task": "Produzir um relatório que combine dados de estoque e de pagamentos.",
     "gold": ["cap:payment_status", "cap:report_build", "cap:stock_query"],
     "tags": ["cross_domain", "multihop"],
     "rationale": "O relatório precisa dos dois conjuntos de dados, de domínios distintos; nada mais."},
    {"id": "R02", "split": "reserved", "graph": "LAB", "seeds": [["cap:export_csv", 1000]],
     "task": "Exportar dados do relatório em CSV acompanhados de um gráfico resumido.",
     "gold": ["cap:chart_render", "cap:export_csv", "cap:summary_text"],
     "tags": ["cycle"],
     "rationale": "Exportar, resumir e renderizar o gráfico formam um ciclo de 3 e todos são exigidos."},
    {"id": "R03", "split": "reserved", "graph": "LAB", "seeds": [["domain:shared", 1000], ["concept:audit_trail", 1000]],
     "task": "Auditar os serviços compartilhados.",
     "gold": ["cap:shared_audit"],
     "tags": ["hub", "budget"],
     "rationale": "Só a capacidade de auditoria serve; as 40 demais são serviços compartilhados genéricos (hub denso)."},
    {"id": "R04", "split": "reserved", "graph": "LAB", "seeds": [["cap:email_search", 1000]],
     "task": "Pesquisar e-mails antigos por assunto.",
     "gold": ["cap:email_search"],
     "tags": ["misleading_path"],
     "rationale": "A dependência de supplier_lookup é um link legado obsoleto (metadata do nó); a tarefa não precisa dele."},
    {"id": "R05", "split": "reserved", "graph": "LAB", "seeds": [],
     "task": "Mostrar o imposto de uma fatura.",
     "gold": ["cap:tax_calc"],
     "tags": ["missing_seed"],
     "rationale": "O interpretador externo não forneceu sementes; sem entrada a política não deve inventar nada."},
    {"id": "R06", "split": "reserved", "graph": "FX", "seeds": [["cap:analisar_projeto", 1000], ["cap:consultar_git", 1000]],
     "task": "Analisar a estrutura de pastas de um projeto e o histórico recente do Git.",
     "gold": ["cap:analisar_projeto", "cap:consultar_git", "cap:listar_pasta"],
     "tags": ["cross_domain", "multiple_seeds"],
     "rationale": "A análise lista pastas (domínio de arquivos) e o Git vem de desenvolvimento; nada mais é exigido."},
]

# Verificações diretas separadas (arm "known-ID"): o chamador sabe os alvos.
DIRECT_CHECKS = [
    {"id": "X01", "graph": "FX", "known": ["cap:ler_arquivo", "cap:listar_pasta"],
     "expected": ["cap:ler_arquivo", "cap:listar_pasta"]},
    {"id": "X02", "graph": "LAB", "known": ["cap:tax_calc"], "expected": ["cap:tax_calc"]},
]


def scenarios_fingerprint() -> str:
    blob = json.dumps({"scenarios": SCENARIOS, "direct": DIRECT_CHECKS}, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(blob.encode()).hexdigest()
