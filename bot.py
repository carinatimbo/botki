import discord
from discord import app_commands
from config import DISCORD_TOKEN, log
from comandos.geral import registrar_comandos_gerais
from comandos.servidor import registrar_comandos_servidor
from comandos.whitelist import registrar_comandos_whitelist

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

# Registra os grupos de comandos
registrar_comandos_gerais(bot.tree)
registrar_comandos_servidor(bot.tree)
registrar_comandos_whitelist(bot.tree)


@bot.event
async def on_ready():
    log(f"Bot conectado com sucesso como {bot.user}!")


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    if isinstance(error, app_commands.MissingRole):
        log(f"Acesso negado para {interaction.user} no comando /{interaction.command.name} (cargo ausente).", "ERRO")
        await interaction.response.send_message(
            "Opa! Só quem é ADM pode usar esse comando.",
            ephemeral=True,
        )
    else:
        log(f"Erro inesperado no comando /{interaction.command.name}: {error}", "ERRO")
        if not interaction.response.is_done():
            await interaction.response.send_message(
                "Deu algum erro estranho aqui =(. Pede pro Frank olhar os logs.",
                ephemeral=True,
            )


if __name__ == "__main__":
    if not DISCORD_TOKEN:
        log("Variavel DISCORD_TOKEN nao encontrada! Verifique seu arquivo .env.", "ERRO")
        exit(1)

    bot.run(DISCORD_TOKEN)
