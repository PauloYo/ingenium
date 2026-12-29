# Nexus N0.4-B — Graph Management (experimento isolado)

Interface de gestão e CLI de laboratório sobre o [Graph Core](../graph_core/README.md) (Entrega A). Contrato
aprovado: [`docs/NEXUS-N0-B-GRAPH-MANAGEMENT.md`](../../../docs/NEXUS-N0-B-GRAPH-MANAGEMENT.md). Não é a CLI
de produção do Ingenium, nem um agente, registro ou política: é uma fronteira determinista para
inspecionar e manipular **uma** representação em memória. Nada aqui lê arquivos, resolve `resource_ref`,
chama modelo, usa rede ou executa texto.

## Uso

A partir da **raiz do repositório** (Windows e Linux; só biblioteca padrão, Python ≥ 3.14 do projeto):

```text
python -m experiments.nexus.graph_management            # grafo vazio
python -m experiments.nexus.graph_management --fixture  # fixture sintética da Entrega A
```

Com o ambiente travado: `uv run --locked python -m experiments.nexus.graph_management`.
Os comandos são lidos da entrada padrão (digitados ou por pipe; não há prompt nem dependência de TTY):

```text
python -m experiments.nexus.graph_management --fixture < experiments/nexus/graph_management/transcript/demo-fixture.in
```

PowerShell: `Get-Content <arquivo>.in | python -m experiments.nexus.graph_management`. A entrada é lida como bytes e
decodificada como UTF-8 por linha (BOM inicial tolerado); a saída é ASCII puro (`\uXXXX`), igual em qualquer console.

## Formato

Uma linha = um comando: `nome` seguido de **um** objeto JSON (opcional se o comando não tem argumentos). Linhas em
branco são ignoradas. JSON padrão estrito: sem chaves duplicadas, sem `NaN`/`Infinity`/`1e999`, sem campos extras ou
ausentes, sem coerção de tipos (`true` não é número, `"0.5"` não é número). Linha limitada a 65 536 caracteres.
`exit` e EOF encerram.

Cada comando produz **uma linha de saída**, um envelope JSON compacto com ordem de campos fixa:

```text
{"ok":true,"command":"node.add","result":{...}}
{"ok":false,"command":"node.add","error":{"code":"duplicate","message":"..."}}
```

`command` é `null` quando a linha não identifica um comando válido. Depois de um erro o processamento **continua** e o
grafo permanece exatamente como estava.

**Códigos de saída do processo:** `0` todos os comandos tiveram sucesso (ou nenhum foi dado); `1` ao menos um comando
devolveu erro (o processamento seguiu até EOF/`exit`); `2` uso incorreto dos argumentos do próprio programa.

### Códigos de erro

| Código | Significado |
|---|---|
| `empty_line` | linha vazia ou só com espaços; na API (`execute_line`) é um erro explícito, o CLI as ignora |
| `bad_encoding` | linha não é UTF-8 |
| `line_too_long` | mais de 65 536 caracteres |
| `unknown_command` | nome desconhecido |
| `bad_json` | argumentos não são um único objeto JSON estrito |
| `invalid_arguments` | campo ausente, extra, chave não-string ou tipo JSON errado (forma) |
| `invalid_input` | valor recusado pelo Graph Core (limites, vocabulário, tipo; mesmo significado de A) |
| `duplicate` · `not_found` · `conflict` | mesmos significados dos erros de A |

## Comandos

`resource_ref` é `null` ou `{"namespace": "...", "key": "..."}`; os limites e vocabulários (kinds, relações,
provenance) são os do Graph Core. `help` lista tudo isto com exemplos.

| Comando | Argumentos | Resultado |
|---|---|---|
| `help` · `exit` | — | lista de comandos e códigos · encerra |
| `node.add` | `node_id`, `kind`, `label`; opc. `description`, `metadata`, `resource_ref` | `{node}` |
| `node.show` | `node_id` | `{node}` |
| `node.list` | opc. `kind` | `{count, nodes}` por id |
| `node.update` | `node_id` + ao menos um de `label`, `description`, `metadata`, `resource_ref` | `{node}` |
| `node.remove` | `node_id` (sem arestas e sem ativação; sem cascata) | `{removed}` |
| `edge.add` | `source_id`, `target_id`, `relation_type`; opc. `provenance` (padrão `declared`) | `{edge}` |
| `edge.show` · `edge.remove` | `source_id`, `target_id`, `relation_type` | `{edge}` · `{removed}` |
| `edge.list` | — | `{count, edges}` por (origem, tipo, destino) |
| `node.neighbors` | `node_id`, `direction` (`incoming`/`outgoing`), opc. `relation_type` | `{node_id, direction, count, edges}` — um salto, sem recursão |
| `activation.set` | `activity_id`, `node_id`, `intensity` (0..1; 0 limpa) | `{activity_id, node_id, intensity, active}` |
| `activation.show` · `activation.clear` | `activity_id`, `node_id` | idem (clear é idempotente) |
| `activation.list` | `activity_id` | `{activity_id, count, records}` não nulos, por nó |
| `activity.list` · `activity.clear` | — · `activity_id` | `{count, activities:[{activity_id, records}]}` · `{activity_id, removed_records}` |
| `graph.summary` | — | `{nodes, edges, activities, activation_records}` |
| `graph.snapshot` | — | `{nodes, edges, activities:[{activity_id, records}]}` completo |

**Atualização:** `node_id` e `kind` são imutáveis (`kind`/`new_id` são recusados como campo desconhecido). Campos
omitidos são preservados; `metadata` é substituído por inteiro (`{}` limpa); `resource_ref: null` limpa;
`description` pode ser `""`. Patch vazio, nó inexistente e valores inválidos falham de forma atômica. Arestas,
ativações e índices não são tocados. Não há `edge.update` (remova e adicione).

**Ativação:** `active` é derivado (`intensity > 0`), nunca armazenado nem serializado no snapshot. Nada propaga: definir
ou consultar vizinhos não ativa ninguém.

## Observabilidade e complexidade

Resultados são cópias em tipos JSON simples; alterar um resultado ou a entrada depois não afeta o núcleo. Ordem
canônica de A: nós por id; arestas por (origem, tipo, destino); atividades por id; registros por nó; `metadata` por
chave. Sem timestamps, endereços ou ruído de inserção: estados equivalentes geram snapshots idênticos byte a byte.
Complexidade (n nós, e arestas, a atividades, k_i registros da atividade i, K = Σ k_i, d grau do nó). Os custos
abaixo incluem as ordenações do Graph Core e **não** há índice nem cache adicionado para reduzi-los:

| Comando | Custo |
|---|---|
| `node.add`/`show`/`update`/`remove`, `edge.add`/`show`/`remove`, `activation.set`/`show`/`clear` | O(1) (mais o tamanho dos campos) |
| `node.list` | O(n log n) |
| `edge.list` | O(n log n + e log e) |
| `node.neighbors` | O(d log d) |
| `activation.list` | O(k log k) |
| `activity.list` | O(a log a + K log K): ordena as atividades e copia/ordena os registros de cada uma só para contá-los |
| `graph.summary` | O(n + a log a + K log K): `edge_count` percorre as n adjacências e cada atividade é lida ordenada |
| `graph.snapshot` | O(n log n + e log e + a log a + K log K) mais o tamanho da saída; **só quando pedido** |

## Arquitetura e fronteira

```text
entrada → cli.py (linhas, UTF-8, envelope) → management.py (forma dos argumentos, tradução de erros) → Graph Core
```

- `management.py`: tabela de comandos e validação de *forma*; invariantes continuam no Graph Core, que é a única
  autoridade. Usa só a API pública do núcleo (nenhum acesso a atributos privados).
- `cli.py`: adaptador fino por linha. Não mantém estado além de um `Graph` por processo (vive e morre com ele).
- Mudança em A: **uma** operação nova, `Graph.update_node` (+ sentinela `UNSET`), pois substituir o `Node` imutável
  exige acesso ao índice interno. Sem remover/readicionar nó. Nenhum outro arquivo de A alterado; testes de A intactos.
- `__init__.py` fica sem importações de propósito (o pytest o coletaria como pacote de nível superior e quebraria o
  import relativo do núcleo). Importe `experiments.nexus.graph_management.management` / `.cli`.

## Limitações conhecidas

- Um grafo por processo; sem persistência, sem importar snapshot, sem concorrência entre processos.
- Sem busca recursiva, propagação, inferência, descoberta ou resolução de referências (fora de B por contrato).
- Sem edição de aresta; `node.remove` nunca limpa em cascata.
- Todo o grafo cabe em memória; A14 mostra que o grafo custa mais memória que um dicionário plano.
- Linha limitada a 65 536 caracteres; valores seguem os limites do Graph Core (ex.: label 80, descrição 200).
- Validado por mim apenas em Linux; Windows depende da CI da PR e da validação do mantenedor.

## Testes e validação

```text
python -m pytest experiments/nexus -q                            # A (separado) e B
python experiments/nexus/graph_management/validate.py            # B01–B13, A01–A12, regressão e A14 repetido
```

Testes de B: `tests/test_management_basic.py` (B01–B08), `tests/test_management_cli.py` (B09–B11), `tests/test_management_review.py` (ajustes da revisão: linha vazia na API, chamadas estruturadas malformadas, falha de ambiente no `validate.py`). B12/B13 são
cobertos por `validate.py` (commit-base exato do merge de A `43f5af8`, worktree limpa, mesmo ambiente) e pelo
[relatório](RELATORIO.md). Transcrições reprodutíveis: `transcript/*.in` com saída esperada `*.out`, reexecutadas
byte a byte por `test_b10_documented_transcript_replays_exactly`.
