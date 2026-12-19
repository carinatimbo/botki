# Análise Completa e Plano de Refatoração — BotKi

Este documento apresenta uma análise técnica detalhada do estado atual do **BotKi** (`botki/`) e do ambiente de desenvolvimento (`Dockerfile`), seguida de um plano estruturado de refatoração e melhorias. O foco é aumentar a **confiabilidade no Termux/Android**, eliminar **bloqueios de *event loop* e condições de corrida**, reforçar **segurança e validação**, e reduzir **duplicação de código**, preservando a simplicidade e a personalidade do bot.

---

## 1. Diagnóstico Geral do Projeto

A base atual é enxuta, legível e bem organizada na divisão entre entrada (`bot.py`), configuração (`config.py`), camada Discord (`comandos/`) e camada de sistema/arquivos (`servicos/`). Entretanto, a revisão linha a linha revelou pontos críticos que podem causar instabilidade em produção (celular Android/Termux) e divergências nos testes locais (Docker).

### Resumo dos Principais Pontos Encontrados

| Categoria | Severidade | Problema Identificado | Arquivo(s) |
| :--- | :--- | :--- | :--- |
| **Assincronismo** | Alta | Chamadas síncronas (`subprocess.run`, `socket`, `urllib.request.urlopen`) dentro de corrotinas `async` bloqueiam o *event loop* do `discord.py`. | `servicos/sistema.py`, `servicos/whitelist_service.py` |
| **Concorrência** | Alta | Ausência de `asyncio.Lock` em `/iniciar`, `/parar`, `/add` e `/remover` permite execuções simultâneas conflitantes e corrupção/perda de escrita em `whitelist.json`. | `comandos/servidor.py`, `comandos/whitelist.py` |
| **Detecção Playit** | Alta | `pgrep -f "/playit"` falha quando o binário é chamado sem barra (ex: Docker `playit`), pode casar com o comando pai do `tmux`, e `"error"` na tela gera falso negativo. Além disso, `iniciar_playit()` espera 10s fixos e não valida se o túnel realmente conectou ao terminar. | `servicos/sistema.py` |
| **Detecção Java** | Média | `pgrep -f "paper.jar"` pode dar falso positivo com qualquer processo/comando contendo `paper.jar` na linha de comando. | `servicos/sistema.py` |
| **Tratamento de Erros** | Média | `on_app_command_error` falha se `interaction.command` for `None` e não envia resposta via `followup` caso a interação já tenha sido deferida (`/add`, `/remover`). | `bot.py` |
| **Validação e Segurança** | Média | `nick_valido()` aceita acentos Unicode (`.isalnum()`) e strings só de pontuação (`"..."`); `CARGO_ADMIN_ID` assume `0` silenciosamente se ausente ou quebra na inicialização se não numérico. | `config.py` |
| **Logs e Memória (Android)** | Média | `bot.log` cresce sem limite (sem rotação) e `/log` carrega o arquivo inteiro em RAM via `read_text()`. Cálculo de corte de 2000 caracteres pode estourar o limite do Discord. | `config.py`, `comandos/geral.py` |
| **Persistência** | Média | `salvar_whitelist()` grava diretamente no arquivo final (risco de corromper `whitelist.json` em queda de energia/OOM); `ler_whitelist()` não trata JSON inválido. | `servicos/whitelist_service.py` |
| **Infra / Dev / Docs** | Baixa | `Dockerfile` não instala `python-dotenv`; `start.sh` assume `python` no PATH; `README.md` está desatualizado; existe código morto (`ARQUIVO_LOG_PLAYIT`) e arquivo legado `playit.log` no workspace. | `Dockerfile`, `botki/start.sh`, `botki/config.py`, `botki/README.md` |

---

## 2. Análise Detalhada por Módulo

### 2.1. `config.py`
1. **Validação de variáveis de ambiente na inicialização:**
   - `CARGO_ADMIN_ID = int(os.getenv("CARGO_ADMIN_ID", "0"))` lança `ValueError` sem contexto amigável se o `.env` tiver texto inválido, e assume `0` se estiver ausente — fazendo todos os comandos administrativos falharem para todos os usuários.
   - Falta uma validação centralizada (`validar_config()`) para checar `DISCORD_TOKEN`, `CARGO_ADMIN_ID > 0`, existência de `PASTA_SERVIDOR` e `COMANDO_PLAYIT` antes de subir o bot.
2. **Sistema de log sem rotação e sem níveis padrão:**
   - `log()` abre e fecha `bot.log` a cada escrita e nunca rotaciona o arquivo. Em um smartphone rodando continuamente, `bot.log` crescerá indefinidamente.
   - Substituir por `logging` padrão do Python com `RotatingFileHandler` (ex.: `maxBytes=1_000_000`, `backupCount=3`) + `StreamHandler` resolve crescimento de disco e mantém o formato atual `[dd/mm/YYYY HH:MM:SS] [TIPO] mensagem`.
3. **`nick_valido()` permissivo com Unicode e pontuação:**
   - Em Python 3, `"João".isalnum()` e `"αβγ".isalnum()` retornam `True`. Além disso, `"..."` e `"___"` passam na checagem atual (`nick.replace("_", "").replace(".", "").isalnum()` se sobrar algo? Não, `""` retorna `False`, mas `"a..."` ou `"..a"` passam).
   - Recomendação: validar explicitamente com regex ASCII para nicks Java (`^[A-Za-z0-9_]{3,16}$`) e Bedrock/Floodgate (`^\.[A-Za-z0-9_ ]{1,15}$` ou `^\.?[A-Za-z0-9_]{1,16}$`, conforme a configuração do Geyser/Floodgate no servidor).
4. **Código morto e configurações hardcoded:**
   - `ARQUIVO_LOG_PLAYIT` não é utilizado em nenhum lugar (o projeto abandonou o redirecionamento para arquivo por causa da exigência de TTY do Playit).
   - O nome do responsável nas mensagens de erro (`"Pede pro Frank olhar os logs."`) está espalhado hardcoded em múltiplos arquivos; mover para `config.py` (ou variável opcional `NOME_ADMIN` no `.env`) facilita manutenção e alinha com o tom do projeto.
   - `PORTA_MINECRAFT = 25565` e timeouts (`120s`, `60s`) podem virar constantes em `config.py`.

### 2.2. `bot.py`
1. **Tratamento global de erros (`on_app_command_error`):**
   - Acessa `interaction.command.name` sem checar se `interaction.command` existe.
   - Quando um erro ocorre após `await interaction.response.defer()` (usado em `/add` e `/remover`), `interaction.response.is_done()` já é `True`, então nenhuma mensagem de erro chega ao usuário. O handler deve usar `interaction.followup.send(..., ephemeral=True)` nesses casos.
   - Tratar também `app_commands.CheckFailure` (além de `MissingRole`) e `app_commands.CommandOnCooldown` (caso venha a ser usado).
2. **Sincronização de comandos no `setup_hook()`:**
   - `await self.tree.sync()` sincroniza comandos globalmente a cada reinício. Para desenvolvimento local no Docker (`lab-mc`), suportar opcionalmente `DISCORD_GUILD_ID` no `.env` permite sincronizar instantaneamente no servidor de testes (`copy_global_to` + `sync(guild=...)`), evitando atrasos de propagação ou *rate limit* global da API do Discord.
3. **Encerramento limpo:**
   - No `__main__`, usar `sys.exit(1)` em vez de `exit(1)` (boa prática em Python) e evitar rodar validação tardia apenas após instanciar o cliente.

### 2.3. `servicos/sistema.py`
1. **Bloqueio do *event loop* com `subprocess.run` e `socket`:**
   - Todas as funções (`processo_java_ativo`, `servidor_pronto_para_entrar`, `ler_tela_playit`, `playit_ativo`, `iniciar_sessao_minecraft`, `enviar_comando_console`) usam I/O síncrono.
   - Nos loops de polling (`/iniciar` e `/parar`), essas funções são chamadas repetidamente, congelando brevemente o *event loop* a cada ciclo.
   - Refatoração: criar helpers assíncronos internos (`_executar_comando(...)` com `asyncio.create_subprocess_exec`) e `servidor_pronto_para_entrar()` com `asyncio.open_connection` (com `asyncio.wait_for(..., timeout=1.0)`), fechando o `writer` corretamente.
2. **Detecção do processo Java (`processo_java_ativo`):**
   - `pgrep -f "paper.jar"` é amplo demais. Pode ser refinado para `pgrep -f "java.*paper\\.jar"` ou combinado com verificação da sessão `tmux` (`tmux has-session -t minecraft` + `tmux list-panes -t minecraft -F "#{pane_current_command}"`).
3. **Detecção e inicialização do Playit (`playit_ativo` e `iniciar_playit`):**
   - **Problema 1 (`pgrep -f "/playit"`):** Se `COMANDO_PLAYIT` no Docker for `playit` (sem barra `/`), `pgrep -f "/playit"` retorna falso mesmo com o túnel rodando. Por outro lado, se `COMANDO_PLAYIT` contiver `/usr/local/bin/playit`, o próprio wrapper `sh -c`/`proot-distro` pode casar com o padrão. Usar `pgrep -x playit` (nome exato do processo) ou inspecionar a sessão `tmux` `playit` com `pane_dead` / `capture-pane` é muito mais confiável.
   - **Problema 2 (`sinais_erro`):** `"error"` é genérico demais e pode gerar falsos negativos se aparecer em qualquer texto da TUI. Preferir padrões específicos como `"sessionnotsetup"`, `"command not found"`, `"shutdown complete"`, `"failed to"`, `"claim"` (ou checar `sinais_online` prioritariamente quando o túnel já reporta `"tunnel running"` / `"registered"`).
   - **Problema 3 (`iniciar_playit` cego):** Hoje o loop dorme 5 vezes x 2s (sempre 10s, mesmo se conectar em 2s) e ao final retorna `(True, "")` sem sequer chamar `playit_ativo()` para confirmar que o túnel subiu! Deve fazer *early return* assim que detectar sinal de túnel online, e falhar explicitamente se estourar o timeout sem conectar.
4. **Verificação de dependências do sistema:**
   - Caso `tmux` ou `pgrep` não estejam instalados no ambiente (ex.: novo container), `subprocess` lança `FileNotFoundError` sem mensagem clara. Vale ter uma checagem ou tratamento limpo na inicialização.

### 2.4. `servicos/whitelist_service.py`
1. **Chamada HTTP síncrona (`buscar_uuid_mojang`):**
   - `urllib.request.urlopen(url, timeout=5)` bloqueia o bot inteiro por até 5 segundos durante `/add` offline com `online-mode=true`.
   - Refatoração: executar via `await asyncio.to_thread(...)` ou usar `aiohttp` (que já é dependência transitiva do `discord.py`!). Usar `aiohttp` evita até adicionar novas dependências no `requirements.txt` e trata explicitamente status `200`, `204`/`404` (nick inexistente) e timeouts/erros de rede (diferenciando "nick não existe na Mojang" de "API da Mojang indisponível").
2. **Escrita não atômica e leitura sem proteção:**
   - `salvar_whitelist()` abre `whitelist.json` diretamente com `"w"`. Se o Android encerrar o processo no meio, o arquivo fica corrompido. Usar escrita em arquivo temporário na mesma pasta + `os.replace()` garante atomicidade.
   - `ler_whitelist()` deve tratar `json.JSONDecodeError` e estrutura inesperada (ex.: arquivo vazio ou não-lista), logando o erro de forma clara.

### 2.5. `comandos/servidor.py`
1. **Condição de corrida em `/iniciar` e `/parar`:**
   - Sem um `asyncio.Lock` de ciclo de vida, dois usuários clicando `/iniciar` ao mesmo tempo disparam dois fluxos paralelos de criação de sessão `tmux` e polling.
   - Com um `Lock` global de ciclo de vida (ou checagem `lock.locked()` para responder imediatamente *"Já tô ligando/desligando o servidor agora mesmo, segura a emoção!"*), evita-se conflito e mensagens duplicadas.
2. **Estado intermediário no `/iniciar`:**
   - Se o servidor já estiver **carregando** (`processo_java_ativo()` é `True`, mas `servidor_pronto_para_entrar()` ainda é `False`), `/iniciar` hoje responde *"O servidor e o Playit já estão rodando! Pode entrar lá =D"*, o que engana o jogador! Deveria avisar que o servidor ainda está carregando e sugerir aguardar / usar `/status`.
3. **Aviso aos jogadores antes do `/parar`:**
   - A documentação original mencionava aviso no chat do jogo antes do `stop`, mas o código atual manda `stop` direto. Caso faça sentido no futuro, enviar `say Servidor desligando em instantes...` antes do `stop` é trivial (opcional).
4. **Remoção do `/kick` ou organização modular:**
   - `/kick` está em `servidor.py` porque usa `enviar_comando_console` e `processo_java_ativo`. Pode permanecer em `servidor.py` (como está documentado agora) ou ir para um módulo `moderacao.py` se crescer no futuro; por ora, manter em `servidor.py` evita fragmentação excessiva.
   - Em `/kick`, `motivo_limpo` deve remover também caracteres de controle (ASCII `< 32`) e limitar tamanho (ex.: 100–150 chars) antes de enviar via `tmux send-keys`.

### 2.6. `comandos/whitelist.py`
1. **Lock de manipulação do `whitelist.json`:**
   - Proteger `/add` e `/remover` (especialmente no fluxo offline) com um `asyncio.Lock` dedicado para evitar perda de atualizações concorrentes.
2. **Duplicação de validação e tratamento de erro:**
   - `/add`, `/remover` e `/kick` repetem o bloco de validação de `nick_valido()` e as mensagens genéricas de erro de console. Extrair um helper de validação/resposta reduz repetição.
3. **Feedback mais preciso no fluxo online (opcional/melhoria):**
   - Quando o servidor está online, `enviar_comando_console(f"whitelist add {nick}")` apenas garante que o `tmux` recebeu as teclas, não que o PaperMC aceitou o comando (ex.: nick já existente ou inválido no `online-mode=true`). Capturar as últimas linhas da sessão `minecraft` logo após o comando pode confirmar o resultado real (ex.: *"Added ... to the whitelist"* vs *"Player is already whitelisted"*).

### 2.7. `comandos/geral.py`
1. **Consumo de memória e limite de 2000 caracteres no `/log`:**
   - `ARQUIVO_LOG.read_text()` lê o arquivo inteiro na memória. Trocar para leitura eficiente das últimas `N` linhas (ex.: `collections.deque(f, maxlen=linhas)`).
   - O cálculo `limite_bot = 1900 - len(bloco_playit)` não garante que a string final tenha `<= 2000` caracteres se `bloco_playit` + cabeçalho + texto de truncamento somarem mais que 100 caracteres extras! O ideal é montar a estrutura e garantir dinamicamente que `len(mensagem) <= 2000`.
2. **Classificação de comandos no `/help`:**
   - `eh_adm = bool(cmd.checks) or (cmd.default_permissions is not None)` funciona hoje porque só comandos ADM têm `checks`. Se no futuro algum comando público ganhar um `check` (ex.: cooldown), ele apareceria como ADM no `/help`. Marcar explicitamente (ex.: `extras={"adm": True}` nos comandos restritos ou helper decorador `@comando_adm`) torna o `/help` à prova de regressões.

### 2.8. Scripts, Docker e Workspace (`start.sh`, `Dockerfile`, `README.md`, `playit.log`)
1. **`botki/start.sh`:**
   - Usa `python bot.py`, mas em distros Linux como Ubuntu 24.04 sem `venv`, o binário geralmente se chama `python3` (no Termux `python` existe). Usar fallback `PYTHON_BIN="$(command -v python3 || command -v python)"` resolve ambos os ambientes.
2. **`Dockerfile`:**
   - Instala `discord.py`, mas **não instala `python-dotenv`** (que está no `requirements.txt` e é importado em `config.py`). Deve instalar via `requirements.txt` (`COPY botki/requirements.txt ... && pip install -r requirements.txt`) ou incluir `python-dotenv`.
   - Garantir `procps` explicitamente no `apt-get install` para assegurar a presença do `pgrep`.
3. **Limpeza e sincronização de documentação:**
   - Remover o arquivo legado `botki/playit.log` (5.750 linhas antigas com códigos ANSI) do workspace.
   - Atualizar o `botki/README.md`, que atualmente não lista os comandos `/log` e `/kick` corretamente na árvore de arquivos e lista de comandos, além de citar detalhes antigos.

---

## 3. Plano de Refatoração Proposto (Em Fases)

Para manter as mudanças seguras, fáceis de revisar e fáceis de testar no Docker (`lab-mc`) e depois no Termux, o plano é dividido em **4 fases incrementais**:

### Fase 1 — Fundação, Configuração, Logs e Segurança (Baixo risco)
- [ ] **Refatorar `config.py`:**
  - Validar variáveis obrigatórias (`DISCORD_TOKEN`, `CARGO_ADMIN_ID`, `PASTA_SERVIDOR`) com mensagens claras de erro no startup.
  - Centralizar constantes (`PORTA_MINECRAFT = 25565`, timeouts de start/stop, `NOME_ADMIN` opcional via `.env` com fallback).
  - Substituir `log()` manual por `logging` + `RotatingFileHandler` (limite de tamanho para poupar armazenamento no Android).
  - Remover `ARQUIVO_LOG_PLAYIT` (código morto).
  - Endurecer `nick_valido()` com regex ASCII estrita (`^[A-Za-z0-9_.]{1,16}$` ou validação diferenciada Java/Bedrock sem caracteres acentuados nem nicks só de pontuação).
- [ ] **Atualizar `bot.py`:**
  - Suporte opcional a `DISCORD_GUILD_ID` no `.env` para sync instantâneo em ambiente de teste (Docker).
  - Melhorar `on_app_command_error` para checar `interaction.command`, tratar `CheckFailure` e responder via `followup.send` quando `interaction.response.is_done()` for `True`.
- [ ] **Corrigir `comandos/geral.py`:**
  - Leitura das últimas `N` linhas de `bot.log` com `deque` (baixo uso de RAM).
  - Garantia estrita de `len(mensagem) <= 2000` no `/log`.
  - Classificação explícita de comandos ADM no `/help` via `extras` ou helper dedicado (sem depender de `bool(cmd.checks)`).

### Fase 2 — Camada de Serviços Assíncrona e Resiliente (Núcleo técnico)
- [ ] **Refatorar `servicos/sistema.py` para `async`:**
  - Substituir `subprocess.run` por helper assíncrono (`asyncio.create_subprocess_exec`) com tratamento de `FileNotFoundError`/timeout.
  - Substituir `socket` síncrono em `servidor_pronto_para_entrar()` por `asyncio.open_connection` com `asyncio.wait_for`.
  - Melhorar `processo_java_ativo()` (padrão `java.*paper\.jar` e/ou checagem combinada da sessão `tmux`).
  - Melhorar `playit_ativo()` (detecção de processo compatível com `playit` no PATH do Docker e no `proot-distro` do Termux; refinamento dos sinais de erro/online na tela do `tmux`).
  - Melhorar `iniciar_playit()` para aguardar ativamente a confirmação de túnel online (com *early return* ao conectar e falha explícita caso dê timeout sem subir o túnel).
- [ ] **Refatorar `servicos/whitelist_service.py`:**
  - Tornar `buscar_uuid_mojang()` assíncrona usando `aiohttp` (ou `asyncio.to_thread`), diferenciando nick inexistente (`204`/`404`) de erro de conexão/timeout.
  - Implementar escrita atômica em `salvar_whitelist()` (arquivo temporário + `os.replace`) e tratamento de `JSONDecodeError` em `ler_whitelist()`.

### Fase 3 — Concorrência e Organização dos Comandos
- [ ] **Adicionar controle de concorrência (`asyncio.Lock`):**
  - Lock de ciclo de vida em `comandos/servidor.py` para impedir `/iniciar` e `/parar` simultâneos (retornando aviso amigável se já houver uma operação em curso).
  - Lock de whitelist em `comandos/whitelist.py` para serializar operações offline em `whitelist.json`.
- [ ] **Ajustar fluxo de `/iniciar` e `/kick` (`comandos/servidor.py`):**
  - Diferenciar servidor **online** vs **carregando** quando `/iniciar` for chamado com o processo Java ativo.
  - Sanitizar caracteres de controle e limitar tamanho do `motivo` no `/kick`.
- [ ] **Reduzir duplicação em `comandos/`:**
  - Extrair helper comum para validação de nick e respostas de erro padronizadas.

### Fase 4 — Infraestrutura, Ambiente Docker e Limpeza Documental
- [ ] **Ajustar `botki/start.sh`:** detectar `python3` / `python` dinamicamente mantendo compatibilidade com e sem `venv`.
- [ ] **Ajustar `Dockerfile`:** instalar dependências a partir de `botki/requirements.txt` (garantindo `python-dotenv`) e explicitar `procps` no `apt-get`.
- [ ] **Limpeza:** remover `botki/playit.log` legado do diretório e revisar `.gitignore` (se desejar mantê-lo enxuto e alinhado ao projeto).
- [ ] **Atualizar `botki/README.md`:** sincronizar estrutura de arquivos, lista completa de comandos (`/log`, `/kick`, `/whitelist` público) e instruções atuais.

---

## 4. Melhorias Opcionais (Backlog de Evolução)

Estas sugestões **não são necessárias** para a refatoração estrutural acima, mas agregam bastante valor ao uso no celular/Discord se você quiser incluí-las depois:

1. **Verificação de resposta real do console no `/add` e `/remover` online:** capturar as últimas linhas da sessão `minecraft` via `tmux capture-pane` após enviar `whitelist add/remove` para confirmar ao ADM se o PaperMC aceitou ou se o jogador já estava na lista / não existe.
2. **Mais contexto no `/status`:** exibir endereço do túnel Playit (extraído da tela do `tmux` se disponível) e quantidade/lista de jogadores online ou uso de memória do processo Java (importante no Android).
3. **Healthcheck / Alerta proativo de queda:** uma tarefa em background (`discord.ext.tasks` ou `asyncio.Task`) que verifica periodicamente se o Playit ou o servidor caíram inesperadamente (sem `/parar`) e avisa em um canal configurado (`CANAL_AVISOS_ID` opcional no `.env`).
4. **Testes automatizados unitários (sem precisar subir Discord real):** testes com `pytest` + mocks de `tmux`/`subprocess` para `nick_valido()`, `ler_whitelist()`/`salvar_whitelist()`, `playit_ativo()` (testando strings reais capturadas de `tmux`) e cálculo de tamanho do `/log`.

---

## 5. Ordem Sugerida de Execução e Validação

1. **Aprovação do escopo:** definir quais fases (1 a 4) e eventuais itens do backlog entram agora.
2. **Implementação incremental:** aplicar Fase 1 + Fase 2 primeiro (ou fase a fase), mantendo os nomes de comandos slash intactos para não quebrar permissões já configuradas no Discord.
3. **Validação por você no Docker (`lab-mc`):** testar `/help`, `/status`, `/iniciar`, `/log`, `/whitelist`, `/add`, `/remover`, `/kick` e `/parar`, incluindo cenários de erro (nick inválido, comando simultâneo, servidor carregando).
4. **Deploy no Termux:** atualizar via `git pull`, revisar `.env` e validar em produção com `proot-distro` + Playit.
