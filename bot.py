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

def servidor_online() -> bool:
    resultado = subprocess.run(
        ["tmux", "has-session", "-t", SESSAO_TMUX],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    return resultado.returncode == 0

@bot.event
async def on_ready():
    log(f"Bot conectado com sucesso como {bot.user}!")

@bot.tree.command(name="saudacao", description="O bot vai te dar OI")
async def saudacao(interaction: discord.Interaction):
    log(f"Comando /saudacao executado por {interaction.user}")
    await interaction.response.send_message("Oi! Eu sou o filho da iBuul =D")

@bot.tree.command(name="iniciar", description="Inicia o servidor")
async def iniciar(interaction: discord.Interaction):
    log(f"Comando /iniciar solicitado por {interaction.user}")

    if servidor_online():
        log("Tentativa de inicio ignorada: sessao tmux ja esta ativa.")
        await interaction.response.send_message("O servidor já está rodando!")
        return

    await interaction.response.defer()
    log(f"Abrindo sessao tmux '{SESSAO_TMUX}' na pasta '{PASTA_SERVIDOR}'...")

    resultado = subprocess.run(
        ["tmux", "new-session", "-d", "-s", SESSAO_TMUX, "-c", PASTA_SERVIDOR, "./start.sh"],
        capture_output=True,
        text=True
    )

    await asyncio.sleep(1)

    if resultado.returncode != 0 or not servidor_online():
        erro_detalhe = resultado.stderr.strip() or "Sessao fechou imediatamente apos iniciar (verifique start.sh, permissoes ou eula.txt)."
        log(f"Falha ao iniciar o servidor: {erro_detalhe}", "ERRO")
        await interaction.followup.send("Não foi possível iniciar o servidor. Verifique os logs no console.")
        return

    log("Sessao tmux iniciada e confirmada em execucao.")
    await interaction.followup.send("Iniciando o servidor do Minecraft! Aguarde alguns instantes para entrar.")

bot.run("token")