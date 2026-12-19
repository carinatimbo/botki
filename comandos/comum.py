import discord
from discord import app_commands
from config import CARGO_ADMIN_ID, MSG_CONTATO_ADMIN, nick_valido


def comando_adm(func):
    """Marca o comando como administrativo e aplica permissoes padrao e checagem de cargo."""
    func._eh_adm = True
    app_commands.default_permissions(manage_guild=True)(func)
    app_commands.checks.has_role(CARGO_ADMIN_ID)(func)
    return func


async def validar_nick_ou_responder(interaction: discord.Interaction, nick: str) -> bool:
    """Valida o nick e envia aviso efemero ao usuario se for invalido."""
    if nick_valido(nick):
        return True

    await interaction.response.send_message(
        "Esse nick parece inválido! Usa só letras sem acento, números, `_` (ou `.` no início pro Bedrock) com até 16 caracteres.",
        ephemeral=True,
    )
    return False


async def responder_erro_admin(interaction: discord.Interaction, mensagem_base: str) -> None:
    """Envia mensagem de erro padronizada orientando acionar a administracao."""
    texto = f"{mensagem_base} {MSG_CONTATO_ADMIN}"
    if interaction.response.is_done():
        await interaction.followup.send(texto)
    else:
        await interaction.response.send_message(texto)
