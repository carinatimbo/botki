# BotKi — Bot de Gerenciamento do Servidor Minecraft

Bot do Discord desenvolvido em Python (`discord.py`) para controlar e monitorar o servidor Minecraft PaperMC hospedado no Termux (Android), incluindo gerenciamento automático do túnel Playit.gg (rodando via `proot-distro` Ubuntu) e controle de whitelist.

---

## Como o projeto funciona

O BotKi opera como uma ponte entre o Discord e as sessões em segundo plano (`tmux`) do Termux:

* **Gerenciamento de Sessões (`tmux`):** Mantém três processos isolados rodando em segundo plano no celular sem travar o terminal:
  * `botki`: o próprio bot do Discord (gravando logs em `bot.log`).
  * `minecraft`: o console do servidor PaperMC (`./start.sh`).
  * `playit`: o túnel de rede Playit.gg dentro do Ubuntu (`proot-distro`).
* **Monitoramento Inteligente:**
  * Verifica se o processo Java (`paper.jar`) e o túnel (`playit`) estão ativos via `pgrep`.
  * Testa a porta TCP `25565` via `socket` para avisar no Discord apenas no segundo exato em que o mundo terminar de carregar e estiver pronto para conexão.
  * Se o servidor já estiver ligado mas o Playit cair, o `/iniciar` religa apenas o túnel sem reiniciar o Minecraft.
* **Whitelist Híbrida (Online e Offline):**
  * Com o servidor **online**, envia `whitelist add/remove` direto no console do Paper via `tmux`.
  * Com o servidor **offline**, edita o `whitelist.json` diretamente, calculando o UUID offline (`OfflinePlayer:<nick>`) ou consultando a API da Mojang conforme o `online-mode` do `server.properties`.
* **Backup Automático (opcional):**
  * Todo dia no horário configurado, avisa os jogadores no chat (5 min antes), desliga o servidor com segurança, compacta a pasta em `.tar.gz` e envia para o Google Drive via `rclone`.
  * Remove backups antigos do Drive conforme a retenção configurada e religa o servidor se ele estava online antes.
  * O resultado do último backup fica em `backup.log` e pode ser consultado com `/backup`.

---

## Estrutura de Arquivos

```text
botki/
├── bot.py                        # Ponto de entrada: inicializa o bot, sincroniza comandos e trata erros
├── config.py                     # Carrega variáveis do .env, logs rotativos e validação de nicks
├── start.sh                      # Script de inicialização no tmux (abre o console do bot automaticamente)
├── requirements.txt              # Dependências Python (discord.py, python-dotenv, tzdata)
├── .env.example                  # Modelo de variáveis de ambiente
├── servicos/
│   ├── sistema.py                # Controle assíncrono de processos (pgrep), porta 25565, tmux e server.properties
│   ├── backup_service.py         # Backup: compactação (tar), upload/retenção (rclone), timeout e backup.log
│   └── whitelist_service.py      # Manipulação atômica do whitelist.json e geração/consulta assíncrona de UUID
└── comandos/
    ├── comum.py                  # Decorador de ADM e helpers compartilhados de validação/resposta
    ├── backup.py                 # /backup
    ├── geral.py                  # /saudacao, /bombot, /help, /log
    ├── servidor.py               # /iniciar, /parar, /status, /jogadores, /aviso, /kick
    └── whitelist.py              # /whitelist, /add, /remover
```

---

## Comandos Disponíveis

### Para todos os jogadores
* **`/iniciar`** — Liga o túnel do Playit e inicia o servidor do Minecraft, avisando no chat quando estiver pronto para entrar (ou religa apenas o Playit se o Minecraft já estiver rodando).
* **`/status`** — Mostra se o servidor está online, carregando ou offline, além do status do túnel do Playit.
* **`/jogadores`** — Lista os jogadores que estão online no momento no servidor.
* **`/whitelist`** — Lista todos os jogadores autorizados na whitelist.
* **`/help`** — Exibe todos os comandos disponíveis no chat.
* **`/saudacao`** / **`/bombot`** — Interações rápidas com o bot.

### Exclusivos para ADMs (restritos por cargo)
* **`/parar`** — Salva o mundo (`stop`) e desliga o servidor e o túnel do Playit com segurança.
* **`/add <nick>`** — Adiciona um jogador (Java ou Bedrock) na whitelist.
* **`/remover <nick>`** — Remove um jogador da whitelist.
* **`/kick <nick> [motivo]`** — Expulsa um jogador que esteja online no momento.
* **`/aviso <mensagem>`** — Envia uma mensagem de aviso no chat para todos os jogadores online no servidor.
* **`/log [linhas]`** — Exibe as últimas linhas do `bot.log` e a tela ao vivo do Playit no `tmux` (resposta efêmera).
* **`/backup`** — Mostra se o último backup deu certo ou falhou, o horário e o conteúdo do `backup.log` (resposta efêmera).

---

## Como Instalar e Rodar no Termux (Passo a Passo)

### Pré-requisitos no celular
* Termux instalado (preferencialmente via F-Droid).
* Pasta do servidor Minecraft já configurada com um script executável `start.sh` dentro dela.
* Distro Ubuntu configurada no `proot-distro` com o agente `playit` instalado e vinculado à conta.

### 1. Instalar os pacotes necessários no Termux
Abra o Termux e rode:

```bash
pkg update && pkg upgrade -y
pkg install -y python git tmux procps
```
*(O pacote `procps` é obrigatório porque fornece o comando `pgrep` usado pelo bot para detectar o Java e o Playit).*

### 2. Clonar o repositório e instalar as dependências Python
```bash
git clone <URL_DO_REPOSITORIO_AQUI> botki
cd botki
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Configurar as variáveis de ambiente (`.env`)
Crie o arquivo `.env` a partir do modelo:

```bash
cp .env.example .env
nano .env
```

Preencha com os dados reais do servidor (para salvar no `nano`, aperte `Ctrl + O`, `Enter` e `Ctrl + X`):

```env
DISCORD_TOKEN=token
PASTA_SERVIDOR=/minecraft
COMANDO_PLAYIT=proot-distro login ubuntu -- playit
CARGO_ADMIN_ID=123456
```
*(Para pegar o `CARGO_ADMIN_ID`: ative o Modo Desenvolvedor no Discord, vá em **Configurações do Servidor -> Cargos**, clique com o botão direito no cargo de ADM e selecione **Copiar ID do cargo**).*

### 4. Configurar permissões dos comandos ADM no Discord
Para esconder os comandos restritos (`/parar`, `/add`, `/remover`, `/kick`) de membros comuns:
1. No Discord, acesse **Configurações do Servidor -> Integrações -> BotKi**.
2. Clique em cada comando administrativo e adicione o cargo de ADM com permissão verde (**✓**).

### 5. Iniciar o Bot
Dê permissão de execução ao script (caso ainda não tenha) e inicie:

```bash
chmod +x start.sh
./start.sh
```

O comando já inicia o bot em segundo plano e abre o console ao vivo.

### 6. (Opcional) Configurar o backup automático no Google Drive
1. Instale o `rclone` no Termux:
   ```bash
   pkg install -y rclone
   ```
2. Configure o acesso ao Google Drive (crie um remote, por exemplo `gdrive`):
   ```bash
   rclone config
   ```
3. Teste o acesso:
   ```bash
   rclone lsd gdrive:
   ```
4. Ative no `.env` (veja todas as opções no `.env.example`):
   ```env
   BACKUP_ATIVO=true
   BACKUP_HORARIO=04:00
   BACKUP_FUSO=America/Sao_Paulo
   RCLONE_REMOTE=gdrive
   BACKUP_DESTINO_DRIVE=Backups-Minecraft
   BACKUP_RETENCAO_QUANTIDADE=2
   BACKUP_TIMEOUT_MINUTOS=60
   ```
5. Reinicie o bot. No log de inicialização deve aparecer `Backup automatico agendado diariamente para 04:00`.

*(Os arquivos `cache/`, `libraries/`, `versions/`, `logs/*.gz`, `*.tmp` e `session.lock` ficam fora do backup. O `.tar.gz` é gerado na pasta temporária e apagado do celular logo depois do envio.)*

---

## Comandos Úteis no Dia a Dia (Termux)

* **Sair da tela do console sem desligar o bot:**
  Aperte **`Ctrl + B`**, solte e aperte **`D`**.
* **Voltar para a tela de logs do bot:**
  ```bash
  ./start.sh
  ```
* **Ver o console do Minecraft ao vivo:**
  ```bash
  tmux attach -t minecraft
  ```
* **Atualizar o bot quando houver novidades no Git:**
  ```bash
  cd ~/botki && (tmux kill-session -t botki 2>/dev/null || true) && git pull && bash ./start.sh
  ```