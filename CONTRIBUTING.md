# Como contribuir com o Ingenium

Antes de mudar o projeto, consulte [STATUS.md](docs/STATUS.md) para entender o objetivo atual, [ARCHITECTURE.md](docs/ARCHITECTURE.md) para ver como o código funciona e [PRINCIPLES.md](docs/PRINCIPLES.md) para conhecer os critérios de desenvolvimento. Parta de `main` atualizada e use uma branch própria para a alteração.

## Preparar e executar o projeto

Instale a versão do uv declarada em [`pyproject.toml`](pyproject.toml). No PowerShell, execute os comandos abaixo a partir da raiz do repositório.

```powershell
uv --version
uv sync --locked
uv run --locked python --version
uv run --locked python src/main.py
uv run --locked pytest
```

`uv sync --locked` prepara a `.venv` com as versões registradas em `uv.lock` e falha se o arquivo precisar ser atualizado. `uv run --locked` executa o comando no ambiente do projeto. Compare a versão do Python exibida com [`.python-version`](.python-version). A CLI abre com `Ingenium ready.` e fecha com `exit` ou quando a entrada termina.

Se `uv --version` não mostrar exatamente `0.13.7`, `uv sync --locked` recusa o projeto (`required-version` no `pyproject.toml`). Instale essa versão antes de continuar. Se o Python 3.14.10 não estiver instalado, o `uv` o baixa na primeira execução.

## Adicionar um comando

Um comando é uma função registrada com o decorador `@command`. A primeira linha da docstring vira a descrição exibida por `help`. São dois passos, e nenhum deles toca o loop da CLI (`input_manager` e `main`):

1. Crie `src/skills/ping.py`:

   ```python
   from registry import command


   @command("ping")
   def ping():
       """Responde pong."""
       print("pong")
   ```

2. Em `src/main.py`, adicione `import skills.ping  # noqa: F401` junto às demais importações de skills. Sem essa linha o arquivo nunca é carregado e o comando não é registrado. A descoberta automática de skills ainda não existe (ver [ROADMAP.md](docs/ROADMAP.md)).

Comandos recebem só o nome digitado, a não ser que sejam registrados com `@command("nome", takes_args=True)` (como `ask`); nesse caso a função recebe o resto da linha. Inclua um teste em `tests/test_cli.py`, conforme a D-008.

## Adicionar uma capacidade ao agente

O agente do `ask` só pede o que está no registro de capacidades, `src/capabilities.py` (diferente do registro de comandos da CLI). Para uma capacidade nova, escreva a função que devolve um dict (por exemplo em `src/diagnostics.py` ou `src/filesystem.py`) e adicione uma entrada em `CAPABILITIES` com `domain`, `description`, `parameters` (esquema JSON da entrada), `returns`, `read_only: True`, `function` e `render` (o texto mostrado à pessoa). Use `validate` para regras que o esquema não expressa, `grounded` (um dict {argumento: tipo}, com os tipos de `src/references.py`) para argumentos que nomeiam arquivos, pastas ou símbolos e `summarize` quando o resultado for grande para o histórico. O agente e o executor não mudam. Inclua testes com modelo simulado, como em `tests/test_orchestration.py`.

Campos opcionais para capacidades que dependem do modelo (como `interpretar_documentos`, da Knowledge): `services` (recursos que o agente fornece pelo executor, por exemplo `modelo`; o modelo orquestrador nunca os passa como argumento), `max_per_request` e `limit_message` (quantas vezes roda por pedido) e `followup` (resumo repassado só à próxima execução da mesma capacidade). Uma capacidade que lê arquivos usa a interface do Filesystem (`read_text`, `check_file`), nunca `open` direto. Se ela chama o modelo, a chamada é isolada (sem ferramentas e sem o histórico) e o `summarize` não pode levar conteúdo de documento nem texto do modelo ao histórico.

Se a capacidade é determinística e localiza arquivos, pastas ou símbolos, declare `references`: uma função que os extrai do resultado, só de campos preenchidos pelo Filesystem ou pelo Git, nunca de conteúdo, texto de modelo, manifestos ou mensagens de commit. Uma referência dá procedência e endereço a um nome, mas não autoriza nada.

Outros campos do registro: `locates: True` marca capacidades que só localizam ou inspecionam metadados de arquivos (`listar_pasta`, `buscar_arquivos`, `maiores_arquivos`, `info_arquivo`, `localizar_codigo`); `describes: True` marca as que descrevem um projeto ou repositório pela estrutura, manifestos ou metadados do Git, sem ler documentos (`analisar_projeto`, `consultar_git`); `target` nomeia o argumento que identifica o recurso do pedido (o símbolo, o arquivo), e não o escopo (a pasta). Quando só rodaram capacidades `locates`/`describes` e o pedido cita um arquivo pelo nome ou o valor do `target`, o agente faz a verificação de completude, que pode concluir sem rodar mais nada. `reads_content: True` marca as que leem conteúdo. Parâmetros de texto com valores fixos usam `enum` no esquema; o executor recusa valores fora da lista. Para percorrer uma pasta autorizada, use `filesystem.walk_files`; para ler, `filesystem.read_text`.

O Git só é chamado por `src/git_local.py` (`Repository.run`), que inspeciona o `.git`, usa o executável confiável, o ambiente mínimo e os limites de tempo e saída. Não chame `subprocess` com `git` em outro módulo, não passe `safe.directory` e não amplie a lista de configurações aceitas sem um teste com canário em `tests/test_git_local.py` provando que nada executa. Nenhuma capacidade pode escrever, buscar no remoto, executar código do projeto ou rodar testes.

As capacidades de arquivos só leem dentro das pastas autorizadas: a pasta onde o Ingenium foi iniciado ou as definidas em `INGENIUM_FS_ROOTS` (separadas por `;` no Windows). Veja a D-013 em [DECISIONS.md](docs/DECISIONS.md).

## Roteiro de validação (instalar, executar e estender)

Use um clone limpo, sem reaproveitar `.venv` nem branches antigas. No PowerShell:

```powershell
git clone https://github.com/PauloYo/ingenium.git ingenium-validacao
cd ingenium-validacao
uv --version
uv sync --locked
uv run --locked python --version
$env:PYTHONUTF8 = "1"
"help`nstatus`nexit`n" | uv run --locked python src/main.py
uv run --locked pytest
```

Resultado esperado:

- `uv --version` mostra `uv 0.13.7` e `python --version` mostra `Python 3.14.10`.
- A sessão imprime `Ingenium ready.`, depois a lista de `help` (`help`, `status` e `exit`), as três linhas de `status` (`CPU`, `Memória`, `Tempo ligado`) e termina sem erro.
- O `pytest` termina com todos os testes passando.

`PYTHONUTF8=1` evita erro de acentuação quando a entrada vem por pipe no PowerShell. Para o modo interativo, rode `uv run --locked python src/main.py` e digite os comandos no prompt.

### Validação com o modelo real (Synesis)

Os scripts em `experiments/` rodam o agente de produção contra o Ollama local, com o modelo da D-011, numa pasta temporária controlada. Use um clone limpo em `%TEMP%`:

```powershell
uv run --locked python experiments/s2_conversa/validar.py --repeticoes 3
uv run --locked python experiments/s3_filesystem/validar.py --repeticoes 3
uv run --locked python experiments/s3_knowledge/validar.py --repeticoes 3
uv run --locked python experiments/s3_knowledge/validar.py --calibrar
uv run --locked python experiments/s3_knowledge/selecao.py
uv run --locked python experiments/s3_developer/validar.py --repeticoes 3
uv run --locked python experiments/s3_developer/validar.py --repeticoes 3 --conjunto h
uv run --locked python experiments/s3_developer/selecao.py
uv run --locked python experiments/s3_developer/consolidar.py "experiments/*/resultados/*.json"
```

`experiments/s3_developer/selecao.py --offline` mede só o tamanho dos contratos das ferramentas (8, 9, 10 e 11 capacidades), sem chamar o modelo. O `validar.py` da Entrega C cria um repositório Git de teste numa pasta temporária, confere depois de cada execução que nada nele mudou e que um segredo plantado não aparece em nenhuma resposta nem no `rastro`. Rode os testes com o Git do sistema, sem wrappers no `PATH`, para que os canários de segurança tenham sentido.

O `--conjunto g` é o segundo conjunto de generalização, congelado antes do P1. Ele foi rodado na validação final da Synesis (2026-12-23), uma vez no commit anterior ao P1 (`43cf797`) e uma no commit final, e `resultado_g.py` compara os dois. Não é mais inédito: uma nova medição de generalização exige outro conjunto. Nada pode ser ajustado a partir dele. O `--conjunto r` mede composição e contexto (P1.1 e P1.2), também congelado. Os conjuntos H, G, N e R não mudam; `tests/test_validation_criteria.py` guarda o hash de H e G, `tests/test_knowledge_modes.py` o do N e `tests/test_references.py` o do R.

Para comparar contratos da Knowledge sem mudar `src/`, `comparar_modos.py` mede a escolha e os argumentos, e `variantes_knowledge.py` roda uma suíte existente com uma variante:

```powershell
uv run --locked python experiments/s3_developer/comparar_modos.py --repeticoes 3
uv run --locked python experiments/s3_developer/variantes_knowledge.py split experiments/s3_developer/validar.py --repeticoes 3
```

Cada script imprime uma tabela em Markdown, grava o JSON bruto em `resultados/` (fora do controle de versão) e sai com código 1 se algum cenário de aceite falhar. Cenários marcados como observação medem limites conhecidos e não contam para o aceite.

Para testar a extensão sem poluir a `main`, crie a branch `git switch -c validacao-ping`, aplique os dois passos de "Adicionar um comando" e repita a sessão com `"help`nping`nstatus`nexit`n"`. Esperado: `ping` aparece em `help` com a descrição e imprime `pong`.

Depois confirme o que mudou. Registre a alteração em um commit na própria branch, pois o `git diff` sozinho não mostra arquivos novos sem rastreamento:

```powershell
git add -A
git commit -m "validacao: comando ping (temporario)"
git diff --stat main
git status --short
```

Esperado: `git diff --stat main` lista só `src/main.py` (uma linha) e `src/skills/ping.py` (arquivo novo), e `git status --short` não imprime nada. Nenhuma alteração em `input_manager` ou `main`. Para descartar, volte à `main` e apague a branch, o que remove os dois arquivos do diretório de trabalho: `git switch main; git branch -D validacao-ping`. Confirme com `git status --short` (sem saída) e `help` sem o `ping`. Não use `git switch main` com as alterações sem commit: elas acompanham você para a `main`.

## Alterar código, testes ou documentação

| Se você quer… | Onde trabalhar |
| --- | --- |
| Mudar o comportamento do terminal | Use [`src/main.py`](src/main.py) como ponto de partida. Confira como a alteração afeta o prompt, as entradas vazias e o encerramento da sessão. |
| Adicionar uma funcionalidade | Implemente em `src/`. Se a mudança trouxer uma responsabilidade distinta da leitura e da exibição no terminal, mantenha essa lógica separada do loop. Inclua um teste de caso base. |
| Corrigir um comportamento | Reproduza o problema e use os testes para verificar a correção. [`tests/test_cli.py`](tests/test_cli.py) já mostra como enviar comandos ao programa em um subprocesso e conferir a saída. |
| Atualizar a documentação | Use `README.md` para a visão geral e as instruções de execução, `docs/ARCHITECTURE.md` para o que está implementado, `docs/STATUS.md` para o progresso e o próximo passo e `docs/DECISIONS.md` para decisões confirmadas. |

## Gerenciar dependências com uv

Use `uv add` para bibliotecas usadas pelo programa e `uv add --dev` para ferramentas de desenvolvimento, como as usadas pelos testes. Nos exemplos, substitua `nome-do-pacote` pelo pacote escolhido.

| Alteração | Comando |
| --- | --- |
| Adicionar dependência do programa | `uv add nome-do-pacote` |
| Adicionar dependência de desenvolvimento | `uv add --dev nome-do-pacote` |
| Remover dependência do programa | `uv remove nome-do-pacote` |
| Remover dependência de desenvolvimento | `uv remove --dev nome-do-pacote` |
| Atualizar um pacote dentro das restrições declaradas | `uv lock --upgrade-package nome-do-pacote` |

Ao mudar uma restrição de versão em `pyproject.toml`, rode `uv lock` para atualizar a resolução. Revise o diff, rode `uv sync --locked` e `uv run --locked pytest` e inclua no commit as alterações em `pyproject.toml` e `uv.lock` que resultarem da mudança. A `.venv` é local e já está no `.gitignore`.

## Versionar a alteração e abrir a PR

O Git registra as alterações do projeto. Faça commits com mudanças relacionadas e mensagens que descrevam o que mudou. A versão do projeto fica em `[project].version` no `pyproject.toml`. A versão de referência do Python fica em `.python-version`, a faixa aceita em `[project].requires-python` e a versão exigida do uv em `[tool.uv].required-version`. Se a contribuição alterar Python ou uv, confira também as referências no README e na CI e valide o ambiente com as versões propostas.

Inclua na mesma PR as atualizações de documentação que a mudança exigir. Ao entregar um marco, registre o que passa a funcionar após o merge e o próximo passo em `docs/STATUS.md`. Registre mudanças na arquitetura implementada em `docs/ARCHITECTURE.md` e decisões confirmadas em `docs/DECISIONS.md`.

Antes de abrir a PR para `main`, revise o diff e rode `uv run --locked pytest`. Preencha o [modelo de PR](.github/pull_request_template.md) com o objetivo, os critérios de aceite verificáveis, o escopo e os arquivos de documentação atualizados. Use o resultado da CI no GitHub para conferir a execução no Windows.
