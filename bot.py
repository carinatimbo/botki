import discord 
from discord import app_commands

intents = discord.Intents.default()

class BotKi(discord.Client):
    def __init__(self):
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        await self.tree.sync()

bot = BotKi()

@bot.event
async def on_ready():
    print(f'Bot conectado com sucesso como {bot.user}!')

@bot.tree.command(name="saudacao", description="O bot vai te dar OI")
async def saudacao(interaction: discord.Interaction):
    await interaction.response.send_message("Oi! Eu sou o filho da iBuul =D")

bot.run("token")