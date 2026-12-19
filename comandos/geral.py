from collections import deque
from pathlib import Path
import discord
from discord import app_commands
from config import ARQUIVO_LOG, log
from comandos.comum import comando_adm
from servicos.sistema import ler_tela_playit


def _ler_ultimas_linhas(caminho: Path, quantidade: int) -> list[str]:
    with open(caminho, "r", encoding="utf-8", errors="replace") as f:
        return [linha.rstrip("\r\n") for linha in deque(f, maxlen=quantidade)]


def registrar_comandos_gerais(tree: app_commands.CommandTree):
    @tree.command(name="saudacao", description="O bot vai te dar OI")
    async def saudacao(interaction: discord.Interaction):
        log(f"Comando /saudacao executado por {interaction.user}")
        await interaction.response.send_message("Oi! Eu sou o filho da iBuul =D")

    @tree.command(name="bombot", description="Agradeça o bot pelos serviços dele!")
    async def bombot(interaction: discord.Interaction):
        log(f"Comando /bombot executado por {interaction.user}")
        await interaction.response.send_message("OOwnti, obrigada! Eu sempre faço meu melhor =D")

    @tree.command(name="log", description="Mostra as últimas linhas de log do bot")
    @app_commands.describe(linhas="Quantidade de linhas para exibir (padrão: 20, máximo: 100)")
    @comando_adm
    async def ver_log(interaction: discord.Interaction, linhas: app_commands.Range[int, 1, 100] = 20):
        log(f"Comando /log (linhas={linhas}) solicitado por {interaction.user}")

        if not ARQUIVO_LOG.exists():
            await interaction.response.send_message("Ainda não tem nenhum arquivo de log gerado!", ephemeral=True)
            return

        selecionadas = _ler_ultimas_linhas(ARQUIVO_LOG, linhas)
        texto_log = "\n".join(selecionadas) or "(log vazio)"

        bloco_playit = ""
        ultimas_playit = await ler_tela_playit(8)
        if ultimas_playit:
            if len(ultimas_playit) > 450:
                ultimas_playit = "...\n" + ultimas_playit[-450:]
            bloco_playit = f"\n\n**Tela atual do Playit (`tmux`):**\n```text\n{ultimas_playit}\n```"

        cabecalho = f"**Últimas {len(selecionadas)} linhas do BotKi:**\n```text\n"
        rodape = f"\n```{bloco_playit}"
        espaco_disponivel = 2000 - len(cabecalho) - len(rodape)

        if len(texto_log) > espaco_disponivel:
            aviso_corte = "... (cortado pelo limite do Discord)\n"
            limite_conteudo = max(0, espaco_disponivel - len(aviso_corte))
            if limite_conteudo > 0:
                texto_log = aviso_corte + texto_log[-limite_conteudo:]
            else:
                texto_log = aviso_corte[:max(0, espaco_disponivel)]

        mensagem = f"{cabecalho}{texto_log}{rodape}"[:2000]
        await interaction.response.send_message(mensagem, ephemeral=True)

    @tree.command(name="help", description="Mostra todos os comandos que eu sei fazer")
    async def help_cmd(interaction: discord.Interaction):
        log(f"Comando /help solicitado por {interaction.user}")

        comandos_gerais = []
        comandos_adm = []

        for cmd in sorted(tree.get_commands(), key=lambda c: c.name):
            eh_adm = getattr(cmd.callback, "_eh_adm", False) or (cmd.default_permissions is not None)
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
