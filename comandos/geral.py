import discord
from discord import app_commands
from config import log


def registrar_comandos_gerais(tree: app_commands.CommandTree):
    @tree.command(name="saudacao", description="O bot vai te dar OI")
    async def saudacao(interaction: discord.Interaction):
        log(f"Comando /saudacao executado por {interaction.user}")
        await interaction.response.send_message("Oi! Eu sou o filho da iBuul =D")

    @tree.command(name="bombot", description="Agradeça o bot pelos serviços dele!")
    async def bombot(interaction: discord.Interaction):
        log(f"Comando /bombot executado por {interaction.user}")
        await interaction.response.send_message("OOwnti, obrigada! Eu sempre faço meu melhor =D")

    @tree.command(name="help", description="Mostra todos os comandos que eu sei fazer")
    async def help_cmd(interaction: discord.Interaction):
        log(f"Comando /help solicitado por {interaction.user}")

        comandos_gerais = []
        comandos_adm = []

        for cmd in sorted(tree.get_commands(), key=lambda c: c.name):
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
