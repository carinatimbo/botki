# Contexto do Projeto — BotKi (v1.1.2)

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
- **Peculiaridade do Playit no Termux:** O binário do Playit roda dentro de um container Ubuntu gerenciado pelo `proot-distro` (`proot-distro login ubuntu --shared-tmp -- env HOME=/root /usr/local/bin/playit`).
  - *Regra crítica:* O Playit exige um **terminal interativo (TTY)** real para manter sua interface TUI e sessão de controle autenticada. **Nunca** redirecione o `stdout` do Playit para arquivo (`> playit.log`), pois isso quebra o TTY e trava o agente em `SessionNotSetup`. O monitoramento da saída do Playit é feito via `tmux capture-pane`.
- **Estabilidade Android:** O Termux opera com `Acquire wakelock` ativo para evitar que o sistema operacional mate a JVM ou o Python em segundo plano.

### Desenvolvimento (Docker / Linux local)
- Desenvolvido e testado localmente em um container Linux (`lab-mc`), onde o Python roda globalmente (sem necessidade obrigatória de `venv`) e o comando `proot-distro` pode ser emulado por um wrapper shell.
- Scripts de inicialização (como o `start.sh`) devem usar shebang portável (`#!/usr/bin/env bash`) e verificar se `venv/bin/activate` existe antes de tentar ativá-lo.

---

## 4. Arquitetura e Estrutura de Arquivos

* `bot.py` — Ponto de entrada: inicializa o `Client`, `CommandTree`, registra módulos e sincroniza comandos slash.
* `config.py` — Carrega `.env`, define constantes (`SESSAO_TMUX`, `SESSAO_PLAYIT`, `ARQUIVO_LOG`, etc.), função `log()` (console + `bot.log`) e sanitização `nick_valido()`.
* `start.sh` — Script de inicialização compatível com Termux (com `venv`) e Linux/Docker (sem `venv`) via `tmux`.
* `requirements.txt` — Dependências (`discord.py`, `python-dotenv`, `tzdata`).
* `.env` — Variáveis de ambiente locais (não versionado).
* `bot.log` — Arquivo de log gerado automaticamente pelo Python (não versionado).
* `backup.log` — Log do último backup (recriado a cada execução, não versionado).
* `comandos/`
  * `comum.py` — Decorador `@comando_adm` e helpers compartilhados de validação de nick, respostas de erro, leitura das últimas linhas de arquivo e truncamento seguro de 2000 caracteres.
  * `backup.py` — `/backup` (ADM): status, horário e log do último backup.
  * `geral.py` — Comandos públicos e utilitários: `/saudacao`, `/bombot`, `/help` e `/log` (ADM).
  * `servidor.py` — Ciclo de vida e moderação/consulta em jogo: `/status`, `/jogadores`, `/iniciar`, `/parar` (ADM), `/aviso` (ADM) e `/kick` (ADM).
  * `whitelist.py` — Gerenciamento da whitelist: `/whitelist`, `/add` (ADM) e `/remover` (ADM).
* `servicos/`
  * `sistema.py` — Integração com OS, sockets, `pgrep`, `server.properties` e `tmux` (Minecraft e Playit). Também concentra o `LOCK_CICLO_VIDA` (compartilhado por `/iniciar`, `/parar` e backup), `parar_minecraft()` e `aguardar_minecraft_pronto()`.
  * `backup_service.py` — Fluxo de backup: contagem regressiva no chat, parada segura, compactação (`tar`), upload e retenção (`rclone`), timeout global, `backup.log` e religamento do servidor.
  * `whitelist_service.py` — Leitura/escrita direta de `whitelist.json`, geração de UUID offline e consulta à API da Mojang.

---

## 5. Funcionalidades Implementadas (v1.1.2)

### Comandos Gerais (Todos os jogadores)
- `/saudacao`: Saudação personalizada do bot.
- `/bombot`: Resposta carinhosa de agradecimento.
- `/help`: Lista dinamicamente todos os comandos registrados na `CommandTree`, separando comandos públicos de comandos restritos a ADM.
- `/status`: Verifica em tempo real se o processo Java (`paper.jar`) está ativo, se a porta `25565` está aceitando conexões TCP e se o túnel Playit está realmente conectado.
- `/jogadores`: Envia `list` para o console do PaperMC via `tmux`, lê a resposta na tela do console e exibe os jogadores online no momento.
- `/iniciar`: Protegido por `LOCK_CICLO_VIDA`. Tenta subir o túnel Playit (com `remain-on-exit on` temporário e limpeza de órfãos via `/proc`) e inicia a sessão `minecraft` no `tmux`, aguardando a porta `25565` abrir antes de avisar os jogadores. Mesmo se o Playit falhar, continua iniciando o PaperMC e informa a falha do Playit na resposta final.
- `/whitelist`: Exibe os jogadores atualmente cadastrados no `whitelist.json`.

### Comandos Administrativos (Restritos a `CARGO_ADMIN_ID`)
- `/parar`: Envia `stop` no console do PaperMC via `tmux send-keys`, aguarda o encerramento limpo do processo Java e também encerra o túnel do Playit (`parar_playit()`). Se o Minecraft já estiver offline mas o Playit ainda estiver rodando, encerra o Playit.
- `/add <nick>`: Se o servidor estiver online, envia `whitelist add <nick>` diretamente no console via `tmux`. Se estiver offline, edita o `whitelist.json` diretamente (buscando o UUID oficial na API da Mojang quando `online-mode=true`, ou gerando UUID offline v3 quando `online-mode=false`). Nicks Bedrock (com prefixo `.`) são aceitos na validação de caracteres.
- `/remover <nick>`: Se o servidor estiver online, envia `whitelist remove <nick>` via `tmux`; se estiver offline, remove o jogador diretamente do `whitelist.json`.
- `/kick <nick> [motivo]`: Expulsa um jogador conectado enviando `kick` no console do servidor (implementado em `comandos/servidor.py`).
- `/aviso <mensagem>`: Envia uma mensagem de aviso para todos os jogadores online no servidor executando `say [AVISO] ...` no console via `tmux`.
- `/log [linhas]`: Retorna as últimas `N` linhas (padrão `20`, máximo `100`) do `bot.log` acompanhadas de uma captura ao vivo (`tmux capture-pane`) da tela atual do Playit, respeitando o limite de 2000 caracteres do Discord via resposta efêmera.
- `/backup`: Mostra o status (`SUCESSO`, `FALHA` com motivo, `EM ANDAMENTO` ou `INTERROMPIDO`), horários, duração, tamanho e o conteúdo do `backup.log` do último backup (resposta efêmera).

### Backup Automático (opcional, `BACKUP_ATIVO=true`)
- Agendado com `discord.ext.tasks.loop(time=...)` no horário `BACKUP_HORARIO` (fuso `BACKUP_FUSO`).
- Se o servidor estiver online: contagem regressiva no chat (5 min, 1 min, 10s), parada segura e religamento ao final. Se estava offline, permanece offline.
- Compacta `PASTA_SERVIDOR` em `.tar.gz` temporário (exclui `cache/`, `libraries/`, `versions/`, `logs/*.gz`, `*.tmp` e `session.lock`), envia com `rclone copy` e aplica retenção por quantidade mantendo os `BACKUP_RETENCAO_QUANTIDADE` arquivos mais recentes (`rclone lsf` + `rclone deletefile`, apenas arquivos `backup-tribu-ki-*.tar.gz`). Durante o backup, o Playit não é parado.
- Todo o ciclo é limitado por `BACKUP_TIMEOUT_MINUTOS`; ao estourar, os subprocessos `tar`/`rclone` são encerrados, o temporário é apagado e o servidor é religado se estava online.

---

## 6. Variáveis de Ambiente (`.env`)
- `DISCORD_TOKEN`: Token de autenticação do bot no Discord.
- `PASTA_SERVIDOR`: Caminho absoluto da pasta onde está o `paper.jar` e o `start.sh` do Minecraft.
- `COMANDO_PLAYIT`: Comando completo para iniciar o Playit no ambiente hospedeiro.
- `CARGO_ADMIN_ID`: ID numérico do cargo no Discord autorizado a rodar comandos restritos.
- `NOME_ADMIN` (opcional): Nome exibido nas mensagens de erro (padrão `Frank`).
- `DISCORD_GUILD_ID` (opcional): Sincroniza os comandos slash instantaneamente em um servidor de testes.
- `BACKUP_ATIVO` (opcional, padrão `false`): Liga o backup automático diário.
- `BACKUP_HORARIO` (padrão `04:00`): Aceita `04:00`, `3:00`, `03:00AM`, `03:00 AM`, `11:30PM`, `4am`.
- `BACKUP_FUSO` (padrão `America/Sao_Paulo`): Fuso do agendamento e dos horários do `backup.log`.
- `BACKUP_TIMEOUT_MINUTOS` (padrão `60`), `BACKUP_RETENCAO_QUANTIDADE` (padrão `2`, com fallback legado para `BACKUP_RETENCAO_DIAS`), `RCLONE_REMOTE` (padrão `gdrive`) e `BACKUP_DESTINO_DRIVE` (padrão `Backups-Minecraft`).

---

## 7. Diretrizes para o Agente de IA
1. **Modularidade:** Manter a separação estrita de responsabilidades — lógica de comandos Discord em `comandos/`, manipulação de sistema/arquivos em `servicos/` e configurações globais em `config.py`.
2. **Assincronismo:** Nunca bloquear o *event loop* do `discord.py` com `time.sleep()`; usar sempre `await asyncio.sleep()` em funções `async`.
3. **Segurança:** Sanitizar entradas de usuário (como nicks do Minecraft via `nick_valido()`) antes de enviá-las para `tmux send-keys` ou `subprocess` para evitar *command injection*. Nunca expor tokens ou `.env`.
4. **Compatibilidade Android/Termux:** Levar em conta limitações de memória RAM do celular, paths do Termux/proot-distro e a necessidade de manter sessões `tmux` limpas sem processos órfãos.