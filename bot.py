import os
import asyncio
import socket
import subprocess
from datetime import datetime
from dotenv import load_dotenv
import discord
from discord import app_commands
import json
import uuid
import hashlib
import urllib.request
import urllib.error

# Carrega as variáveis do arquivo .env para o ambiente do sistema
load_dotenv()

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
PASTA_SERVIDOR = os.getenv("PASTA_SERVIDOR", "/app/servidor")
COMANDO_PLAYIT = os.getenv("COMANDO_PLAYIT", "playit")
CARGO_ADMIN_ID = int(os.getenv("CARGO_ADMIN_ID", "0"))

SESSAO_TMUX = "minecraft"
SESSAO_PLAYIT = "playit"

def log(mensagem: str, tipo: str = "INFO"):
    agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    print(f"[{agora}] [{tipo}] {mensagem}", flush=True)

intents = discord.Intents.default()

class BotKi(discord.Client):
    def __init__(self):
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        log("Sincronizando comandos slash com o Discord...")
        await self.tree.sync()
        log("Comandos slash sincronizados com sucesso.")

bot = BotKi()

def servidor_online_mode() -> bool:
    props_path = os.path.join(PASTA_SERVIDOR, "server.properties")
    if not os.path.exists(props_path):
        return True
    with open(props_path, "r", encoding="utf-8") as f:
        for linha in f:
            if linha.strip().startswith("online-mode="):
                return linha.strip().split("=", 1)[1].lower() == "true"
    return True

def processo_java_ativo() -> bool:
    resultado = subprocess.run(
        ["pgrep", "-f", "paper.jar"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    return resultado.returncode == 0

def servidor_pronto_para_entrar(porta: int = 25565) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1.0)
        return s.connect_ex(("127.0.0.1", porta)) == 0

def playit_ativo() -> bool:
    resultado = subprocess.run(
        ["pgrep", "-f", "playit"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    return resultado.returncode == 0

async def iniciar_playit() -> tuple[bool, str]:
    if playit_ativo():
        return True, ""

    log(f"Playit nao detectado. Abrindo sessao tmux '{SESSAO_PLAYIT}'...")
    res_playit = subprocess.run(
        ["tmux", "new-session", "-d", "-s", SESSAO_PLAYIT, COMANDO_PLAYIT],
        capture_output=True,
        text=True
    )
    await asyncio.sleep(2)

    if res_playit.returncode != 0 or not playit_ativo():
        erro_playit = res_playit.stderr.strip() or "O processo do Playit fechou logo apos iniciar."
        log(f"Falha ao iniciar o Playit: {erro_playit}", "ERRO")
        return False, erro_playit

    log("Playit iniciado com sucesso.")
    return True, ""

def gerar_uuid_offline(nick: str) -> str:
    # Padrão oficial do Minecraft para OfflinePlayer:<nick> (UUID v3)
    hash_md5 = hashlib.md5(f"OfflinePlayer:{nick}".encode("utf-8")).digest()
    byte_array = bytearray(hash_md5)
    byte_array[6] = (byte_array[6] & 0x0F) | 0x30
    byte_array[8] = (byte_array[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(byte_array)))

def buscar_uuid_mojang(nick: str) -> str | None:
    url = f"https://api.mojang.com/users/profiles/minecraft/{nick}"
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            if resp.status == 200:
                dados = json.loads(resp.read().decode("utf-8"))
                raw = dados["id"]
                return str(uuid.UUID(hex=raw))
    except Exception:
        return None
    return None

@bot.event
async def on_ready():
    log(f"Bot conectado com sucesso como {bot.user}!")

@bot.tree.command(name="saudacao", description="O bot vai te dar OI")
async def saudacao(interaction: discord.Interaction):
    log(f"Comando /saudacao executado por {interaction.user}")
    await interaction.response.send_message("Oi! Eu sou o filho da iBuul =D")

@bot.tree.command(name="bombot", description="Agradeça o bot pelos serviços dele!")
async def bombot(interaction: discord.Interaction):
    log(f"Comando /bombot executado por {interaction.user}")
    await interaction.response.send_message("OOwnti, obrigada! Eu sempre faço meu melhor =D")

@bot.tree.command(name="iniciar", description="Inicia o servidor (ou religa o Playit) e avisa quando estiver pronto")
async def iniciar(interaction: discord.Interaction):
    log(f"Comando /iniciar solicitado por {interaction.user}")

    # Caso o Minecraft já esteja aberto ou carregando
    if processo_java_ativo():
        if not playit_ativo():
            log("Minecraft ja esta rodando, mas Playit estava parado. Iniciando apenas o Playit...")
            await interaction.response.send_message("O servidor do Minecraft já tá rodando, mas vi que o **Playit tava parado**. Vou ligar o túnel agora pra vocês conseguirem entrar!")

            sucesso, _ = await iniciar_playit()
            if sucesso:
                await interaction.followup.send("Prontinho! O **Playit tá ONLINE** agora, já podem entrar no servidor =D!")
            else:
                await interaction.followup.send("Tentei ligar o Playit mas não deu certo =(. Pede pro Frank olhar os logs.")
            return

        log("Tentativa de inicio ignorada: Minecraft e Playit ja estao ativos.")
        await interaction.response.send_message("O servidor e o Playit já estão rodando! Pode entrar lá =D")
        return

    # Fluxo normal: ambos estão parados
    await interaction.response.send_message("Iniciando o servidor do Minecraft... Espera um pouquim ai que eu te aviso quando der certo.")

    sucesso_playit, _ = await iniciar_playit()
    if not sucesso_playit:
        await interaction.followup.send("Não consegui ligar o túnel do Playit pro pessoal de fora entrar =(. Pede pro Frank olhar os logs.")
        return

    log(f"Abrindo sessao tmux '{SESSAO_TMUX}' na pasta '{PASTA_SERVIDOR}'...")
    resultado = subprocess.run(
        ["tmux", "new-session", "-d", "-s", SESSAO_TMUX, "-c", PASTA_SERVIDOR, "./start.sh"],
        capture_output=True,
        text=True
    )

    if resultado.returncode != 0:
        erro_detalhe = resultado.stderr.strip() or "Erro desconhecido ao executar o tmux."
        log(f"Falha ao executar tmux: {erro_detalhe}", "ERRO")
        await interaction.followup.send("Não foi possível iniciar o servidor. Pede pro Frank olhar os logs.")
        return

    await asyncio.sleep(2)

    tempo_maximo = 120
    intervalo = 2

    for segundo in range(0, tempo_maximo, intervalo):
        if not processo_java_ativo():
            log("O processo Java encerrou inesperadamente durante a inicializacao.", "ERRO")
            await interaction.followup.send("O servidor fechou sozinho quando tava abrindo, não sei porque =(. Pede pro Frank olhar os logs.")
            return

        if servidor_pronto_para_entrar():
            log(f"Servidor pronto e aceitando conexoes (levou ~{segundo + 2}s).")
            await interaction.followup.send(f"Servidor **ONLINE** e pronto para jogar, divirta-se =D! (Iniciado em ~{segundo + 2}s)")
            return

        await asyncio.sleep(intervalo)

    log("Timeout: o servidor demorou mais de 120s para abrir a porta.", "ERRO")
    await interaction.followup.send("O servidor iniciou, mas está demorando muito para abrir. Espera um pouquim e use `/status` pra ver se deu certo.")

@bot.tree.command(name="parar", description="Desliga o servidor do Minecraft")
@app_commands.default_permissions(manage_guild=True) # Por padrão no Discord, já restringe a moderadores/admins
@app_commands.checks.has_role(CARGO_ADMIN_ID) # Valida o cargo exato no código
async def parar(interaction: discord.Interaction):
    log(f"Comando /parar solicitado por {interaction.user}")

    if not processo_java_ativo():
        log("Tentativa de parada ignorada: servidor ja esta offline.")
        await interaction.response.send_message("O servidor já tá desligado!")
        return

    await interaction.response.send_message("Salvando o mundo e desligando o servidor... Espera um pouquim pra garantir que fechou direitinho.")
    log(f"Enviando comando 'stop' para a sessao tmux '{SESSAO_TMUX}'...")

    # Envia 'stop' + Enter para o console do Paper dentro do tmux
    resultado = subprocess.run(
        ["tmux", "send-keys", "-t", SESSAO_TMUX, "stop", "Enter"],
        capture_output=True,
        text=True
    )

    if resultado.returncode != 0:
        erro_detalhe = resultado.stderr.strip() or "Nao foi possivel enviar 'stop' para a sessao tmux."
        log(f"Falha ao enviar 'stop' no tmux: {erro_detalhe}", "ERRO")
        await interaction.followup.send("Não consegui mandar o comando de desligar pro console =(. Pede pro Frank olhar os logs.")
        return

    # Aguarda até 60 segundos para o Paper salvar os chunks e encerrar o processo Java
    for segundo in range(0, 60, 2):
        await asyncio.sleep(2)
        if not processo_java_ativo():
            log(f"Servidor encerrado com seguranca (levou ~{segundo + 2}s).")
            await interaction.followup.send("Servidor **OFFLINE**! Mundo salvo e tudo desligado com segurança =D")
            return

    log("Timeout: o processo Java ainda nao encerrou apos 60s do comando 'stop'.", "ERRO")
    await interaction.followup.send("Mandei o comando pra desligar, mas ele tá demorando mais que o normal pra fechar. Dá uma olhada com `/status` daqui a pouco.")

# Tratador global para quando alguém sem o cargo tentar usar um comando restrito
@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingRole):
        log(f"Acesso negado para {interaction.user} no comando /{interaction.command.name} (cargo ausente).", "ERRO")
        await interaction.response.send_message(
            f"Opa! Só quem tem é ADM pode usar esse comando.",
            ephemeral=True
        )
    else:
        log(f"Erro inesperado no comando /{interaction.command.name}: {error}", "ERRO")
        if not interaction.response.is_done():
            await interaction.response.send_message("Deu algum erro estranho aqui =(. Pede pro Frank olhar os logs.", ephemeral=True)

@bot.tree.command(name="status", description="Verifica se o servidor do Minecraft e o Playit estão online")
async def status(interaction: discord.Interaction):
    log(f"Comando /status solicitado por {interaction.user}")

    mc_pronto = servidor_pronto_para_entrar()
    mc_processo = processo_java_ativo()
    tunnel_on = playit_ativo()

    if mc_pronto and tunnel_on:
        await interaction.response.send_message("O servidor está **ONLINE** e o túnel do Playit também! Já dá pra entrar e jogar =D")
    elif mc_pronto and not tunnel_on:
        await interaction.response.send_message("O servidor do Minecraft está **ONLINE**, mas o **Playit está OFF**, então não dá pra acessar externamente =(. Usa `/iniciar` que eu ligo o Playit pra você!")
    elif mc_processo:
        estado_playit = "online" if tunnel_on else "offline"
        await interaction.response.send_message(f"O servidor ainda está **CARREGANDO**... (O Playit tá {estado_playit} no momento). Espera só mais um pouquim!")
    else:
        estado_playit = "online" if tunnel_on else "offline"
        await interaction.response.send_message(f"O servidor está **OFFLINE** (Playit {estado_playit}). Usa `/iniciar` quando quiser abrir!")

@bot.tree.command(name="whitelist", description="Lista todos os jogadores que estão na whitelist")
async def listar_whitelist(interaction: discord.Interaction):
    log(f"Comando /whitelist solicitado por {interaction.user}")
    caminho_whitelist = os.path.join(PASTA_SERVIDOR, "whitelist.json")

    try:
        if not os.path.exists(caminho_whitelist):
            log("Arquivo whitelist.json nao encontrado ao listar.")
            await interaction.response.send_message("Ainda não tem ninguém na whitelist (nem criaram o arquivo =P)!")
            return

        with open(caminho_whitelist, "r", encoding="utf-8") as f:
            whitelist = json.load(f)

        # Extrai apenas os nicks válidos e ordena em ordem alfabética
        nicks = sorted(
            [item["name"] for item in whitelist if item.get("name")],
            key=str.lower
        )

        if not nicks:
            await interaction.response.send_message("Num tem ninguem nessa lista naum =P")
            return

        # Evita erro de formatação no Discord caso algum nick tenha underline (ex: _Player_)
        lista_formatada = "\n".join(f"• `{nick}`" for nick in nicks)
        total = len(nicks)

        # Garante que a mensagem não estoure o limite de 2000 caracteres do Discord
        mensagem = f"**Galera que pode entrar ({total}):**\n{lista_formatada}"
        if len(mensagem) > 1950:
            mensagem = mensagem[:1950] + "\n... *(lista truncada)*"

        await interaction.response.send_message(mensagem)

    except Exception as e:
        log(f"Erro ao ler whitelist.json: {e}", "ERRO")
        await interaction.response.send_message("Deu ruim na hora de ler a whitelist =(. Pede pro Frank olhar os logs.")

@bot.tree.command(name="add", description="Adiciona um jogador na whitelist do servidor")
@app_commands.describe(nick="Nick exato do jogador no Minecraft")
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_role(CARGO_ADMIN_ID)
async def add(interaction: discord.Interaction, nick: str):
    nick = nick.strip()
    log(f"Comando /add '{nick}' solicitado por {interaction.user}")

    # Validação básica de caracteres para evitar injeção de comandos no tmux
    if not nick.replace("_", "").replace(".", "").isalnum() or len(nick) > 16:
        await interaction.response.send_message(
            "Esse nick parece inválido! Usa só letras, números, `_` (ou `.` pro Bedrock) com até 16 caracteres.",
            ephemeral=True
        )
        return

    # 1. Se o servidor estiver ONLINE, manda direto pelo console do tmux
    if processo_java_ativo():
        log(f"Servidor ativo: enviando 'whitelist add {nick}' pelo tmux...")
        resultado = subprocess.run(
            ["tmux", "send-keys", "-t", SESSAO_TMUX, f"whitelist add {nick}", "Enter"],
            capture_output=True,
            text=True
        )

        if resultado.returncode != 0:
            log(f"Falha ao enviar whitelist add no tmux: {resultado.stderr}", "ERRO")
            await interaction.response.send_message("Não consegui mandar o comando pro console do servidor =(. Pede pro Frank olhar os logs.")
            return

        log(f"Comando whitelist add {nick} enviado com sucesso.")
        await interaction.response.send_message(f"Mandei adicionar **{nick}** na whitelist direto no console do servidor! Já pode tentar entrar =D")
        return

    # 2. Se o servidor estiver OFFLINE, edita o whitelist.json direto na pasta
    await interaction.response.defer()
    caminho_whitelist = os.path.join(PASTA_SERVIDOR, "whitelist.json")

    try:
        if os.path.exists(caminho_whitelist):
            with open(caminho_whitelist, "r", encoding="utf-8") as f:
                whitelist = json.load(f)
        else:
            whitelist = []

        # Verifica se o nick já existe (ignorando maiúsculas/minúsculas)
        if any(item.get("name", "").lower() == nick.lower() for item in whitelist):
            log(f"Jogador '{nick}' ja estava no whitelist.json.")
            await interaction.followup.send(f"O jogador **{nick}** já tá na whitelist!")
            return

        # Define o UUID conforme o online-mode do server.properties
        if servidor_online_mode():
            player_uuid = buscar_uuid_mojang(nick)
            if not player_uuid:
                log(f"Nick '{nick}' nao encontrado na API da Mojang (online-mode=true).", "ERRO")
                await interaction.followup.send(f"Não achei nenhuma conta original da Mojang com o nick **{nick}** =(. Confere se digitou certinho!")
                return
        else:
            player_uuid = gerar_uuid_offline(nick)

        whitelist.append({
            "uuid": player_uuid,
            "name": nick
        })

        with open(caminho_whitelist, "w", encoding="utf-8") as f:
            json.dump(whitelist, f, indent=2, ensure_ascii=False)

        log(f"Jogador '{nick}' ({player_uuid}) adicionado ao whitelist.json com sucesso.")
        await interaction.followup.send(f"Prontinho! Adicionei **{nick}** na whitelist. Assim que o servidor ligar, já pode entrar =D")

    except Exception as e:
        log(f"Erro ao manipular whitelist.json: {e}", "ERRO")
        await interaction.followup.send("Deu ruim na hora de salvar o arquivo da whitelist =(. Pede pro Frank olhar os logs.")

@bot.tree.command(name="remover", description="Remove um jogador da whitelist do servidor")
@app_commands.describe(nick="Nick exato do jogador no Minecraft")
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_role(CARGO_ADMIN_ID)
async def remover(interaction: discord.Interaction, nick: str):
    nick = nick.strip()
    log(f"Comando /remover '{nick}' solicitado por {interaction.user}")

    # Validação de segurança contra injeção de comandos no tmux
    if not nick.replace("_", "").replace(".", "").isalnum() or len(nick) > 16:
        await interaction.response.send_message(
            "Esse nick parece inválido! Usa só letras, números, `_` (ou `.` pro Bedrock) com até 16 caracteres.",
            ephemeral=True
        )
        return

    # 1. Se o servidor estiver ONLINE, manda direto pelo console do tmux
    if processo_java_ativo():
        log(f"Servidor ativo: enviando 'whitelist remove {nick}' pelo tmux...")
        resultado = subprocess.run(
            ["tmux", "send-keys", "-t", SESSAO_TMUX, f"whitelist remove {nick}", "Enter"],
            capture_output=True,
            text=True
        )

        if resultado.returncode != 0:
            log(f"Falha ao enviar whitelist remove no tmux: {resultado.stderr}", "ERRO")
            await interaction.response.send_message("Não consegui mandar o comando pro console do servidor =(. Pede pro Frank olhar os logs.")
            return

        log(f"Comando whitelist remove {nick} enviado com sucesso.")
        await interaction.response.send_message(f"Mandei remover **{nick}** da whitelist direto no console do servidor!")
        return

    # 2. Se o servidor estiver OFFLINE, remove direto do whitelist.json
    await interaction.response.defer()
    caminho_whitelist = os.path.join(PASTA_SERVIDOR, "whitelist.json")

    try:
        if not os.path.exists(caminho_whitelist):
            log("Arquivo whitelist.json nao encontrado ao tentar remover jogador.")
            await interaction.followup.send("O arquivo da whitelist nem existe ainda, então não tem ninguém lá pra remover!")
            return

        with open(caminho_whitelist, "r", encoding="utf-8") as f:
            whitelist = json.load(f)

        nova_whitelist = [
            item for item in whitelist
            if item.get("name", "").lower() != nick.lower()
        ]

        if len(nova_whitelist) == len(whitelist):
            log(f"Jogador '{nick}' nao encontrado no whitelist.json.")
            await interaction.followup.send(f"O jogador **{nick}** nem tava na whitelist!")
            return

        with open(caminho_whitelist, "w", encoding="utf-8") as f:
            json.dump(nova_whitelist, f, indent=2, ensure_ascii=False)

        log(f"Jogador '{nick}' removido do whitelist.json com sucesso.")
        await interaction.followup.send(f"Prontinho! Tirei **{nick}** da whitelist.")

    except Exception as e:
        log(f"Erro ao remover jogador do whitelist.json: {e}", "ERRO")
        await interaction.followup.send("Deu ruim na hora de salvar o arquivo da whitelist =(. Pede pro Frank olhar os logs.")

@bot.tree.command(name="kick", description="Expulsa um jogador que está online no servidor")
@app_commands.describe(
    nick="Nick exato do jogador no Minecraft",
    motivo="Motivo opcional que vai aparecer pro jogador na tela"
)
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_role(CARGO_ADMIN_ID)
async def kick(interaction: discord.Interaction, nick: str, motivo: str = "Expulso pelo administrador via Discord"):
    nick = nick.strip()
    motivo = motivo.strip()
    log(f"Comando /kick '{nick}' (motivo: '{motivo}') solicitado por {interaction.user}")

    # Validação de segurança do nick para evitar injeção de comandos no tmux
    if not nick.replace("_", "").replace(".", "").isalnum() or len(nick) > 16:
        await interaction.response.send_message(
            "Esse nick parece inválido! Usa só letras, números, `_` (ou `.` pro Bedrock) com até 16 caracteres.",
            ephemeral=True
        )
        return

    # Sanitiza o motivo removendo quebras de linha ou aspas que poderiam quebrar o send-keys
    motivo_limpo = motivo.replace("\n", " ").replace("\r", " ").replace('"', "").replace("'", "")

    # Só funciona se o servidor estiver online
    if not processo_java_ativo():
        log("Tentativa de /kick ignorada: servidor esta offline.")
        await interaction.response.send_message("O servidor tá offline, não tem quem kickar não men")
        return

    comando_mc = f"kick {nick} {motivo_limpo}".strip()
    log(f"Enviando '{comando_mc}' para a sessao tmux '{SESSAO_TMUX}'...")

    resultado = subprocess.run(
        ["tmux", "send-keys", "-t", SESSAO_TMUX, comando_mc, "Enter"],
        capture_output=True,
        text=True
    )

    if resultado.returncode != 0:
        log(f"Falha ao enviar kick no tmux: {resultado.stderr}", "ERRO")
        await interaction.response.send_message("Não consegui mandar o comando pro console do servidor =(. Pede pro Frank olhar os logs.")
        return

    log(f"Comando '{comando_mc}' enviado com sucesso.")
    await interaction.response.send_message(f"Mandei kickar **{nick}** do servidor! (Motivo: *{motivo_limpo}*)")

@bot.tree.command(name="help", description="Mostra todos os comandos que eu sei fazer")
async def help_cmd(interaction: discord.Interaction):
    log(f"Comando /help solicitado por {interaction.user}")

    comandos_gerais = []
    comandos_adm = []

    for cmd in sorted(bot.tree.get_commands(), key=lambda c: c.name):
        # Detecta automaticamente se o comando tem trava de permissão/cargo
        eh_adm = bool(cmd.checks) or (cmd.default_permissions is not None)
        linha = f"• **`/{cmd.name}`** — {cmd.description}"

        if eh_adm:
            comandos_adm.append(linha)
        else:
            comandos_gerais.append(linha)

    texto_gerais = "\n".join(comandos_gerais) or "Nenhum comando geral por aqui."
    texto_adm = "\n".join(comandos_adm) or "Nenhum comando restrito."

    mensagem = (
        "Opa! Aqui tá tudo que eu sei fazer por aqui =D\n\n"
        f"**Comandos pra galera toda:**\n{texto_gerais}\n\n"
        f"**Comandos só pra ADM (quem manda na bagaça):**\n{texto_adm}"
    )

    await interaction.response.send_message(mensagem)

if __name__ == "__main__":
    if not DISCORD_TOKEN:
        log("Variavel DISCORD_TOKEN nao encontrada! Verifique seu arquivo .env.", "ERRO")
        exit(1)

    bot.run(DISCORD_TOKEN)