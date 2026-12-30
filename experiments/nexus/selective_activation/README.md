# Nexus N0.4-C — Selective Activation (experimento isolado)

Propagação **limitada e determinista** de sinais explícitos por relações tipadas do [Graph Core](../graph_core/README.md),
para descobrir um pequeno conjunto de recursos candidatos, mais o caminho direto quando o alvo já é conhecido. Contrato
aprovado: [`docs/NEXUS-N0-C-SELECTIVE-ACTIVATION.md`](../../../docs/NEXUS-N0-C-SELECTIVE-ACTIVATION.md) (C01–C12, sem alteração).
Pré-registro congelado antes da implementação: [`PREREGISTRATION.md`](PREREGISTRATION.md). Relatório técnico: [`RELATORIO.md`](RELATORIO.md).

Não é produção, agente, roteador nem cache: só biblioteca padrão e a API pública de A. Nada aqui chama modelo, usa rede, lê
arquivos, resolve `resource_ref` ou executa algo. **Pontuações são heurísticas**, não probabilidades, permissões nem evidência de
correção; os percentuais são hipóteses não calibradas. Não testa interpretação de linguagem natural, economia de tokens nem
qualidade cognitiva.

## API (`activation.py`)

```python
from experiments.nexus.selective_activation import activation as sa
sa.select(graph, "atividade", known=["cap:ler_arquivo"])            # caminho direto: valida e devolve, sem travessia
sa.select(graph, "atividade", seeds=["domain:arquivos"])            # descoberta; sementes: id | (id, força) | {node_id, strength}
sa.discover(graph, "atividade", seeds, sa.Config(max_depth=1))      # configuração explícita (limites validados)
sa.discover(graph, "atividade", seeds, adjacency=sa.FlatAdjacency(graph))   # mesmo algoritmo sobre lista plana (comparação)
sa.publish(graph, resultado)                                        # publicação explícita numa atividade NOVA (usa set_activation de A)
```

Exatamente um entre `known` e `seeds`. Força em inteiros 1–1000 (1000 = 1,0 = a escala de A); padrão das sementes 1000; no máximo 5
sementes ou 5 alvos diretos. IDs duplicados, inexistentes, de tipo errado, forças fora de faixa e configuração inválida **falham
explicitamente e sem alterar o grafo**. Entrada vazia devolve `unresolved` sem travessia (nenhum padrão é inventado). Alvo conhecido
inválido nunca cai em descoberta; excesso nunca é descartado em silêncio.

### Política (congelada)

| Relação armazenada | origem→destino | destino→origem |
|---|---:|---:|
| `belongs_to` | 50% | 75% |
| `depends_on` | 85% | nunca |
| `provides_context_to` | nunca | 80% |

`próxima = piso(atual × percentual / 100)`. Padrões: profundidade 3, força mínima 200 (inclusiva), 32 expansões, 128 arestas avaliadas,
K = 5. Fronteira em heap (maior força, menor profundidade, ID do nó, rota canônica de arestas e direções). Estado = (nó, profundidade);
a força reportada do nó é o **máximo** entre rotas/profundidades (nunca soma). Estados dominados (nó já visitado com ≥ força e mais saltos
restantes) são descartados e contados. Candidatos: só `capability` com `resource_ref`; conceitos e domínios carregam ativação mas não são
candidatos. Ranking: força decrescente, depois `node_id`.

### Orçamentos e parcialidade

Cada aresta incidente avaliada conta (inclusive direções rejeitadas). Ao esgotar expansões ou avaliações **com trabalho pendente**, a
propagação para de forma determinista, o restante da fronteira é apenas pontuado, e o resultado vem `partial: true` com a razão em
`termination` (`expansion_budget` ou `edge_budget`); nunca se apresenta como completo. A API pública de A **materializa e ordena todas as
arestas do nó**: o orçamento limita a pontuação, não essa materialização, que é relatada em `counts.materialized_edges`
(importa em hubs). Não há cache nem índice extra.

### Resultado

Dicionário compatível com JSON: `activity_id`, `mode` (`discovery`/`direct`), `config`, `seeds`, `activated` (nós com força, profundidade e
`trace` = semente + passos com aresta, proveniência, direção, percentual e força), `candidates`, `eligible_reached`, `counts`
(`visited_states`, `expanded_states`, `evaluated_edges`, `materialized_edges`), `pruning` (`threshold`, `direction`, `hop_limit`,
`dominated_or_stale`), `termination`, `partial`, `unresolved`, e `physical` (trabalho físico do braço, fora do conteúdo lógico). Sem
tempos nem datas.

### Publicação

`publish` só aceita resultado válido, **não parcial**, com candidato, e atividade **sem registros** (recusa uma existente). Valida tudo
antes de escrever; se uma escrita falhar, a atividade nova é limpa por inteiro. Outras atividades e a topologia nunca são tocadas;
`activity.clear` (gestão B) remove só essa atividade.

## Execução

Da **raiz do repositório** (Windows e Linux):

```text
python -m experiments.nexus.selective_activation                       # demo determinista (transcript/demo.out)
python -m experiments.nexus.selective_activation.evaluate [DIR]        # C09: avaliação pré-registrada
python experiments/nexus/selective_activation/benchmark.py [DIR]       # C12: grafo × lista plana
python experiments/nexus/selective_activation/validate.py --out DIR    # C01–C12 + regressão da Synesis contra 531d9ea
uv run --locked pytest experiments/nexus                               # A, B e C
```

**Valide num clone limpo do commit**: arquivos não rastreados contam como mudança fora do escopo (C11 falha).

## Arquivos

`activation.py` (política, adjacências grafo/plana, publicação) · `fixtures.py` (FX e LAB congeladas) · `scenarios.py` (12 cenários + 2
verificações diretas, congelados) · `evaluate.py` · `benchmark.py` · `validate.py` · `tests/` · `transcript/demo.out` · `results/`.
