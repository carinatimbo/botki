import os
import discord
from discord import app_commands
from config import CARGO_ADMIN_ID, log, nick_valido
from servicos.sistema import processo_java_ativo, servidor_online_mode, enviar_comando_console
from servicos.whitelist_service import (
    caminho_whitelist,
    gerar_uuid_offline,
    buscar_uuid_mojang,
    ler_whitelist,
    salvar_whitelist,
)


def registrar_comandos_whitelist(tree: app_commands.CommandTree):
    @tree.command(name="whitelist", description="Lista todos os jogadores que estão na whitelist")
    async def listar_whitelist(interaction: discord.Interaction):
        log(f"Comando /whitelist solicitado por {interaction.user}")
        caminho = caminho_whitelist()

        try:
            if not os.path.exists(caminho):
                log("Arquivo whitelist.json nao encontrado ao listar.")
                await interaction.response.send_message("Ainda não tem ninguém na whitelist (nem criaram o arquivo =P)!")
                return

            whitelist = ler_whitelist()
            nicks = sorted(
                [item["name"] for item in whitelist if item.get("name")],
                key=str.lower,
            )

            if not nicks:
                await interaction.response.send_message("Num tem ninguem nessa lista naum =P")
                return

            lista_formatada = "\n".join(f"• `{nick}`" for nick in nicks)
            total = len(nicks)

            mensagem = f"**Galera que pode entrar ({total}):**\n{lista_formatada}"
            if len(mensagem) > 1950:
                mensagem = mensagem[:1950] + "\n... *(lista truncada)*"

            await interaction.response.send_message(mensagem)

        except Exception as e:
            log(f"Erro ao ler whitelist.json: {e}", "ERRO")
            await interaction.response.send_message("Deu ruim na hora de ler a whitelist =(. Pede pro Frank olhar os logs.")

    @tree.command(name="add", description="Adiciona um jogador na whitelist do servidor")
    @app_commands.describe(nick="Nick exato do jogador no Minecraft")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_role(CARGO_ADMIN_ID)
    async def add(interaction: discord.Interaction, nick: str):
        nick = nick.strip()
        log(f"Comando /add '{nick}' solicitado por {interaction.user}")

        if not nick_valido(nick):
            await interaction.response.send_message(
                "Esse nick parece inválido! Usa só letras, números, `_` (ou `.` pro Bedrock) com até 16 caracteres.",
                ephemeral=True,
            )
            return

        # 1. Se o servidor estiver ONLINE, manda direto pelo console do tmux
        if processo_java_ativo():
            log(f"Servidor ativo: enviando 'whitelist add {nick}' pelo tmux...")
            sucesso, erro_detalhe = enviar_comando_console(f"whitelist add {nick}")

            if not sucesso:
                log(f"Falha ao enviar whitelist add no tmux: {erro_detalhe}", "ERRO")
                await interaction.response.send_message("Não consegui mandar o comando pro console do servidor =(. Pede pro Frank olhar os logs.")
                return

            log(f"Comando whitelist add {nick} enviado com sucesso.")
            await interaction.response.send_message(
                f"Mandei adicionar **{nick}** na whitelist direto no console do servidor! Já pode tentar entrar =D"
            )
            return

        # 2. Se o servidor estiver OFFLINE, edita o whitelist.json direto na pasta
        await interaction.response.defer()

        try:
            whitelist = ler_whitelist()

            if any(item.get("name", "").lower() == nick.lower() for item in whitelist):
                log(f"Jogador '{nick}' ja estava no whitelist.json.")
                await interaction.followup.send(f"O jogador **{nick}** já tá na whitelist!")
                return

            if servidor_online_mode():
                player_uuid = buscar_uuid_mojang(nick)
                if not player_uuid:
                    log(f"Nick '{nick}' nao encontrado na API da Mojang (online-mode=true).", "ERRO")
                    await interaction.followup.send(
                        f"Não achei nenhuma conta original da Mojang com o nick **{nick}** =(. Confere se digitou certinho!"
                    )
                    return
            else:
                player_uuid = gerar_uuid_offline(nick)

            whitelist.append({
                "uuid": player_uuid,
                "name": nick,
            })
            salvar_whitelist(whitelist)

            log(f"Jogador '{nick}' ({player_uuid}) adicionado ao whitelist.json com sucesso.")
            await interaction.followup.send(
                f"Prontinho! Adicionei **{nick}** na whitelist. Assim que o servidor ligar, já pode entrar =D"
            )

        except Exception as e:
            log(f"Erro ao manipular whitelist.json: {e}", "ERRO")
            await interaction.followup.send("Deu ruim na hora de salvar o arquivo da whitelist =(. Pede pro Frank olhar os logs.")

    @tree.command(name="remover", description="Remove um jogador da whitelist do servidor")
    @app_commands.describe(nick="Nick exato do jogador no Minecraft")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_role(CARGO_ADMIN_ID)
    async def remover(interaction: discord.Interaction, nick: str):
        nick = nick.strip()
        log(f"Comando /remover '{nick}' solicitado por {interaction.user}")

        if not nick_valido(nick):
            await interaction.response.send_message(
                "Esse nick parece inválido! Usa só letras, números, `_` (ou `.` pro Bedrock) com até 16 caracteres.",
                ephemeral=True,
            )
            return

        # 1. Se o servidor estiver ONLINE, manda direto pelo console do tmux
        if processo_java_ativo():
            log(f"Servidor ativo: enviando 'whitelist remove {nick}' pelo tmux...")
            sucesso, erro_detalhe = enviar_comando_console(f"whitelist remove {nick}")

            if not sucesso:
                log(f"Falha ao enviar whitelist remove no tmux: {erro_detalhe}", "ERRO")
                await interaction.response.send_message("Não consegui mandar o comando pro console do servidor =(. Pede pro Frank olhar os logs.")
                return

            log(f"Comando whitelist remove {nick} enviado com sucesso.")
            await interaction.response.send_message(f"Mandei remover **{nick}** da whitelist direto no console do servidor!")
            return

        # 2. Se o servidor estiver OFFLINE, remove direto do whitelist.json
        await interaction.response.defer()
        caminho = caminho_whitelist()

        try:
            if not os.path.exists(caminho):
                log("Arquivo whitelist.json nao encontrado ao tentar remover jogador.")
                await interaction.followup.send("O arquivo da whitelist nem existe ainda, então não tem ninguém lá pra remover!")
                return

            whitelist = ler_whitelist()
            nova_whitelist = [
                item for item in whitelist
                if item.get("name", "").lower() != nick.lower()
            ]

            if len(nova_whitelist) == len(whitelist):
                log(f"Jogador '{nick}' nao encontrado no whitelist.json.")
                await interaction.followup.send(f"O jogador **{nick}** nem tava na whitelist!")
                return

            salvar_whitelist(nova_whitelist)

            log(f"Jogador '{nick}' removido do whitelist.json com sucesso.")
            await interaction.followup.send(f"Prontinho! Tirei **{nick}** da whitelist.")

        except Exception as e:
            log(f"Erro ao remover jogador do whitelist.json: {e}", "ERRO")
            await interaction.followup.send("Deu ruim na hora de salvar o arquivo da whitelist =(. Pede pro Frank olhar os logs.")
