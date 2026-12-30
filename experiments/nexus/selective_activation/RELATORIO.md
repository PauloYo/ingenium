# Nexus N0.4-C — Relatório técnico (Selective Activation)

Contrato aprovado por Paulo em 2026-12-30 ([`NEXUS-N0-C-SELECTIVE-ACTIVATION.md`](../../../docs/NEXUS-N0-C-SELECTIVE-ACTIVATION.md), C01–C12 sem alteração).
Linha de base: `531d9eaeeefb099d1e3c09776444cf9f68ddda1a` (merge da PR #19). Evidência: [`results/`](results/) (validação, avaliação, benchmark).
**Estado:** implementado e validado no Linux (Python 3.14.6); CI Windows verde no commit original e revisão arquitetural REV-C01..C06 atendida (seção 8). Faltam nova CI Windows, revisão arquitetural e a validação limpa de Paulo no Windows; **sem merge** e sem D.

## 1. Resultado em uma linha

A política cumpre C01–C11 e C12 está relatado, mas **o multissalto não provou superioridade**: ele recupera mais itens exigidos
(recall maior) ao custo de muito mais candidatos irrelevantes (precisão menor) e de 2,7 a 7 vezes mais tempo por consulta que o seletor de um
salto. O resultado é um achado válido, sem ajuste posterior.

## 2. Critérios (Linux, `results/validation-20261230-145918.md`, commit `68daf63`)

| Critério | Resultado | Evidência |
|---|---|---|
| C01 caminho direto, vazio, sem inferência | PASS | 16 testes |
| C02 valores à mão, direção/proveniência, atenuação, limiar | PASS | 9 testes |
| C03 multissalto, domínios/conceitos, rótulos iguais, desconectado, ciclos, máximo (não soma), estado por profundidade | PASS | 7 testes |
| C04 determinismo (inserção invertida, empates, rastro × arestas reais) | PASS | 6 testes |
| C05 fronteiras de salto/limiar/K/expansões/arestas, hub, parcialidade | PASS | 24 testes |
| C06 entradas inválidas sem mutação | PASS | 28 testes |
| C07 somente leitura, publicação em atividade nova, limpeza só dela | PASS | 19 testes |
| C08 braços equivalentes; grafo × plano idênticos em todo cenário | PASS | 52 testes |
| C09 pré-registro congelado, métricas e relato completos | PASS | 8 testes + avaliação |
| C10 inerte, sem produção/LLM/rede/arquivo/execução, demo determinista | PASS | 4 testes |
| C11 A/B intactos, só `docs/` e `experiments/nexus/`, regressão | PASS | A 28, B 115, Synesis 674 passed/2 skipped = base `531d9ea` (mesmos skips) |
| C12 benchmark descritivo | REPORTADO | `results/benchmark/` |

Total do pacote C: 176 testes; `pytest experiments/nexus` = A 28 + B 115 + C 176 = 319.

## 3. Decisões de interpretação (onde o contrato deixou margem)

1. **Estados dominados:** além de "melhor chegada por (nó, profundidade)", um estado é descartado se o mesmo nó já foi visitado com força ≥
   e profundidade ≤ (não pode render nada novo). Contado em `pruning.dominated_or_stale`.
2. **Semente abaixo do limiar** (ex.: 100 com mínimo 200): aceita como entrada válida, não propagada, contada em `pruning.threshold`; o resultado sai `unresolved`.
3. **Parcialidade:** ao esgotar o orçamento, o restante da fronteira é pontuado (não expandido) e o resultado vem `partial` com a razão.
   Estados já calculados não são jogados fora arbitrariamente.
4. **Alvos diretos:** ordenados por `node_id` (todos com força 1000); 0 alvos = `unresolved`/`empty_input`.
5. **Publicação:** recusa resultado parcial, sem candidato elegível, malformado ou atividade já com registros; resultado direto é publicável.
6. **Flat:** `FlatAdjacency` varre a lista inteira a cada expansão e ordena igual ao grafo; o trabalho físico fica em `physical`, fora da comparação lógica.

## 4. Avaliação de relevância (C09; `results/evaluation/`)

12 cenários rotulados (6 dev, 6 reservados) e 2 verificações diretas, congelados antes da implementação (hashes em `PREREGISTRATION.md`,
verificados por teste). K = 5; sem ajuste da política depois dos resultados.

| Divisão | Braço | Precisão micro | Recall micro | Conjunto exato | Parciais |
|---|---|---|---|---|---|
| dev | one_hop | 0,62 | 0,67 | 2/6 | 0 |
| dev | multihop (grafo = plano) | 0,52 | 0,80 | 1/6 | 0 |
| reservado | one_hop | 0,60 | 0,75 | 2/6 | 0 |
| reservado | multihop (grafo = plano) | 0,40 | 0,83 | 0/6 | 1 (R03) |

Falhas relatadas (todas em `results/evaluation/*.md`):
- **D03 (semente errada) e R05 (sem semente):** nenhum braço corrige entrada ruim; recall 0, como esperado de um seletor que não interpreta linguagem.
- **D05 (sem recurso relevante):** a política não sabe responder "nada serve": devolve candidatos mesmo assim (0 resultados corretos "sem resultado" em todos os braços).
- **R03 (hub de 40 capacidades):** empates em 750 e ordem por ID mostram `shared_001..005`; o alvo `shared_audit` não aparece; o multissalto fica parcial (`expansion_budget`).
- **R04 (link legado):** multissalto devolve 4 itens irrelevantes via `supplier_lookup`; o um salto devolve 1.
- Onde o multissalto ajudou: D02, D06 e R02 recuperam o que falta ao um salto (recall 1,00), com 2–3 candidatos extras; em D04, R01 e R06 o um salto já tinha tudo e o multissalto só acrescentou ruído.
- `full_catalogue` (referência, não concorrente): recall 1,00 com precisão 0,04–0,06; não prova custo de leitura equivalente nem escolha correta por um modelo.
- **Honestidade do protocolo:** os testes de C08 executam as entradas dos cenários reservados para afirmar equivalência grafo × plano, sem olhar métricas;
  as métricas reservadas só foram vistas na validação final, após o congelamento. Nada foi alterado depois.

Recomendação (conforme o contrato, resultado negativo): reformular antes de D, por exemplo um seletor de um salto com extensão apenas por `depends_on`,
com nova pré-registro e **novos casos reservados**; não ajustar percentuais sobre estes casos.

## 5. Custo grafo × lista plana (C12; Linux, 30 repetições + 3 de aquecimento, 20 consultas, semente 20261230)

Latência mediana em µs por consulta (Q1–Q3 em `results/benchmark/`). Descritivo; sem alegação de economia de tokens ou de ganho de inteligência.

| N elegíveis (nós/arestas) | um salto (grafo) | multissalto grafo | multissalto plano | razão plano/grafo (mediana) | memória grafo × plano (KiB) |
|---|---|---|---|---|---|
| 11 (13/18) | 92 | 248 | 236 | 0,92 | 13,1 × 4,8 |
| 50 (60/87) | 112 | 562 | 655 | 1,18 | 56,7 × 19,2 |
| 100 (120/176) | 93 | 466 | 604 | 1,41 | 115,0 × 37,9 |
| 500 (600/850) | 94 | 660 | 2436 | 3,61 | 544,8 × 181,0 |

Resultados lógicos idênticos nos dois (todos os tamanhos). Em N pequeno a diferença está dentro da dispersão; a vantagem do índice aparece a partir de
N ≈ 100 e cresce com N (a lista plana varre 20 740 arestas por consulta em N = 500 contra 0 do índice); o Graph ocupa ~3× a memória dos dados planos e ~1,5–2× a preparação, mas essa diferença é TOTAL (validação/cópia de metadata, tabelas de nós e índices), não atribuível só ao índice (ver Revisão 1).
Ressalvas: ambiente único, topologia sintética de grau baixo (médio ≈ 2,9, máximo ≤ 24), sem hubs extremos; "materializadas" iguala "avaliadas" porque as
expansões vistas não foram truncadas no meio.

## 6. Limitações conhecidas

- A API pública de A materializa todas as arestas do nó: o orçamento limita pontuação, não esse custo (reportado). Uma API de adjacência limitada é questão de design futura.
- Rastros completos tornam a saída grande (~20–28 KB por consulta no multissalto); não é medida de tokens.
- Percentuais e limites são hipóteses não calibradas; nenhuma decisão de produção. NX-H03 só avança por aceite de Paulo; NX-H04 e demais seguem hipóteses.
- Fixtures sintéticas pequenas e rótulos de um único autor (a mesma sessão desenhou fixtures, gold e política, embora o gold tenha sido congelado antes).

## 7. Como validar no Windows

Clone limpo do commit da PR (sem arquivos não rastreados), com o ambiente de referência (Python 3.14.10, uv 0.13.7):

```text
uv sync --locked
uv run --locked python experiments/nexus/selective_activation/validate.py --out <pasta fora do repositório>
```

Espera-se C01–C11 PASS e C12 REPORTED, Synesis `674 passed, 2 skipped` igual à base. Rodar fora do clone evita sujá-lo (a saída vai para `--out`).

## 8. Revisão 1 — parecer arquitetural de `2dd11a05` (2026-12-30)

Atendida sem tocar em critérios, política, percentuais, gold, cenários ou pré-registro. A rodada original fica preservada em
`results/` (validação `…145918`, avaliação, benchmark); a reexecução está em `results/revisao-1/`.

| Item | Correção |
|---|---|
| REV-C01 (C01/C06) | O K da descoberta não trunca mais o caminho direto: todo alvo conhecido válido (até 5) é devolvido; teste com `top_k` 1, 2 e 5 e 5 alvos. |
| REV-C02 (C07) | `publish` agora valida o envelope inteiro contra o grafo atual: `config` revalidada, término coerente, `eligible_reached`, candidatos não vazios, ordem/rank/força iguais aos ativados elegíveis (recalculados, sem confiar em `eligible`), `resource_ref` igual ao atual, intensidade `float` exata (rejeita `True`), nó removido/referência alterada recusados, direto exige 1000. Tudo antes de qualquer escrita. Pressuposto documentado: topologia estável entre cálculo e publicação. O payload forjado do parecer agora é rejeitado. Sem persistência nem autorização de execução. |
| REV-C03 (C05) | Teste de orçamento de arestas corrigido: com profundidade 1, orçamentos 1 e 2 são completos; novos casos de fronteira com profundidade total (1–3 parcial, 4–5 completo). |
| REV-C04 (C08/C12) | `FlatAdjacency.incident` passa a coletar entradas e saídas numa única passagem (mesmo algoritmo e ordem); a contagem física (`len(lista)` por expansão) já correspondia a uma passagem e fica coberta por teste de contagem conhecida. A diferença de memória/preparação passou a se chamar `graph_minus_flat_bytes` e documenta que não é atribuível só ao índice. |
| REV-C05 (C12) | `--repetitions` < 30 é smoke: C12 = NOT RUN (função `c12_verdict`, com teste); as consultas concretas por tamanho entram no JSON bruto (`query_set`). Workload e rótulos inalterados. |
| REV-C06 (governança) | Os quatro commits de aprovação da #20 (`5a71690`) foram incorporados por merge; STATUS/FOUNDATIONS/contrato resolvidos mantendo o texto aprovado e acrescentando só o estado da implementação. O contrato ficou idêntico ao da #20. |

**Mesmos resultados da rodada original?** Sim para a relevância: o conteúdo da avaliação C09 reexecutada é **idêntico** (JSON comparado por igualdade; mesmos candidatos, métricas,
falhas e parcialidades; verificado por comparação dos JSON). Validação Linux: 202 testes de C (A 28, B 115), C01–C11 PASS, C12 REPORTED, Synesis 674/2 igual à base.

**Benchmark v2** (`results/revisao-1/benchmark/`, mesmos tamanhos, semente e consultas; ambiente menos carregado que na v1, então os tempos absolutos caíram em todos os braços e
só as razões são comparáveis): razão plano/grafo mediana 0,89 (N=11), 1,08 (50), 1,29 (100) e 2,75 (500), contra 0,92, 1,18, 1,41 e 3,61 na v1. A conclusão qualitativa não muda
(o índice só compensa a partir de N ≈ 100 neste workload), mas a vantagem em N = 500 é menor com a varredura de passagem única. Resultados lógicos idênticos entre grafo e plano em todos os tamanhos.
