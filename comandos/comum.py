from collections import deque
from pathlib import Path
import discord
from discord import app_commands
from config import CARGO_ADMIN_ID, MSG_CONTATO_ADMIN, nick_valido

LIMITE_MENSAGEM_DISCORD = 2000


def ler_ultimas_linhas(caminho: Path, quantidade: int | None = None) -> list[str]:
    """Le as ultimas N linhas de um arquivo sem carrega-lo inteiro na memoria (None = todas)."""
    with open(caminho, "r", encoding="utf-8", errors="replace") as f:
        return [linha.rstrip("\r\n") for linha in deque(f, maxlen=quantidade)]


def montar_mensagem_com_bloco(
    cabecalho: str,
    texto: str,
    rodape: str = "",
    limite: int = LIMITE_MENSAGEM_DISCORD,
) -> str:
    """Monta 'cabecalho + bloco ```text``` + rodape', cortando o inicio do texto para caber no limite do Discord."""
    abertura = "```text\n"
    fechamento = "\n```"
    espaco_disponivel = limite - len(cabecalho) - len(abertura) - len(fechamento) - len(rodape)

    if len(texto) > espaco_disponivel:
        aviso_corte = "... (cortado pelo limite do Discord)\n"
        limite_conteudo = espaco_disponivel - len(aviso_corte)
        if limite_conteudo > 0:
            texto = aviso_corte + texto[-limite_conteudo:]
        else:
            texto = aviso_corte[:max(0, espaco_disponivel)]

    return f"{cabecalho}{abertura}{texto}{fechamento}{rodape}"[:limite]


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
