# Nexus N0.4-A — Graph Core

Experimento isolado da Entrega A do Nexus. Contrato e protocolo de aceitação aprovados:
[`docs/NEXUS-N0-A-GRAPH-CORE.md`](../../../docs/NEXUS-N0-A-GRAPH-CORE.md). Relatório técnico:
[`RELATORIO.md`](RELATORIO.md). Tudo aqui é **escolha experimental**, não decisão final de
arquitetura. Nada em `src/` importa este pacote e este pacote não importa nada de `src/`.

Só biblioteca padrão. Sem banco, persistência, CLI, modelo, rede, descoberta, propagação de
ativação, planejador nem execução de capacidades. Gerenciamento (B) e ativação seletiva (C) ficam
fora.

## Estruturas

* `Graph`: `_nodes` (id → `Node`), `_out` e `_in` (id → {(tipo, outro id) → `Edge`}), `_act`
  (atividade → {nó → intensidade > 0}) e `_act_by_node` (nó → atividades) para recusar remoção de
  nó em O(1). Mapas e conjuntos comuns; nenhuma dependência.
* `Node` (imutável): `node_id`, `kind`, `label`, `description`, `metadata` (somente leitura),
  `resource_ref`.
* `ResourceRef(namespace, key)` (imutável): referência **inerte**. Nunca é resolvida, lida,
  chamada ou executada; não concede acesso.
* `Edge` (imutável): `source_id`, `target_id`, `relation_type`, `provenance`. Chave
  `(origem, tipo, destino)`: pode haver tipos distintos entre o mesmo par.

## Regras e limites (`graph_core.LIMITS`)

| Item | Regra |
| --- | --- |
| `node_id`, `activity_id`, kind | `str` exata, 1–64 caracteres, regex `[A-Za-z0-9][A-Za-z0-9_.:-]*`, sensível a maiúsculas; inválido é rejeitado, nunca normalizado. Nunca derivado de label, conteúdo, ativação ou posição |
| `kind` | vocabulário do grafo; padrão `domain`, `capability`, `concept`; extensível via `Graph(kinds={...})` |
| `label` | 1–80 caracteres; `description` 0–200; sem caracteres de controle |
| `metadata` | até 8 entradas `str→str`; chave 1–32, valor 0–128; copiada na entrada |
| `resource_ref` | `(namespace, key)`; namespace `[a-z][a-z0-9_]*` até 32; key opaca até 128, sem controle |
| `relation_type` | fechado: `belongs_to`, `depends_on`, `provides_context_to` |
| `provenance` | fechada: `declared` (padrão), `fixture` |
| intensidade | `int` ou `float` exatos (não `bool`, `Decimal`, `Fraction`…), finita, em [0, 1] |

Tipos `str` são exatos: subclasses são recusadas, pois poderiam sobrescrever `__eq__`/`__hash__`.

## API

```python
from graph_core import Graph, ResourceRef
g = Graph()
g.add_node("domain:arquivos", "domain", "Arquivos")
g.add_node("cap:ler_arquivo", "capability", "ler arquivo",
           metadata={"origem": "exemplo"}, resource_ref=("capability", "ler_arquivo"))
g.add_edge("cap:ler_arquivo", "domain:arquivos", "belongs_to")
g.outgoing("cap:ler_arquivo", "belongs_to")      # (Edge, ...)  um salto, ordenado
g.set_activation("pedido-1", "cap:ler_arquivo", 0.7)
g.get_activation("pedido-2", "cap:ler_arquivo")   # 0.0: atividades são independentes
```

Nós: `add_node`, `get_node`, `has_node`, `nodes(kind=None)`, `remove_node`, `len(g)`.
Arestas: `add_edge`, `get_edge`, `remove_edge`, `outgoing`, `incoming`, `edges()`, `edge_count`.
Ativação: `set_activation`, `get_activation`, `is_active`, `clear_activation`, `clear_activity`,
`activations(activity)`, `activities()`.

## Semântica de erros

Todas as falhas são exceções explícitas (`graph_core.errors`); nada é inventado ou ignorado em
silêncio. Cada operação valida tudo antes de alterar estado, então **uma operação inválida não
altera o grafo**.

| Exceção | Quando |
| --- | --- |
| `InvalidInputError` (também `ValueError`) | tipo, formato, limite, vocabulário, valor de intensidade ou aresta para o próprio nó |
| `DuplicateError` | nó ou aresta já existente |
| `NotFoundError` (também `LookupError`) | nó, aresta ou endpoint inexistente |
| `ConflictError` | `remove_node` com arestas incidentes ou ativação registrada |

Remoção nunca faz cascata: arestas e ativações precisam ser removidas explicitamente antes do nó.
Remover ou alterar o grafo nunca toca o recurso referenciado.

## Ativação

Intensidade 0 = inativo (não há registro); > 0 = ativo, **derivado** (`is_active`), nunca
armazenado separadamente. `set_activation(..., 0)` equivale a limpar. Atividades sem registros
deixam de existir (`activities()`), logo `clear_activity` e `clear_activation` limpam tudo. Ativar
um nó não propaga a vizinhos, não autoriza nem dispara nada. Isolamento entre atividades é lógico
e sequencial; segurança entre threads está fora de escopo.

## Complexidade (n nós, d grau do nó, k registros da atividade)

`add_node`, `get_node`, `has_node`, `add_edge`, `get_edge`, `remove_edge`, `remove_node`,
`set/get/clear_activation`: O(1) (mais o tamanho dos campos, limitado). `outgoing`/`incoming`:
O(d log d) pela ordenação determinista. `nodes()`: O(n log n). `edges()`: O(e log e).
`activations`: O(k log k). `clear_activity`: O(k).

## Como rodar

Ambiente de referência: Python 3.14, `uv sync` (D-006). A partir da raiz do repositório:

```
python -m pytest experiments/nexus/graph_core/tests            # testes A01–A12 (28)
python experiments/nexus/graph_core/validate.py                # A01–A14 + regressão (base medida em origin/main) + benchmark
python experiments/nexus/graph_core/benchmark.py [diretório]   # só o benchmark A14
```

Os resultados vão para `results/`. Os testes do Graph Core rodam num comando separado do da
regressão (`python -m pytest tests`), para não misturar as contagens.

## Mapa dos critérios

| Critério | Onde |
| --- | --- |
| A01–A04 | `tests/test_graph_core_structure.py` |
| A05–A08 | `tests/test_graph_core_edges.py` |
| A09–A11 | `tests/test_graph_core_activation.py` |
| A12 | `tests/test_graph_core_isolation.py` (imports permitidos + sonda de auditoria em processo limpo) |
| A13 | `validate.py` (suíte da Synesis + verificação de arquivos de produção) |
| A14 | `benchmark.py` (protocolo congelado no cabeçalho do arquivo) |

## Limitações conhecidas

Ver `RELATORIO.md`: em memória e sem persistência; sem travessia recursiva; sem política de
aciclicidade por tipo; o benchmark foi medido num ambiente Linux com Python 3.14.6, não no
ambiente de referência Windows.
