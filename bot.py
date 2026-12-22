import shutil
import sys
import discord
from discord import app_commands
from discord.ext import tasks
from config import (
    BACKUP_ATIVO,
    BACKUP_FUSO,
    BACKUP_HORARIO,
    DISCORD_GUILD_ID,
    DISCORD_TOKEN,
    MSG_CONTATO_ADMIN,
    PASTA_SERVIDOR,
    log,
    validar_config,
)
from comandos.backup import registrar_comandos_backup
from comandos.geral import registrar_comandos_gerais
from comandos.servidor import registrar_comandos_servidor
from comandos.whitelist import registrar_comandos_whitelist
from servicos.backup_service import executar_backup, rclone_disponivel

intents = discord.Intents.default()


@tasks.loop(time=BACKUP_HORARIO)
async def  tarefa_backup_diario():
    try:
        await executar_backup(origem="automatico")
    except Exception as e:
        # Nunca deixa a excecao escapar, senao o tasks.loop para de agendar os proximos dias
        log(f"[BACKUP] Erro inesperado na tarefa agendada: {e}", "ERRO")


class BotKi(discord.Client):
    def __init__(self):
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        if DISCORD_GUILD_ID:
            guild = discord.Object(id=DISCORD_GUILD_ID)
            log(f"Sincronizando comandos slash apenas no servidor de testes (guild={DISCORD_GUILD_ID})...")
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            log("Sincronizando comandos slash globais com o Discord...")
            await self.tree.sync()
        log("Comandos slash sincronizados com sucesso.")

        if BACKUP_ATIVO:
            if not tarefa_backup_diario.is_running():
                tarefa_backup_diario.start()
            log(f"Backup automatico agendado diariamente para {BACKUP_HORARIO.strftime('%H:%M')} ({BACKUP_FUSO}).")
            if not rclone_disponivel():
                log("Backup ativo, mas o 'rclone' nao foi encontrado no PATH. Os backups vao falhar.", "AVISO")
        else:
            log("Backup automatico desativado (BACKUP_ATIVO=false).")


bot = BotKi()

# Registra os grupos de comandos
registrar_comandos_gerais(bot.tree)
registrar_comandos_servidor(bot.tree)
registrar_comandos_whitelist(bot.tree)
registrar_comandos_backup(bot.tree)


@bot.event
async def on_ready():
    log(f"Bot conectado com sucesso como {bot.user}!")


async def _responder_erro_interacao(interaction: discord.Interaction, mensagem: str) -> None:
    if interaction.response.is_done():
        await interaction.followup.send(mensagem, ephemeral=True)
    else:
        await interaction.response.send_message(mensagem, ephemeral=True)


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    nome_comando = interaction.command.name if interaction.command else "desconhecido"

    if isinstance(error, (app_commands.MissingRole, app_commands.CheckFailure)):
        log(f"Acesso negado para {interaction.user} no comando /{nome_comando}.", "ERRO")
        await _responder_erro_interacao(
            interaction,
            "Opa! Só quem é ADM pode usar esse comando.",
        )
    elif isinstance(error, app_commands.CommandOnCooldown):
        await _responder_erro_interacao(
            interaction,
            f"Calma aí! Tenta esse comando de novo em {error.retry_after:.0f}s.",
        )
    else:
        log(f"Erro inesperado no comando /{nome_comando}: {error}", "ERRO")
        await _responder_erro_interacao(
            interaction,
            f"Deu algum erro estranho aqui =(. {MSG_CONTATO_ADMIN}",
        )


def _verificar_ambiente() -> None:
    from pathlib import Path

    if not Path(PASTA_SERVIDOR).exists():
        log(f"PASTA_SERVIDOR '{PASTA_SERVIDOR}' ainda nao existe no sistema.", "AVISO")
    for binario in ("tmux", "pgrep"):
        if not shutil.which(binario):
            log(f"Dependencia de sistema '{binario}' nao encontrada no PATH.", "AVISO")


if __name__ == "__main__":
    erros_config = validar_config()
    if erros_config:
        for erro in erros_config:
            log(erro, "ERRO")
        sys.exit(1)

    _verificar_ambiente()
    bot.run(DISCORD_TOKEN)
