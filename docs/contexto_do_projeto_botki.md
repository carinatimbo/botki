# Contexto do Projeto — BotKi (v1.4.1)

## 1. Visão Geral e Propósito
O **BotKi** (`botKi#1588`) é um bot de Discord desenvolvido em Python (`discord.py`) para gerenciar remotamente um servidor privado de Minecraft (**Tribu Ki** — PaperMC com crossplay Java/Bedrock) hospedado em um smartphone Android.

O objetivo principal é dar autonomia para os amigos da comunidade ligarem, desligarem, monitorarem e administrarem o servidor direto pelo Discord, sem depender que o dono do celular abra o terminal manualmente toda vez.

## 2. Identidade, Tom e Personalidade
Este é um projeto pessoal feito entre amigos, com uma pegada leve, divertida e informativa:
- **Personalidade do Bot:** O BotKi se apresenta como o *"filho da iBuul"* (criadora do projeto). As mensagens de resposta aos usuários no Discord devem ser naturais, amigáveis, diretas e bem-humoradas, sem parecerem respostas robóticas ou corporativas.
- **Idioma:** Todo o código (nomes de variáveis, funções, arquivos, logs e mensagens de resposta) é escrito em **Português (PT-BR)**, evitando acentuação nos logs de terminal para compatibilidade com diferentes shells.
- **Segurança sem burocracia:** Comandos administrativos são protegidos pelo cargo específico definido em `CARGO_ADMIN_ID` (chamado carinhosamente de "quem manda na bagaça" no `/help`), enquanto comandos de consulta e inicialização ficam livres para todos os jogadores.

---

## 3. Ambiente de Produção vs. Desenvolvimento

### Produção (Celular Android via Termux)
O bot, o servidor Minecraft e o túnel de rede rodam juntos em um smartphone Android usando **Termux**:
- **Gerenciamento de processos:** Tudo roda em sessões isoladas do `tmux`:
  - `botki`: executa o bot em Python (com `venv` ativado via `start.sh`).
  - `minecraft`: executa o servidor PaperMC (`./start.sh` dentro de `PASTA_SERVIDOR`).
  - `playit`: executa o túnel Playit.gg para exposição externa.
- **Peculiaridade do Playit no Termux:** O binário do Playit roda dentro de um container Ubuntu gerenciado pelo `proot-distro` (`proot-distro login ubuntu --shared-tmp -- env HOME=/root /usr/local/bin/playit` ou `playitd` em versões mais recentes).
  - *Regra crítica:* O Playit exige um **terminal interativo (TTY)** real para manter sua interface/sessão autenticada. **Nunca** redirecione o `stdout` do Playit para arquivo (`> playit.log`).
  - *Monitoramento:* Feito exclusivamente via `tmux capture-pane -J` (80 linhas) exigindo a sessão `tmux` `playit` viva (sem fallback de `pgrep`, evitando falsos positivos com processos `<defunct>`). Suporta tanto Playit v0.15 (`tunnel running`, `.ply.gg`, `registered`) quanto Playit v1.2+/v2.1+ (`playit connected`, `tunnels loaded`, `account_status="verified"`, `new tcp client`, `tcp_clients`, `tunnel_id:`), ignorando avisos transitórios/inofensivos (`WARN ... reconnecting reason=SessionNotSetup`, `ERROR ... NetworkUnreachable` em IPv6 e linhas `claim_instructions`).
- **Estabilidade Android:** O Termux opera com `Acquire wakelock` ativo para evitar que o sistema operacional mate a JVM ou o Python em segundo plano.

### Desenvolvimento (Docker / Linux local)
- Desenvolvido e testado localmente em um container Linux Ubuntu 24.04 (`lab-mc`, definido no `Dockerfile` na pasta pai), já equipado com OpenJDK 25, Python em `/opt/venv` (`discord.py`, `python-dotenv`, `tzdata`), `tmux`, `procps`, `rclone`, `playit` (`playitd`) e um wrapper `/usr/local/bin/proot-distro` para emular o comando do Termux.
- Scripts de inicialização (como o `start.sh`) devem usar shebang portável (`#!/usr/bin/env bash`), quebras de linha LF, detectar `python3`/`python` dinamicamente e verificar se `venv/bin/activate` existe antes de ativá-lo.

---

## 4. Arquitetura e Estrutura de Arquivos

* `AGENTS.md` — Guia rápido carregado automaticamente por agentes de IA (apontando para a pasta `docs/`).
* `docs/` — Documentação de contexto, planos de refatoração/backup e análises de incidentes de produção.
* `bot.py` — Ponto de entrada: valida configuração/dependências no startup, inicializa o `Client` e `CommandTree`, registra comandos, sincroniza slash commands (global ou por `DISCORD_GUILD_ID`), trata erros globais (incluindo pós-`defer`) e inicia o agendador diário de backup (`tasks.loop`) quando `BACKUP_ATIVO=true`.
* `config.py` — Carrega `.env`, valida variáveis obrigatórias (`validar_config()`), define constantes (`SESSAO_TMUX`, `SESSAO_PLAYIT`, `TIMEOUT_PARAR_MC`, configurações de backup com parser flexível de horário/fuso), log rotativo (`RotatingFileHandler`, 1 MB / 3 backups) em `bot.log` e validação ASCII estrita `nick_valido()`.
* `start.sh` — Script de inicialização compatível com Termux (com `venv`) e Linux/Docker (sem `venv`) via `tmux`.
* `requirements.txt` — Dependências (`discord.py`, `python-dotenv`, `tzdata`).
* `.env` — Variáveis de ambiente locais (não versionado).
* `bot.log` — Arquivo de log rotativo gerado automaticamente pelo Python (não versionado).
* `backup.log` — Log do último backup (recriado a cada execução, não versionado).
* `comandos/`
  * `comum.py` — Decorador `@comando_adm` e helpers compartilhados de validação de nick, respostas de erro, leitura eficiente das últimas linhas (`deque`) e truncamento seguro de 2000 caracteres.
  * `backup.py` — `/backup` (ADM): status, horário, duração, tamanho e log do último backup.
  * `geral.py` — Comandos públicos e utilitários: `/saudacao`, `/bombot`, `/help` e `/log` (ADM).
  * `servidor.py` — Ciclo de vida e moderação/consulta em jogo: `/status`, `/jogadores`, `/iniciar`, `/parar` (ADM), `/aviso` (ADM) e `/kick` (ADM).
  * `whitelist.py` — Gerenciamento da whitelist (com `asyncio.Lock` nas operações offline): `/whitelist`, `/add` (ADM) e `/remover` (ADM).
* `servicos/`
  * `sistema.py` — Camada 100% assíncrona (`asyncio.create_subprocess_exec`, `asyncio.open_connection`) para `pgrep` (detecção estrita de Java via `pgrep -a -x java` + `paper.jar`), porta `25565`, `server.properties` e `tmux` (consulta unificada de panes via `_listar_panes_tmux()`, saída automática de `copy-mode`, limpeza de linha `C-u` antes do `stop` e diagnóstico de console/PIDs em timeout). Também concentra `LOCK_CICLO_VIDA`, `parar_minecraft()`, `aguardar_minecraft_pronto()` e `listar_jogadores_online()`.
  * `backup_service.py` — Fluxo completo de backup: validação de console/porta, contagem regressiva no chat, parada segura, compactação (`tar`), upload e retenção (`rclone`), timeout global com cancelamento de subprocessos, `backup.log` e religamento seguro do servidor.
  * `whitelist_service.py` — Leitura protegida e escrita atômica (`NamedTemporaryFile` + `os.replace`) de `whitelist.json`, geração de UUID offline v3 e consulta assíncrona à API da Mojang via `aiohttp`.

---

## 5. Funcionalidades Implementadas (v1.4.1)

### Comandos Gerais (Todos os jogadores)
- `/saudacao`: Saudação personalizada do bot.
- `/bombot`: Resposta carinhosa de agradecimento.
- `/help`: Lista dinamicamente todos os comandos registrados na `CommandTree`, separando comandos públicos de comandos restritos a ADM (via marcação explícita de `@comando_adm`).
- `/status`: Verifica em paralelo (`asyncio.gather`) se o processo Java (`paper.jar`) está ativo, se a porta `25565` está aceitando conexões TCP e se o túnel Playit está conectado.
- `/jogadores`: Envia `list` para o console do PaperMC via `tmux`, lê a resposta na tela do console e exibe os jogadores online no momento.
- `/iniciar`: Protegido por `LOCK_CICLO_VIDA`. Sobe o túnel Playit (validando a tela do `tmux` até confirmar conexão, encerrando a sessão em caso de timeout/erro) e inicia a sessão `minecraft` no `tmux`, aguardando a porta `25565` abrir antes de avisar os jogadores. Diferencia servidor online vs. carregando.
- `/whitelist`: Exibe os jogadores atualmente cadastrados no `whitelist.json`.

### Comandos Administrativos (Restritos a `CARGO_ADMIN_ID`)
- `/parar`: Protegido por `LOCK_CICLO_VIDA`. Valida sessão `tmux` viva (rejeitando/reportando Java órfão), sai de `copy-mode`, limpa linha (`C-u`), envia `stop` no console do PaperMC e aguarda o encerramento limpo até `TIMEOUT_PARAR_MC`.
- `/add <nick>`: Se o servidor estiver online, envia `whitelist add <nick>` diretamente no console via `tmux`. Se estiver offline, edita o `whitelist.json` diretamente de forma atômica (buscando o UUID oficial na API da Mojang via `aiohttp` quando `online-mode=true`, ou gerando UUID offline v3 quando `online-mode=false`). Nicks Bedrock (com prefixo `.`) são aceitos na validação ASCII.
- `/remover <nick>`: Se o servidor estiver online, envia `whitelist remove <nick>` via `tmux`; se estiver offline, remove o jogador diretamente do `whitelist.json`.
- `/kick <nick> [motivo]`: Expulsa um jogador conectado enviando `kick` (com motivo sanitizado) no console do servidor.
- `/aviso <mensagem>`: Envia uma mensagem sanitizada de aviso para todos os jogadores online executando `say [AVISO] ...` no console via `tmux`.
- `/log [linhas]`: Retorna as últimas `N` linhas (padrão `20`, máximo `100`) do `bot.log` (lidas com `deque`) acompanhadas de uma captura ao vivo (`tmux capture-pane -J`) da tela atual do Playit, respeitando estritamente o limite de 2000 caracteres do Discord via resposta efêmera.
- `/backup`: Mostra o status (`SUCESSO`, `FALHA` com motivo, `EM ANDAMENTO` ou `INTERROMPIDO`), horários, duração, tamanho e o conteúdo do `backup.log` do último backup (resposta efêmera).

### Backup Automático (opcional, `BACKUP_ATIVO=true`)
- Agendado com `discord.ext.tasks.loop(time=...)` no horário `BACKUP_HORARIO` (fuso `BACKUP_FUSO`), compartilhando `LOCK_CICLO_VIDA`.
- Se o servidor estiver online: valida `sessao_minecraft_viva()`, executa contagem regressiva no chat (5 min, 1 min, 10s) apenas se a porta `25565` estiver aberta, realiza parada segura e religa ao final. Se estava offline, permanece offline.
- Caso o `stop` estoure o tempo mas a porta `25565` já tenha fechado (encerramento em andamento), `_religar_servidor()` aguarda até 60s extras para o Java finalizar antes de religar o servidor, evitando deixá-lo parado.
- Compacta `PASTA_SERVIDOR` em `.tar.gz` temporário (exclui `cache/`, `libraries/`, `versions/`, `logs/*.gz`, `*.tmp` e `session.lock`), envia com `rclone copy` e aplica retenção com `rclone delete --min-age` (apenas arquivos `backup-tribu-ki-*.tar.gz`).
- Todo o ciclo é limitado por `BACKUP_TIMEOUT_MINUTOS`; ao estourar, os subprocessos `tar`/`rclone` são encerrados via `CancelledError`, o temporário é apagado e o servidor é religado se estava online.

---

## 6. Variáveis de Ambiente (`.env`)
- `DISCORD_TOKEN`: Token de autenticação do bot no Discord.
- `PASTA_SERVIDOR`: Caminho absoluto da pasta onde está o `paper.jar` e o `start.sh` do Minecraft.
- `COMANDO_PLAYIT`: Comando completo para iniciar o Playit no ambiente hospedeiro.
- `CARGO_ADMIN_ID`: ID numérico do cargo no Discord autorizado a rodar comandos restritos.
- `NOME_ADMIN` (opcional): Nome exibido nas mensagens de erro (padrão `Frank`).
- `DISCORD_GUILD_ID` (opcional): Sincroniza os comandos slash instantaneamente em um servidor de testes.
- `TIMEOUT_PARAR_MC` (opcional, padrão `150`): Tempo máximo em segundos para aguardar o encerramento do processo Java após o `stop` (folga acima dos dois limites internos de 60s do PaperMC/`MoonriseCommon`).
- `BACKUP_ATIVO` (opcional, padrão `false`): Liga o backup automático diário.
- `BACKUP_HORARIO` (padrão `04:00`): Aceita `04:00`, `3:00`, `03:00AM`, `03:00 AM`, `11:30PM`, `4am`.
- `BACKUP_FUSO` (padrão `America/Sao_Paulo`): Fuso do agendamento e dos horários do `backup.log`.
- `BACKUP_TIMEOUT_MINUTOS` (padrão `60`), `BACKUP_RETENCAO_DIAS` (padrão `7`), `RCLONE_REMOTE` (padrão `gdrive`) e `BACKUP_DESTINO_DRIVE` (padrão `Backups-Minecraft`).

---

## 7. Diretrizes para o Agente de IA
1. **Modularidade:** Manter a separação estrita de responsabilidades — lógica de comandos Discord em `comandos/`, manipulação de sistema/arquivos/backup em `servicos/` e configurações globais em `config.py`. Reaproveitar helpers existentes (`comandos/comum.py`, `_executar_comando`, `LOCK_CICLO_VIDA`, etc.).
2. **Assincronismo:** Nunca bloquear o *event loop* do `discord.py` com `time.sleep()` ou `subprocess.run()`; usar sempre `await asyncio.sleep()`, `asyncio.create_subprocess_exec()` e `asyncio.wait_for()`.
3. **Segurança:** Sanitizar entradas de usuário (como nicks via `nick_valido()` e textos de console via `_sanitizar_texto_console()`) antes de enviá-las para `tmux send-keys` para evitar *command injection*. Nunca expor tokens, `.env` ou `rclone.conf`.
4. **Compatibilidade Android/Termux:** Levar em conta limitações de memória RAM e disco do celular, paths do Termux/proot-distro e a necessidade de manter sessões `tmux` limpas sem processos órfãos.
5. **Fluxo de trabalho:** Não executar testes no Docker nem fazer commits no Git sem solicitação explícita.
