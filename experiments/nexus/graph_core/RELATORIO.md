# Nexus N0.4-A — Graph Core: relatório técnico

Para revisão arquitetural. Nada aqui foi aceito, adotado ou validado pelo responsável; as escolhas
são do experimento (ver `docs/NEXUS-N0-A-GRAPH-CORE.md`). Sem merge e sem avanço para a Entrega B.

## 1. Resultado

| Critério | Resultado | Evidência |
| --- | --- | --- |
| A01–A12 | **PASS** | 28 testes em `tests/` (um ou mais por critério, nomeados `test_aNN_*`) |
| A13 | **PASS** | A suíte da Synesis (`pytest tests`) é rodada no mesmo ambiente na árvore atual e numa cópia limpa de `origin/main` (`85dbb5d`, `git worktree`). Linux: 674 passed, 2 skipped nas duas; motivos dos skips idênticos e lidos de `-rs` (junctions só existem no Windows; grupo s0 não instalado). Nenhum arquivo de `src/`, `tests/`, `pyproject.toml`, `uv.lock`, `.python-version` ou `.github/` alterado |
| A14 | **Reproduzido e reportado** | `results/benchmark-20261229-134443.{json,md}` (tempos brutos incluídos) |

Veredito por critério, ambiente, comandos e arquivos alterados: `results/validation-20261229-134443.{json,md}`.
Não houve falha nem critério enfraquecido.

## 2. Evidências reproduzíveis

Commit validado: `6fa9052be2549c3d6e4cc4e443a83fe72aabb213` (código; os arquivos de resultados foram adicionados depois, em commit seguinte).
Ambiente: Linux x86_64 (contêiner), **Python 3.14.6** (o de referência é 3.14.10 no Windows, D-006:
o build 3.14.10 não estava disponível aqui), pytest 9.1.1, psutil, venv comum em vez de `uv sync`
(a versão exigida do uv, 0.13.7, não estava instalada).

```
python -m pytest experiments/nexus/graph_core/tests     # 28 passed
python experiments/nexus/graph_core/validate.py         # A01–A14, regressão e benchmark
python -m pytest tests                                  # regressão separada (Linux: 674 passed, 2 skipped)
```

Como A12 é provado: (a) um teste lê o AST dos quatro módulos do núcleo e só admite imports
puros da biblioteca padrão (`math`, `re`, `dataclasses`, `types`, `typing`, `collections.abc`);
(b) um processo limpo (`python -I`) importa o pacote, instala um *audit hook* e exercita o grafo
inteiro com referências aparentemente executáveis (`__import__('os').system('touch …')`,
`touch …`, caminho de arquivo). Nenhum evento de rede, subprocesso, `exec`/`compile`, import ou
acesso a arquivo ocorre, o arquivo sentinela não é criado e nenhum módulo de produção ou de rede é
carregado. Foi verificado à parte que o hook de fato captura `open`, `exec`, `compile` e
`subprocess.Popen`.

## 3. Benchmark A14 (descritivo)

Protocolo congelado no cabeçalho de `benchmark.py` antes da primeira medição e não ajustado depois:
tamanhos 11, 50, 100, 500; semente 20261229; 3 arestas por nó (33, 150, 300 e 1.500 arestas
reais, contagens conferidas por `validate.py`); 3 repetições de aquecimento descartadas e 30
medidas; relógio `perf_counter_ns` com coleta de lixo desligada; mediana, quartis, mín., máx. e
desvio-padrão; memória por `tracemalloc` em passada separada.

Mediana por operação em µs (quartis Q1–Q3 no arquivo de resultados):

| Carga | N=11 | N=50 | N=100 | N=500 |
| --- | --- | --- | --- | --- |
| construção (por nó ou aresta) | 4,13 | 5,32 | 5,26 | 5,15 |
| `get_node` | 0,56 | 0,35 | 0,30 | 0,22 |
| `outgoing` (um salto) | 2,64 | 2,14 | 1,96 | 1,86 |
| `incoming` (um salto) | 3,28 | 2,14 | 2,04 | 1,90 |
| `set_activation` | 3,09 | 1,85 | 1,73 | 1,49 |
| `get_activation` | 2,11 | 1,18 | 1,12 | 1,01 |
| `clear_activity` (por registro) | 1,31 | 0,44 | 0,30 | 0,19 |

Memória aproximada: 1,4–1,6 KiB por nó (17 KiB para 11 nós, 707 KiB para 500), cerca de 6 vezes
um dicionário plano de tuplas com os mesmos descritores (2,9 e 114,5 KiB); ativar todos os nós
acrescenta 3,5 KiB (N=11) a 131 KiB (N=500).

Leitura honesta e limites:

* Todas as operações custam microssegundos; o custo é irrelevante para um catálogo de 11 itens. O
  que se mede é overhead em relação a um dicionário plano (consulta de nó ~1,5 a 2,5 vezes mais
  lenta e memória ~6 vezes maior). Não há ganho a alegar na Entrega A, e nenhum é alegado.
* O ruído do ambiente é grande: três execuções do mesmo código neste contêiner deram, para a
  construção em N=100, 2,66, 5,00 e 5,26 µs por item (a primeira e a segunda foram descartadas da
  PR por serem de versões anteriores; só a última está arquivada). Diferenças de até 2x entre execuções
  não são sinal. Os números são comparáveis só dentro de uma execução, e não substituem a medição
  no ambiente de referência Windows (`validate.py` a repete com um comando).
* Os tempos por operação diminuem com N principalmente por amortização de custos fixos e do
  cache da CPU em cargas pequenas; não indicam complexidade melhor que O(1).
* A parte de memória por `tracemalloc` só conta alocações Python rastreadas.

## 3b. Correções da revisão arquitetural (REV-A01 a REV-A04)

| Item | Causa | Correção |
| --- | --- | --- |
| REV-A01 | No Windows do mantenedor, 26/27 passaram. A sonda do A12 punha o caminho do arquivo sentinela (no `%TEMP%`, longo) dentro da key da referência, que passou do limite de 128 caracteres e foi corretamente rejeitada | A sonda roda com `cwd` num diretório temporário próprio e usa o nome relativo `sentinel.flag`, então o tamanho da referência não depende do caminho. O limite de 128 e o rigor do teste ficam como estavam (o teste continua provando que nada executa, que nenhum evento de auditoria ocorre e que o sentinela não é criado) |
| REV-A02 | `math.isfinite(10**400)` levantava `OverflowError` em vez de `InvalidInputError` | Inteiros são comparados com 0 e 1 por aritmética inteira, sem converter para float. Novo teste `test_a09_huge_integers_rejected_as_invalid_input` (±10^400, ±2^1024, 10^10000, ±2^63, 2, -1, com verificação de que o estado não muda; 0 e 1 seguem válidos). Total: 28 testes |
| REV-A03 | A linha de base era um número fixo (674/2 e os motivos dos skips no Linux), inválida no Windows, onde os skips diferem | `validate.py` mede a linha de base no mesmo ambiente: roda `pytest tests -rs` numa cópia limpa de `origin/main` (git worktree, removida ao final) e na árvore atual, e compara passados (não pode diminuir), falhas/erros (zero) e os motivos reais dos skips (idênticos). Cada resultado grava comando, resumo, plataforma, commit-base e motivos |
| REV-A04 | Falhas de Git e de Pytest podiam passar despercebidas (saída ignorada, código de retorno não verificado) | `sh()` levanta `StepError` em código diferente de zero ou falha ao executar; o `git fetch` é obrigatório; os testes do Graph Core são inválidos se o código de saída for diferente de 0, houver erro de coleta, setup, teardown, skip ou nenhum teste; o resumo do pytest da regressão precisa ser reconhecido e os skips precisam ter motivo legível. Todo passo roda sob `_guard`: exceção vira `FAIL` registrado, nunca sucesso, e o código de saída é diferente de 0 se qualquer critério não for PASS/REPORTED. Verificado com testes negativos manuais (ref Git inexistente, teste falhando) |

Evidência do Windows: o resultado do mantenedor (26/27 antes da correção) é o dele; o resultado
do Windows após as correções virá da CI da PR e de nova execução dele. Não foi medido por mim.

## 4. Decisões de implementação

* **ID**: `str` exata de 1 a 64 caracteres, `[A-Za-z0-9][A-Za-z0-9_.:-]*`, sensível a maiúsculas,
  rejeitada e nunca normalizada; subclasses de `str` são recusadas (poderiam sobrescrever
  `__eq__`/`__hash__`). Permite ids como `cap:ler_arquivo`.
* **Kinds**: vocabulário por grafo, padrão `domain`/`capability`/`concept`, extensível pelo
  construtor. **Relações**: vocabulário fechado de três tipos, como no contrato; **proveniência**:
  `declared` ou `fixture`.
* **Metadata** (até 8 pares `str→str`) e **referências** são validadas e copiadas na entrada;
  `metadata` é devolvida como `MappingProxyType` sobre uma cópia privada, e `Node`, `Edge` e
  `ResourceRef` são dataclasses imutáveis.
* **Referência** `(namespace, key)`: o namespace tem forma restrita; a key é opaca (texto limitado,
  sem caracteres de controle) justamente para poder carregar texto "aparentemente executável"
  sem que ele seja interpretado.
* **Ativação**: só `int`/`float` exatos (recusa `bool`, `Decimal`, `Fraction`, complexos), finitos, em [0,1].
  Intensidade 0 remove o registro, então "ativo" é sempre derivado (`> 0`) e a recusa de remoção
  de nó se baseia apenas em registros não nulos. Atividades sem registros deixam de existir.
* **Atomicidade**: toda operação valida antes de alterar; testes comparam um *snapshot* completo
  antes e depois de cada falha.
* **Ordem determinista**: nós por id; arestas por (tipo, outro id). O custo é a ordenação em
  `outgoing`/`incoming`/`nodes`, documentada como O(d log d) e O(n log n).
* **Índices**: adjacência de saída e de entrada, mais um índice nó→atividades para a recusa de remoção em O(1).
* **Alternativas descartadas**: lista de arestas (consulta O(e)); chave de aresta sem tipo
  (impediria dois tipos entre o mesmo par); armazenar o booleano de ativo (poderia divergir da
  intensidade); remoção em cascata (proibida pelo contrato); biblioteca de grafos externa (fora de escopo).

## 5. O que foi deliberadamente não implementado

Persistência, banco, CLI, UI, chamada de modelo, descoberta de recursos, travessia recursiva ou
transitiva, propagação de ativação, planejador, execução ou resolução de capacidades,
segurança entre threads, gerenciamento (B), ativação seletiva (C), integração com a Synesis (D),
avaliação comparativa (E) e qualquer hipótese de `NEXUS-HYPOTHESES.md`.

## 6. Limitações e pontos para a revisão

1. A validação local foi feita em Linux com Python 3.14.6. A CI do repositório roda `pytest` na raiz no Windows e inclui os testes do Graph Core; a rodada completa de `validate.py` no Windows de referência (3.14.10) cabe ao mantenedor.
2. Os testes do Graph Core ficam em `experiments/nexus/graph_core/tests/` e são coletados também
   pelo `pytest` da raiz (não há configuração que os exclua). A regressão da Synesis usa
   `pytest tests`, separada, para manter a contagem comparável com a linha de base.
3. A fixture espelha só os nomes e a partição por domínio do registro (11 capacidades em 4
   domínios), congelados à mão; não há teste que compare com o registro real, de propósito, para
   não importar `src/`. Se o registro mudar, a fixture não acompanha sozinha.
4. As relações `depends_on` e `provides_context_to` da fixture são ilustrativas, declaradas à mão.
5. A política de aciclicidade por tipo de relação segue em aberto (ciclos são representáveis e
   nenhum é inferido).
6. A suposição de que um `ResourceRef` inerte baste para B–D não foi testada; só se mostra que
   ele não é resolvido nem executado.
7. O benchmark não substitui a comparação por tarefa, modelo e tokens que cabe a C–E.
