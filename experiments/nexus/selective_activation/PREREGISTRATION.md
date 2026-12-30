# Pré-registração — Nexus N0.4-C (Selective Activation)

Congelada **antes** de escrever ou executar a política (commit anterior a `activation.py`). Contrato:
[`docs/NEXUS-N0-C-SELECTIVE-ACTIVATION.md`](../../../docs/NEXUS-N0-C-SELECTIVE-ACTIVATION.md) (aprovado por Paulo em 2026-12-30,
critérios C01–C12 sem alteração). Linha de base: `531d9eaeeefb099d1e3c09776444cf9f68ddda1a` (merge da PR #19).

## O que está congelado

| Item | Onde | SHA-256 |
|---|---|---|
| Fixture FX (A, 17 nós, 16 arestas) | `fixtures.build_fx_graph` | `969ce0c60fb010bae26719880bcfe2e51768ed038b1a08fb8d0afd0913efab07` |
| Topologia LAB (68 nós, 82 arestas) | `fixtures.build_lab_graph` | `b99402cb340214adc64597f08f70241ef618d1d872cf028155454a157919e1ca` |
| 12 cenários rotulados + 2 verificações diretas | `scenarios.py` | `df9e514f7d228ca0929b151e791c1e04f88668e5d4ba3c771a6ddf18d1e35f97` |
| Política (tabela de atenuação, limites padrão) | contrato, seção "Candidate policy" | — |

Um teste (`test_c09_*`) recalcula esses hashes; qualquer divergência falha. Rótulos (`gold`) descrevem o que a **tarefa**
exige, não o que as relações alcançam; as justificativas estão em cada cenário de `scenarios.py` (`rationale`).

## LAB — topologia sintética (inerte)

6 domínios (`billing`, `inventory`, `reporting`, `messaging`, `archive`, `shared`), 5 conceitos, 17 capacidades nomeadas e
um hub denso de 40 capacidades genéricas em `domain:shared`. Cobre: caminhos multi-domínio; **link enganoso**
(`email_search depends_on supplier_lookup`, marcado como legado/obsoleto na metadata do nó); **ciclos** de 2
(`stock_query` ⇄ `supplier_lookup`) e de 3 (`summary_text → chart_render → export_csv → summary_text`); **nós de mesmo rótulo**
("Lookup" em `invoice_lookup`, `supplier_lookup`, `archive_lookup`); **hub denso** (`domain:shared`, 43 arestas incidentes);
**região desconectada** (`domain:archive`, `archive_*`, `concept:retention`); `concept:confidential` liga-se a quase tudo
(ligação ampla sem relevância).

## Cenários

| ID | Divisão | Grafo | Sementes | Cobre | Gold |
|---|---|---|---|---|---|
| D01 | dev | FX | domain:arquivos | um salto | 5 capacidades de arquivos |
| D02 | dev | LAB | cap:email_send | múltiplos saltos | email_send, template_fill, invoice_lookup |
| D03 | dev | LAB | domain:inventory | semente incorreta | invoice_lookup, payment_status, tax_calc |
| D04 | dev | LAB | cap:stock_query | ciclo | stock_query, supplier_lookup |
| D05 | dev | FX | domain:conhecimento | sem recurso relevante | (vazio) |
| D06 | dev | LAB | invoice_lookup 1000 + supplier_lookup 400 | sementes ambíguas | invoice_lookup, payment_status |
| R01 | reservado | LAB | cap:report_build | entre domínios | report_build, stock_query, payment_status |
| R02 | reservado | LAB | cap:export_csv | ciclo de 3 | export_csv, summary_text, chart_render |
| R03 | reservado | LAB | domain:shared + concept:audit_trail | hub / orçamento | shared_audit |
| R04 | reservado | LAB | cap:email_search | caminho enganoso | email_search |
| R05 | reservado | LAB | (nenhuma) | semente ausente | tax_calc |
| R06 | reservado | FX | analisar_projeto + consultar_git | entre domínios, várias sementes | analisar_projeto, consultar_git, listar_pasta |

Diretas (separadas): X01 (FX: `ler_arquivo`, `listar_pasta`), X02 (LAB: `tax_calc`).

## Métricas e regras de relato (fixas)

Por caso: ids devolvidos (≤ K = 5), esperados, TP/FP/FN, nº de candidatos, precision@K = TP/|devolvidos| (N/A se nenhum devolvido),
recall@K = TP/|gold| (N/A se gold vazio), sucesso por conjunto exato (devolvidos = gold), `unresolved`, `partial`, modo e contagens
de trabalho. "Sem resultado correto" (gold vazio e nada devolvido) é relatado à parte; N/A nunca vira zero nem é excluído em
silêncio. Desenvolvimento e reservado são relatados separados, com agregado (micro: soma de TP/FP/FN; macro: média dos valores
definidos e quantos N/A) e por caso. Casos reservados só entram na rodada final; nenhuma política é ajustada depois de vê-los.
Sem limiar de melhoria: resultado negativo é resultado.

## Histórico de mudanças

| Data | Mudança | Motivo |
|---|---|---|
| 2026-12-30 | Criação (versão 1) | Congelamento antes da implementação |
