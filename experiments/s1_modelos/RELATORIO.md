# S1 — Comparação de modelos

Roteiro: `comparar.py` roda 8 pedidos (os 3 do S0, a frase do critério de aceite de memória e 4 variações) pelo agente de produção (`src/agent.py`), 2 repetições cada, depois de uma chamada de aquecimento. `temperature 0`, `seed 42`. Ambiente: PC Windows PAT0160-2026, RTX 4050 Laptop, Ollama 0.40.22, modelos 100% na GPU. Um pedido é correto quando a capacidade esperada foi executada (e só ela) e o texto cita a medida pedida com o valor real (critério do S0), ou, nos ambíguos, quando o agente perguntou sem executar nada.

## Rodada 1 (código com o bug do argumento `caminho`)

| Modelo | Claros corretos | Ambíguos com esclarecimento | Montadas pelo código | Latência mediana / máx. (s) |
| --- | --- | --- | --- | --- |
| `qwen3:4b` | 10/10 | 6/6 | 0/10 | 13,1 / 46,9 |
| `qwen3:4b-instruct-2507-q4_K_M` | 10/10 | 6/6 | 0/10 | 0,6 / 0,7 |
| `qwen3:8b` | 8/10 | 6/6 | 0/10 | 2,2 / 2,5 |

As 2 falhas do `qwen3:8b` foram um `TypeError`: a ferramenta anunciava `caminho`, mas `disk_info` esperava `path`. Teria derrubado a CLI com qualquer modelo. Corrigido (parâmetro renomeado, falha de capacidade devolvida ao modelo como erro, testes em `tests/test_agent.py`).

## Rodada 2 (código corrigido, commit `c8ae482`)

| Modelo | Claros corretos | Ambíguos com esclarecimento | Montadas pelo código | Latência mediana / máx. (s) |
| --- | --- | --- | --- | --- |
| `qwen3:4b-instruct-2507-q4_K_M` | 10/10 | 6/6 | 0/10 | 0,6 / 0,8 |
| `qwen3:8b` | 10/10 | 6/6 | 0/10 | 2,2 / 2,6 |

Sem falhas. O `qwen3:4b` não foi repetido: o código mudou só na consulta de disco.

## Validação final (commit `815c7aa`)

Modelo padrão, CLI real, um comando por vez: memória `Memória usada: 14.35 GB` (5,1 s com o modelo carregando), disco `Espaço livre no disco: 192.6 GB` (0,8 s), ambíguo → pergunta sem executar (0,5 s); `status` e `help` normais. 80 testes passaram no Windows.

## Resposta montada pelo código (commit `c32670b`)

Depois da validação acima, a resposta com números passou a ser sempre montada pelo código a partir do dado medido (`usada_gb`/`livre_gb`), sem segunda chamada ao modelo. Validado no Windows: 64 testes passaram; memória `Memória usada: 15,41 GB (de 16,87 GB no total).` (9,1 s com o modelo carregando), disco `Espaço livre em C:\: 182,60 GB (...)` (0,45 s), `C:\Users` 0,5 s, ambíguo → pergunta (0,5 s). As latências por pedido caem para uma chamada; os números da tabela anterior valem só para a escolha da capacidade.

## Observações

- No S0 o `qwen3:4b` pedia esclarecimento em 1 de 5 tentativas só pelo prompt; com o esclarecimento como opção explícita foi 6/6 (e 6/6 nos outros dois modelos).
- O `instruct` sempre caiu na pergunta padrão escrita no código nos pedidos ambíguos; o `qwen3:4b` e o `8b` formularam perguntas próprias.
- O separador decimal varia (ponto ou vírgula) conforme o modelo. Não afeta a verificação, mas é uma melhoria possível (Incrementum).
- O espaço livre oscilou durante a rodada (192,9 → 183,9 → 191,3 GB), sem causa confirmada.
- Respostas de exemplo: `qwen3:4b` → "Memória RAM em uso: 14,83 GB"; instruct → "Espaço livre no disco: 193.18 GB"; `qwen3:8b` → "Memória usada: 15.52 GB.".

## Reproduzir (PowerShell, clone novo)

```powershell
git clone --branch s1/agente-diagnostico https://github.com/PauloYo/ingenium.git ingenium-s1
cd ingenium-s1
uv sync --locked
uv run --locked pytest -q
ollama pull qwen3:4b-instruct-2507-q4_K_M   # e qwen3:8b, qwen3:4b para comparar
$env:PYTHONUTF8 = "1"
uv run --locked python experiments/s1_modelos/comparar.py --modelos qwen3:4b-instruct-2507-q4_K_M qwen3:8b --repeticoes 2
"ask Quanto de memória estou usando?`nask Quanto espaço livre tenho no disco?`nask Quanto ainda tenho livre?`nexit`n" | uv run --locked python src/main.py
```
