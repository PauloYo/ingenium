# S0 — Relatório e recomendação sobre o Agno

Data: 2026-12-15. Agno 3.3.4, cliente `ollama` 0.6.5, Python 3.14.10, uv 0.13.7.

## Situação

| Etapa | Situação |
| --- | --- |
| PoC com as duas abordagens, mesmas ferramentas e mesma configuração | Pronta. |
| Barreira do executor (não autorizada e argumentos inválidos) | Verificada: 5 de 5 injeções recusadas, nenhuma capacidade executada. Roda na CI do Windows. |
| Roteiro reproduzível | Pronto, validado de ponta a ponta contra o modelo simulado (Linux, 10 repetições por pedido, 60 de 60 execuções corretas). |
| Execução com modelo local no Windows de referência | **Pendente.** O ambiente onde a PoC foi construída não alcança o registro de modelos do Ollama, então nenhum modelo real foi executado ainda. Falta rodar a seção "Roteiro no Windows" do [README](README.md) e anexar o resultado em `resultados/`. |

## O que já foi medido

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

## Recomendação (preliminar, até a execução com modelo real)

**Não adotar o Agno no S1. Seguir com a integração direta atrás de uma interface pequena de cliente de modelo, mantendo o executor do Ingenium como única porta de execução.**

Motivos:

- O S1 precisa de um laço de uma ou duas chamadas com duas ferramentas. A integração direta faz isso com a biblioteca padrão, sem dependências novas e com todo o comportamento visível no código, o que combina com a D-001 (entender e conseguir explicar cada parte).
- As garantias que o S1 exige (recusar chamadas não autorizadas ou inválidas antes de executar) já estão no executor e não ganham nada com o Agno. Para mantê-las com o Agno foi preciso contornar o comportamento padrão dele.
- Os ganhos do Agno aparecem em S2 e S3 (contexto de conversa, vários agentes, rastreamento). Reavaliar o Agno no início do S3, quando houver o segundo agente, com a mesma PoC como base de comparação.

O que pode mudar a recomendação na execução real: se o Agno escolher a ferramenta certa ou pedir esclarecimento com taxa claramente maior que a integração direta, ou se a integração direta falhar com algum formato de resposta do modelo (por exemplo, chamadas de ferramenta dentro do texto). Como as requisições enviadas são equivalentes, espera-se resultado igual nas duas.

## Próximo passo

1. Rodar o roteiro no Windows de referência e anexar `resultados/<data>-<modelo>.md` a este relatório, com a tabela de escolha, chamadas e latência.
2. Confirmar ou revisar a recomendação e registrar a decisão em `docs/DECISIONS.md`.
3. Iniciar o S1 levando para `src/` o executor, as capacidades estruturadas e o cliente de modelo escolhido.
