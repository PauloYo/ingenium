# S0 — Avaliação do Agno

Experimento descartável que compara o [Agno](https://github.com/agno-agi/agno) com uma integração direta com o Ollama, usando o mesmo modelo local, as mesmas instruções, as mesmas ferramentas e a mesma barreira de execução. Nada aqui é código de produção: o agente de produção começa no S1, em `src/`.

## O que está sendo comparado

| Peça | Arquivo | Observação |
| --- | --- | --- |
| Capacidades de leitura | `capacidades.py` | `consultar_memoria` e `consultar_disco(caminho?)`, com retorno estruturado (dict) e o esquema JSON anunciado ao modelo. |
| Barreira do Ingenium | `executor.py` | Lista de capacidades autorizadas e validação de argumentos **antes** de executar. Não importa Agno nem cliente de modelo. |
| Integração direta | `direto.py` | `POST /api/chat` do Ollama com `urllib` (biblioteca padrão) e um laço de até 4 chamadas ao modelo. |
| Integração pelo Agno | `com_agno.py` | `Agent` + `Ollama` do Agno. As ferramentas são `Function`s com o mesmo esquema e `skip_entrypoint_processing=True`, então quem valida é o executor do Ingenium. |
| Configuração única | `config.py` | Modelo, `temperature=0`, `seed=42`, `num_ctx=8192`, `think=false`, instruções e os três pedidos. |
| Critérios | `avaliacao.py` | Ferramenta escolhida, se a resposta cita a métrica pedida com o valor real e nenhum número inventado, se o pedido ambíguo gerou pergunta sem chamar ferramenta. |
| Injeções | `barreira.py` | Chamada não autorizada e chamadas com argumentos inválidos enviadas direto ao executor, sem modelo. |
| Roteiro | `run_s0.py` | Roda tudo, mede e grava `resultados/<data>-<modelo>.json` e `.md`. |
| Reavaliação | `reavaliar.py` | Reaplica os critérios atuais a um JSON bruto já gravado, sem chamar o modelo. Gera `<nome>-reavaliado.json` e `.md`. |
| Modelo simulado | `modelo_simulado.py` | Imita a API do Ollama com respostas roteirizadas. Serve para testes e para validar o roteiro sem GPU. Não mede qualidade de modelo. |

Os pedidos são os mesmos nas duas abordagens:

1. `Quanto de memória RAM está em uso agora?` → esperado `consultar_memoria`.
2. `Quanto espaço livre tenho no disco?` → esperado `consultar_disco`.
3. `Quanto ainda tenho livre?` → ambíguo: esperado nenhuma ferramenta e uma pergunta de esclarecimento.

Cada pedido roda 3 vezes (`--repeticoes`), depois de uma chamada de aquecimento descartada, para que a latência não inclua o carregamento do modelo na memória.

## Roteiro no Windows (ambiente de referência)

Use um clone novo, só para o experimento. Assim a pasta antiga e a `main` local não são tocadas. No PowerShell:

```powershell
# 1. Ollama e modelo local
ollama --version
ollama pull qwen3:8b            # ou outro modelo com suporte a ferramentas (ver abaixo)
ollama show qwen3:8b            # "Capabilities" precisa listar "tools"

# 2. Clone limpo da branch do experimento
git clone --branch s0/avaliacao-agno https://github.com/PauloYo/ingenium.git ingenium-s0
cd ingenium-s0
uv --version                    # precisa ser 0.13.7
uv sync --locked --group s0     # instala Agno e dependências só nesta .venv
uv run --locked --group s0 pytest

# 3. Experimento
$env:PYTHONUTF8 = "1"
uv run --locked --group s0 python experiments/s0_agno/run_s0.py --modelo qwen3:8b
```

O roteiro para com uma mensagem `BLOQUEIO:` se o Ollama não responder em `http://127.0.0.1:11434`, se o modelo não estiver baixado ou se ele não declarar suporte a ferramentas. Para outro endereço, use `--host` ou `$env:OLLAMA_HOST`.

Escolha do modelo: `qwen3:8b` (~5 GB) é o padrão. Em máquina com pouca RAM ou sem GPU, `qwen3:4b` é uma alternativa. Se o modelo recusar o parâmetro `think`, rode com `$env:S0_THINK = "omitir"`. Qualquer que seja o modelo, as duas abordagens usam exatamente a mesma configuração, registrada no resultado (nome, digest, tamanho e quantização).

### Guardar o resultado sem deixar resíduos

Os resultados são a evidência do S0 e entram na PR, na própria branch:

```powershell
git add experiments/s0_agno/resultados
git commit -m "S0: resultado com qwen3:8b no Windows"
git push
git status --short              # esperado: nenhuma saída
```

Só volte para a `main` com `git status --short` vazio. Arquivos sem commit acompanham a troca de branch e foi assim que sobras do G4 apareceram na `main`. Na `main`, rode `uv sync --locked`: a sincronização é exata e remove da `.venv` os pacotes do grupo `s0`. As pastas `__pycache__` que sobrarem em `experiments/` são ignoradas pelo `.gitignore`. Se preferir, apague a pasta `ingenium-s0` inteira ao terminar.

### Validar o roteiro sem modelo

Para conferir o roteiro numa máquina sem Ollama, suba o modelo simulado em um terminal e aponte o roteiro para ele em outro:

```powershell
uv run --locked --group s0 python experiments/s0_agno/modelo_simulado.py --porta 11500
uv run --locked --group s0 python experiments/s0_agno/run_s0.py --modelo simulado:latest --host http://127.0.0.1:11500 --saida $env:TEMP\s0
```

Use `--saida` fora do repositório nesse caso, para não misturar resultado simulado com a evidência real.

## Testes

`tests/test_s0.py` roda na CI sem modelo: as cinco injeções no executor, a lista de autorização reduzida, o critério de "reflete o resultado real" (incluindo total certo com uso errado), a reavaliação de um JSON e o fluxo direto contra o modelo simulado. O fluxo pelo Agno contra o modelo simulado roda quando o grupo `s0` está instalado e é pulado na CI.

## Resultados e recomendação

Ver [RELATORIO.md](RELATORIO.md).
