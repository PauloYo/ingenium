# S0 — Relatório e recomendação sobre o Agno

Data: 2026-12-15. Agno 3.3.4, cliente `ollama` 0.6.5, Python 3.14.10, uv 0.13.7.

## Situação

| Etapa | Situação |
| --- | --- |
| PoC com as duas abordagens, mesmas ferramentas e mesma configuração | Pronta. |
| Barreira do executor (não autorizada e argumentos inválidos) | Verificada: 5 de 5 injeções recusadas, nenhuma capacidade executada, no Linux, na CI do Windows e no Windows de referência. |
| Roteiro reproduzível | Pronto, validado contra o modelo simulado e no Windows de referência. |
| Execução com modelo local no Windows de referência | **Feita** em 2026-12-15 com `qwen3:4b`, 5 repetições por pedido e abordagem. |

## Resultado com modelo local (Windows de referência)

Ambiente: Windows 11 Pro 10.0.26300, Python 3.14.10, uv 0.13.7, Ollama 0.40.22, NVIDIA RTX 4050 Laptop. Modelo `qwen3:4b` (4,0B, Q4_K_M, digest `359d7dd4bcda…`), capacidades `completion, tools, thinking`, 100% na GPU (3,9 GB), `num_ctx` 8192. Opções iguais nas duas abordagens: `temperature=0`, `seed=42`, `think=false`.

| Abordagem | Pedido | Ferramentas executadas | Escolha correta | Esclareceu | Reflete o real | Raciocínio vazado | Chamadas ao modelo (mediana) | Latência mediana (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| direto | memória | consultar_memoria | 5/5 | — | 5/5 | 5/5 | 2 | 12,6 |
| direto | disco | consultar_disco | 5/5 | — | 5/5 | 5/5 | 2 | 12,2 |
| direto | ambíguo | consultar_disco, nenhuma | 1/5 | 1/5 | n/a | 5/5 | 2 | 15,0 |
| agno | memória | consultar_memoria | 5/5 | — | 5/5 | 5/5 | 2 | 12,2 |
| agno | disco | consultar_disco | 5/5 | — | 5/5 | 5/5 | 2 | 26,6 |
| agno | ambíguo | consultar_disco, nenhuma | 1/5 | 1/5 | n/a | 5/5 | 2 | 20,7 |

Arquivos:

- [`resultados/20261215-103048-qwen3_4b-reavaliado.md`](resultados/20261215-103048-qwen3_4b-reavaliado.md): resultado oficial, reavaliado com o critério de fidelidade por métrica (abaixo). SHA-256 `702a578b…e45d9a`, idêntico ao gerado no Windows. É a tabela acima.
- [`resultados/20261215-103048-qwen3_4b.md`](resultados/20261215-103048-qwen3_4b.md): saída original da rodada, com o critério antigo. SHA-256 `240d8ffb…d03a3a`.
- O JSON bruto (130.741 bytes, SHA-256 `a8152801…3dce28`) e o reavaliado (133.290 bytes, SHA-256 `a1e1bbbb…cb3e14`), com o raciocínio vazado de cada resposta, ficaram só na máquina de referência e não foram versionados.

**Critério de fidelidade.** "Reflete o real" exige que a resposta cite a métrica pedida com o valor devolvido pela ferramenta naquela execução (memória usada em GB ou %, espaço livre em GB, com tolerância de arredondamento de 1% ou 0,06) e que nenhum número citado fique sem correspondência no resultado. Uma resposta com o total certo e o uso errado falha. A primeira versão aceitava qualquer número do resultado com 5% de folga, o que deixaria passar esse caso. A rodada oficial foi reavaliada com `reavaliar.py` a partir do JSON bruto, sem chamar o modelo de novo: o resultado não mudou (20 de 20 execuções de memória e disco fiéis; as 10 do pedido ambíguo ficam como n/a).

Leitura:

- **Pedidos claros:** as duas abordagens acertaram a ferramenta e citaram a métrica pedida com o valor real em 10 de 10 execuções cada, com 2 chamadas ao modelo por pedido. Ressalva: em duas respostas do Agno para o disco (#1 e #2, "Você tem 191,94 GB no disco C:") o número é o espaço livre correto, mas a frase não diz "livre". O critério numérico as aceita; um leitor poderia entender outra coisa.
- **Pedido ambíguo:** as duas perguntaram só 1 vez em 5 ("Você quer saber o espaço livre no disco ou na memória RAM?"). Nas outras 4, o modelo assumiu disco e consultou. O comportamento foi idêntico nas duas abordagens, então a limitação é do modelo e da instrução, não do framework.
- **Latência:** de 8,9 s a 37,0 s por pedido nas 30 execuções (direta: 9,0 a 22,7 s; Agno: 8,9 a 37,0 s). A diferença entre medianas (ex.: disco 12,2 s direto contra 26,6 s Agno) vem de repetições de ~37 s seguidas de outras de ~11 s, ou seja, da variação de quanto o modelo gera, e não da orquestração, que custa ~10 ms (ver abaixo).
- **Raciocínio vazado:** o `qwen3:4b` raciocina mesmo com `think=false`, e o raciocínio (em inglês, terminando em `</think>`) aparece no texto da resposta em 100% das execuções, nas duas abordagens. Isso explica boa parte da latência. O roteiro agora limpa o texto antes de avaliar e guarda o bruto no JSON.
- **Rodada anterior (3 repetições, mesma máquina):** mesmos resultados para pedidos claros; no ambíguo a direta perguntou 1/3 e o Agno 0/3. Essa rodada usava uma métrica de esclarecimento que contava também respostas que já tinham chamado ferramenta; foi corrigida antes da rodada oficial.

## Medições sem modelo

### Requisições equivalentes

Capturamos o corpo enviado ao `/api/chat` pelas duas abordagens. Depois de dois ajustes (abaixo), as duas enviam a mesma mensagem de sistema, as mesmas ferramentas na mesma ordem, as mesmas `options` e `think=false`. Para o mesmo modelo, a diferença de comportamento esperada entre as abordagens vem do laço de orquestração, não do que o modelo recebe.

### Sobrecarga da orquestração (modelo simulado, resposta instantânea)

| | Direta | Agno |
| --- | --- | --- |
| Chamadas ao modelo: memória / disco / ambíguo | 2 / 2 / 1 | 2 / 2 / 1 |
| Latência mediana por pedido, sem o modelo | ~1–2 ms | ~10–15 ms |
| Tempo de importação | desprezível | ~0,6 s |
| Dependências além do `psutil` | 0 (biblioteca padrão) | 40 pacotes (inclui `openai`, `pydantic`, `httpx`, `rich`, `typer`) |
| `.venv` | 12 MB | 82 MB |
| Linhas do adaptador | 55 (`direto.py`) | 69 (`com_agno.py`) |

Com um modelo local, cada chamada leva da ordem de segundos, então a sobrecarga de ~10 ms do Agno é irrelevante para a latência. O custo do Agno está em dependências e em comportamento implícito, não em tempo.

### Atritos encontrados no Agno

1. **Telemetria ligada por padrão.** `Agent(telemetry=True)` envia dados de uso para `os-api.agno.com`. Para um assistente local isso precisa ser desligado explicitamente (`telemetry=False` ou `AGNO_TELEMETRY=false`). A PoC desliga.
2. **`agno.models.ollama` exige o pacote `openai`.** O `__init__` do módulo importa também o modelo de "Responses", que depende do SDK da OpenAI, mesmo usando só o Ollama.
3. **Resultado de ferramenta vira `repr()` do Python.** Quando a função devolve um `dict`, o Agno envia `{'ok': True, ...}` ao modelo, não JSON. A PoC serializa com `json.dumps` para ficar igual à integração direta.
4. **Erros não lançam exceção.** Uma falha de conexão termina o `run` com `status=ERROR` e a mensagem de erro em `content`, como se fosse a resposta. Quem usa o Agno precisa conferir o status sempre; a PoC transforma isso em exceção.
5. **Validação de argumentos é do Agno por padrão.** Com funções Python comuns, o Agno gera o esquema e valida os argumentos por conta própria. Para manter a regra no Ingenium, a PoC usa `Function(..., skip_entrypoint_processing=True)` com o esquema declarado pelo Ingenium.
6. **Ritmo de mudanças.** 126 versões publicadas no PyPI nos últimos 12 meses e duas versões maiores em 11 meses (2.0.0 em 2025-09, 3.0.0 em 2026-08). Fixar a versão no `uv.lock` resolve a reprodutibilidade, mas atualizar o Agno tende a exigir ajustes.

### Esforço de manter ou trocar

- **Direta:** trocar de modelo no Ollama é mudar uma string. Trocar de provedor (por exemplo, uma API compatível com OpenAI) significa reescrever `_chat` e o formato das mensagens de ferramenta, ~30 linhas. Nada fora de `direto.py` muda.
- **Agno:** trocar de provedor é trocar a classe do modelo (uma linha), e o Agno traz prontos memória de sessão, equipes de agentes e rastreamento. Em troca, o Ingenium passa a depender do comportamento implícito descrito acima e do ritmo de versões.
- **Nas duas:** a barreira (`executor.py`) e as capacidades não dependem da abordagem. Trocar uma pela outra não mexe na regra de autorização.

## Recomendação (aceita como D-010 em 2026-12-15)

**Não adotar o Agno no S1. Usar a integração direta atrás de uma interface pequena de cliente de modelo, com o executor do Ingenium como única porta de execução. Reavaliar o Agno no início do S3.**

Motivos:

- Com o mesmo modelo, as duas abordagens tiveram a mesma taxa de acerto, o mesmo número de chamadas e latência na mesma faixa. O Agno não trouxe ganho mensurável para o que o S1 precisa.
- A integração direta faz o laço de ferramentas com a biblioteca padrão, sem dependências novas e com o comportamento visível no código, o que combina com a D-001.
- As garantias do S1 (recusar chamadas não autorizadas ou inválidas antes de executar) estão no executor e funcionaram igual nas duas. Para mantê-las com o Agno foi preciso contornar o comportamento padrão dele, e ele ainda traz telemetria ligada por padrão.
- Os ganhos do Agno aparecem em S2 e S3 (contexto de conversa, vários agentes, rastreamento). Esta PoC serve de base para a reavaliação.

## O que o S0 ensina para o S1

1. **Esclarecimento não pode depender só da instrução.** Com um modelo de 4B, o pedido ambíguo virou consulta ao disco em 4 de 5 vezes nas duas abordagens. O S1 precisa de uma estratégia explícita: por exemplo, instruções com exemplos, um modelo maior, ou uma verificação do Ingenium antes de executar.
2. **Escolher o modelo de referência.** O `qwen3:4b` atual sempre raciocina, o que custa 10 a 30 s por pedido. Vale comparar com uma variante sem raciocínio (instruct) ou com `qwen3:8b` usando este mesmo roteiro.
3. **Limpar a resposta.** O cliente de modelo do S1 deve remover o raciocínio vazado (`</think>`) antes de mostrar a resposta.
