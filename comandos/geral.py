import discord
from discord import app_commands
from config import CARGO_ADMIN_ID, ARQUIVO_LOG, ARQUIVO_LOG_PLAYIT, log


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
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_role(CARGO_ADMIN_ID)
    async def ver_log(interaction: discord.Interaction, linhas: app_commands.Range[int, 1, 100] = 20):
        log(f"Comando /log (linhas={linhas}) solicitado por {interaction.user}")

        if not ARQUIVO_LOG.exists():
            await interaction.response.send_message("Ainda não tem nenhum arquivo de log gerado!", ephemeral=True)
            return

        todas_linhas = ARQUIVO_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        selecionadas = todas_linhas[-linhas:]
        texto_log = "\n".join(selecionadas) or "(log vazio)"

        bloco_playit = ""
        if ARQUIVO_LOG_PLAYIT.exists():
            linhas_playit = ARQUIVO_LOG_PLAYIT.read_text(encoding="utf-8", errors="replace").splitlines()
            if linhas_playit:
                ultimas_playit = "\n".join(linhas_playit[-5:])
                if len(ultimas_playit) > 400:
                    ultimas_playit = "...\n" + ultimas_playit[-400:]
                bloco_playit = f"\n\n**Últimas linhas do Playit:**\n```text\n{ultimas_playit}\n```"

        # Garante que a mensagem inteira nunca passe dos 2000 caracteres do Discord
        limite_bot = 1900 - len(bloco_playit)
        if len(texto_log) > limite_bot:
            texto_log = "... (cortado pelo limite do Discord)\n" + texto_log[-limite_bot:]

        mensagem = f"**Últimas {len(selecionadas)} linhas do BotKi:**\n```text\n{texto_log}\n```{bloco_playit}"
        await interaction.response.send_message(mensagem, ephemeral=True)

    @tree.command(name="help", description="Mostra todos os comandos que eu sei fazer")
    async def help_cmd(interaction: discord.Interaction):
        log(f"Comando /help solicitado por {interaction.user}")

        comandos_gerais = []
        comandos_adm = []

        for cmd in sorted(tree.get_commands(), key=lambda c: c.name):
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