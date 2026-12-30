# Relatório técnico — Nexus N0.4-B (Graph Management)

Contrato aprovado: `docs/NEXUS-N0-B-GRAPH-MANAGEMENT.md` (PR #18). Baseline: commit exato do merge de A,
`43f5af8b81b8efd1dc5495095d34aca6f9d005af`. Critérios B01–B13 **não foram alterados**. Tudo abaixo é experimental;
nada foi integrado à produção e nenhuma decisão de arquitetura é proposta como aceita.

## 1. Resultado

| Critério | Resultado | Evidência |
|---|---|---|
| B01 | PASS (3 testes) | início vazio e `--fixture` (17 nós, 16 arestas, mesmo conteúdo da fixture de A), um grafo compartilhado entre comandos, reinício vazio (subprocessos) |
| B02 | PASS (10) | add/show/list/kinds, mesmo label com ids distintos; duplicado e inválido (8 casos) sem mutação |
| B03 | PASS (3) | atualização parcial preserva campos, arestas e ativações; limpeza explícita de metadata/referência; `update_node` direto no núcleo |
| B04 | PASS (11) | patch vazio, nó/campo desconhecido, mudança de id/kind, misto válido+inválido atômico, ausência de aliasing |
| B05 | PASS (2) | arestas tipadas, um salto com direção/filtro, tipos distintos para o mesmo par, ciclos mantidos sem recursão |
| B06 | PASS (2) | duplicada/pendente/própria/vocabulário, remoção conectada ou ativa recusada, limpeza explícita, sem cascata |
| B07 | PASS (11) | 0, fração e 1; valores errados (inclui `true`, string, `null`, lista); duas atividades independentes; vizinhos nunca ativam |
| B08 | PASS (3) | summary = snapshot; ordem de inserção equivalente gera JSON idêntico; leituras não mutam; `active` nunca serializado |
| B09 | PASS (63) | JSON ruim, chave duplicada, `NaN`/`Infinity`/`1e999`, não-objeto, aninhamento de 30 000 níveis, comando/campo desconhecido, tipos errados, linha > 65 536, UTF-8 inválido; nada é avaliado (sentinela `pwned.flag` nunca criado); grafo intacto e processamento continua |
| B10 | PASS (3) | help/exit/EOF por pipe; sem dependência de TTY; transcrições `transcript/*.in/.out` reexecutadas byte a byte |
| B11 | PASS (2) | só `json`, `math`, `argparse`, `sys`, `typing` + Graph Core (AST); sonda com audit hook em processo limpo: zero eventos de rede/subprocesso/exec/arquivo/import e referências "executáveis" inertes |
| B12 | PASS (2 testes + validação) | A01–A12: 28/28 passam, testes de A **sem nenhum diff**; Synesis `pytest tests`: **674 passed, 2 skipped** no commit de A e na árvore atual, mesmos motivos de skip (`grupo s0 não instalado`, `junctions só existem no Windows`); nenhum arquivo fora de `docs/` e `experiments/nexus/` alterado |
| B13 | REPORTADO | seção 4; transcrição reprodutível; A14 repetido A × B |

Contagens reais (Linux): B **115** testes (inclui o teste do núcleo em B03 e os ajustes da revisão, seção 6) + A **28**, separados.
Reprodução: `python experiments/nexus/graph_management/validate.py`; resultados vigentes em
`results/validation-20261229-164659.{md,json}` (commit `4d972a1`, árvore limpa ao iniciar). A rodada anterior
(`…144903`, 84 testes, commit `29b9f35`) fica como histórico anterior à revisão.

## 2. Escolhas e trade-offs

- **Comandos como tabela declarativa** (`management.py`): cada comando declara campos obrigatórios/opcionais e um
  verificador de *forma* JSON; valores continuam sendo validados pelo Graph Core, que segue a única autoridade. Custo:
  dois níveis de erro (`invalid_arguments` de forma, `invalid_input` de valor), mas o significado de A é preservado.
- **Uma `Management` por grafo, envelope em vez de exceções**: `execute`/`execute_line` nunca levantam; o chamador
  automatizado só olha `ok`. O CLI é só linhas ↔ envelopes.
- **Saída ASCII e entrada em bytes UTF-8**: evita diferenças de codificação do console no Windows (cp1252). BOM tolerado.
- **Código de saída 1 quando algum comando falha**: útil para replay automatizado; a transcrição demonstrativa, que
  mostra erros de propósito, também sai com 1 (documentado).
- **`Graph.update_node` com sentinela `UNSET`** (única mudança em A): distingue "não informado" de `None`
  ("limpar"); valida tudo antes de trocar o `Node` imutável, então é atômico e não toca arestas, ativações nem índices.
  `kind` e `node_id` não são parâmetros: a imutabilidade é estrutural.
- **`graph_management/__init__.py` sem importações**: o pytest coleta o diretório como pacote de nível superior e o import
  relativo do núcleo falharia; o custo é importar `.management`/`.cli` explicitamente.
- **Snapshot completo só sob pedido**: custo linear mais ordenação, nunca anexado a outras respostas.

## 3. Mudanças em A

`graph_core/graph.py`: `+_Unset`, `UNSET`, `Graph.update_node` (41 linhas). `graph_core/__init__.py`: exporta `UNSET`.
Nada mais; `graph_core/tests/` sem diff; RELATORIO e resultados históricos de A intocados.

## 4. B13 — evidência e A14 repetido

**Operações:** as 20 do contrato (tabela no README), exatamente os nomes aprovados. **Complexidade:** README, seção
"Observabilidade e complexidade". **Transcrição reprodutível:** `transcript/demo-empty.in/.out` (exemplo do contrato mais
atualização, remoção recusada e snapshot) e `demo-fixture.in/.out` (fixture, vizinhos, ativação e `kind` recusado).

**A14:** `validate.py` roda o `benchmark.py` de A (protocolo congelado: semente, tamanhos 11/50/100/500, 30 repetições +
3 de aquecimento) no commit de A (worktree limpa) e na árvore atual, **3 rodadas intercaladas por lado**, mesmo
processo-pai, mesmo ambiente e mesma lista de dependências. Tabela completa: `results/benchmark-compare-20261229-164659.md`.
Resumo (razão B/A das medianas por operação):

- Rodada vigente (`benchmark-compare-20261229-164659`): 36 cargas, razões B/A entre 0,90 e 1,04; 21 abaixo e 15 acima de 1;
  dispersão entre rodadas do mesmo lado até 14%. Rodada anterior (`…144903`): razões 0,87–1,04, 32 de 36 abaixo de 1 e
  dispersão até 55%. A direção mudou entre as duas execuções, e isso é o que se espera de ruído de um contêiner compartilhado;
  em cada rodada A roda antes de B e a ordem não foi contrabalançada, então um viés de ordem não está excluído. Nenhuma
  das duas execuções distingue A de B fora do ruído.
- Memória do grafo (tracemalloc): **idêntica** (17 456 / 74 480 / 148 352 / 724 192 bytes para N=11/50/100/500, nas duas execuções).
- O catálogo plano de referência continua mais barato que o grafo (como em A): ex. N=500, `get_node` ≈0,09 µs vs
  ≈0,04 µs do dicionário plano.

Interpretação, sem inferir causa de uma única execução: as operações que A mede **não passam por `update_node`** nem por
código novo, logo se esperava neutralidade; o resultado é compatível com isso, mas ruído e ordem não contrabalançada impedem afirmar
igualdade exata. Um desenho contrabalançado (ordem alternada) seria o próximo passo se o custo importar.
**Incerteza:** contêiner Linux compartilhado (sem isolamento de CPU), 3 rodadas por lado, Python 3.14.6 (não o 3.14.10 de
referência). O número publicado de A (`graph_core/results/benchmark-20261229-134443`) veio de outra execução e **não** é
comparado aqui. Não há limiar de desempenho nem alegação de economia de tokens ou eficiência de descoberta.

## 5. Limitações e questões em aberto

1. **Validação só em Linux, Python 3.14.6.** Faltam a CI do Windows da PR e a validação do mantenedor no Windows de
   referência (3.14.10); o gate de B **não fecha** sem elas. O roteiro está na descrição da PR.
2. O custo de memória do grafo sobre um dicionário plano segue sem justificativa de ganho; nada em B o valida (NX-H01/H02
   permanecem hipóteses).
3. Os exemplos de argumentos de `help` não são executados por teste; os exemplos testados são os das transcrições.
4. Um grafo por processo e nenhuma persistência: reinício perde tudo (por contrato).
5. Os limites de A (label 80, descrição 200, 8 metadados) valem sem mudança; o CLI não os relaxa.
6. Não implementado, por contrato: C, propagação, travessia recursiva, importação de snapshot, GUI, qualquer ponte com a
   produção. A próxima etapa (C) não foi iniciada.

## 6. Ajustes da revisão arquitetural (PR #19, 2026-12-29)

B01–B13 inalterados. Cada item tem teste em `tests/test_management_review.py`:

| Item | Correção |
|---|---|
| REV-B01 | `execute_line` de linha vazia/só com espaços devolve o envelope `empty_line` (comando `null`) em vez de levantar `IndexError`; linha que não é `str` devolve `invalid_arguments`; `parse_line` documenta a pré-condição. O CLI continua ignorando linhas em branco |
| REV-B02 | `_validate_shape` rejeita chaves não-string (`invalid_arguments`) antes de ordenar; 20 chamadas estruturadas malformadas (chaves/nome/args/metadata/ref/intensidade não finita ou gigante) devolvem envelope, preservam o snapshot e o grafo continua usável. Nenhuma captura genérica de exceções foi adicionada |
| REV-B03 | Tabela de complexidade do README refeita, incluindo ordenações e o custo de `edge_count`, `activity.list`, `graph.summary` e snapshot; sem índice ou cache novos |
| REV-B04 | `validate.py` extrai `identify_environment()`; falha ao identificar commit/ambiente marca `ENV` FAIL, força B12 e B13 a FAIL, aparece no topo do relatório e dá exit code 1. Demonstrado por teste determinístico (falha injetada e caso positivo) |

Reexecução: A 28/28 e B 115/115; regressão Synesis 674 passed, 2 skipped na base `43f5af8` e na árvore atual, mesmos skips; A14 repetido (seção 4). CI e Windows: ver a PR.
