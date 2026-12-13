import socket
import asyncio
import subprocess
from datetime import datetime
import discord
from discord import app_commands

PASTA_SERVIDOR = "/app/servidor"
SESSAO_TMUX = "minecraft"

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

@bot.event
async def on_ready():
    log(f"Bot conectado com sucesso como {bot.user}!")

@bot.tree.command(name="saudacao", description="O bot vai te dar OI")
async def saudacao(interaction: discord.Interaction):
    log(f"Comando /saudacao executado por {interaction.user}")
    await interaction.response.send_message("Oi! Eu sou o filho da iBuul =D")

@bot.tree.command(name="iniciar", description="Inicia o servidor e avisa quando estiver pronto")
async def iniciar(interaction: discord.Interaction):
    log(f"Comando /iniciar solicitado por {interaction.user}")

    if processo_java_ativo():
        log("Tentativa de inicio ignorada: processo Java ja esta ativo.")
        await interaction.response.send_message("O servidor já está rodando ou carregando!")
        return

    # 1. Envia a mensagem imediata no chat (substitui o defer)
    await interaction.response.send_message("Iniciando o servidor do Minecraft... Espera um pouquim ai que eu te aviso quando der certo.")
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
            # 2. Envia uma segunda mensagem no chat quando a porta abrir
            await interaction.followup.send(f"Servidor **ONLINE** e pronto para jogar, diverta-se =D! (Iniciado em ~{segundo + 2}s)")
            return

        await asyncio.sleep(intervalo)

    log("Timeout: o servidor demorou mais de 120s para abrir a porta.", "ERRO")
    await interaction.followup.send("O servidor iniciou, mas está demorando muito para abrir. Espera um pouquim e use `/status` pra ve se deu certo.")

@bot.tree.command(name="status", description="Verifica se o servidor do Minecraft está online")
async def status(interaction: discord.Interaction):
    log(f"Comando /status solicitado por {interaction.user}")

    if servidor_pronto_para_entrar():
        await interaction.response.send_message("O servidor está **ONLINE** e pronto para entrar!")
    elif processo_java_ativo():
        await interaction.response.send_message("O servidor está **CARREGANDO**... Espera um poquim ai man.")
    else:
        await interaction.response.send_message("O servidor está **OFFLINE**.")

bot.run("token")