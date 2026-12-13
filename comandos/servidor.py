import asyncio
import discord
from discord import app_commands
from config import CARGO_ADMIN_ID, SESSAO_TMUX, log, nick_valido
from servicos.sistema import (
    processo_java_ativo,
    servidor_pronto_para_entrar,
    playit_ativo,
    iniciar_playit,
    iniciar_sessao_minecraft,
    enviar_comando_console,
)


def registrar_comandos_servidor(tree: app_commands.CommandTree):
    @tree.command(name="iniciar", description="Inicia o servidor (ou religa o Playit) e avisa quando estiver pronto")
    async def iniciar(interaction: discord.Interaction):
        log(f"Comando /iniciar solicitado por {interaction.user}")

        # Caso o Minecraft já esteja aberto ou carregando
        if processo_java_ativo():
            if not playit_ativo():
                log("Minecraft ja esta rodando, mas Playit estava parado. Iniciando apenas o Playit...")
                await interaction.response.send_message(
                    "O servidor do Minecraft já tá rodando, mas vi que o **Playit tava parado**. "
                    "Vou ligar o túnel agora pra vocês conseguirem entrar!"
                )

                sucesso, _ = await iniciar_playit()
                if sucesso:
                    await interaction.followup.send("Prontinho! O **Playit tá ONLINE** agora, já podem entrar no servidor =D!")
                else:
                    await interaction.followup.send("Tentei ligar o Playit mas não deu certo =(. Pede pro Frank olhar os logs.")
                return

            log("Tentativa de inicio ignorada: Minecraft e Playit ja estao ativos.")
            await interaction.response.send_message("O servidor e o Playit já estão rodando! Pode entrar lá =D")
            return

        # Fluxo normal: ambos estão parados
        await interaction.response.send_message(
            "Iniciando o servidor do Minecraft... Espera um pouquim ai que eu te aviso quando der certo."
        )

        sucesso_playit, _ = await iniciar_playit()
        if not sucesso_playit:
            await interaction.followup.send(
                "Não consegui ligar o túnel do Playit pro pessoal de fora entrar =(. Pede pro Frank olhar os logs."
            )
            return

        sucesso_mc, _ = iniciar_sessao_minecraft()
        if not sucesso_mc:
            await interaction.followup.send("Não foi possível iniciar o servidor. Pede pro Frank olhar os logs.")
            return

        await asyncio.sleep(2)

        tempo_maximo = 120
        intervalo = 2

        for segundo in range(0, tempo_maximo, intervalo):
            if not processo_java_ativo():
                log("O processo Java encerrou inesperadamente durante a inicializacao.", "ERRO")
                await interaction.followup.send(
                    "O servidor fechou sozinho quando tava abrindo, não sei porque =(. Pede pro Frank olhar os logs."
                )
                return

            if servidor_pronto_para_entrar():
                log(f"Servidor pronto e aceitando conexoes (levou ~{segundo + 2}s).")
                await interaction.followup.send(
                    f"Servidor **ONLINE** e pronto para jogar, divirta-se =D! (Iniciado em ~{segundo + 2}s)"
                )
                return

            await asyncio.sleep(intervalo)

        log("Timeout: o servidor demorou mais de 120s para abrir a porta.", "ERRO")
        await interaction.followup.send(
            "O servidor iniciou, mas está demorando muito para abrir. Espera um pouquim e use `/status` pra ver se deu certo."
        )

    @tree.command(name="parar", description="Desliga o servidor do Minecraft")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_role(CARGO_ADMIN_ID)
    async def parar(interaction: discord.Interaction):
        log(f"Comando /parar solicitado por {interaction.user}")

        if not processo_java_ativo():
            log("Tentativa de parada ignorada: servidor ja esta offline.")
            await interaction.response.send_message("O servidor já tá desligado!")
            return

        await interaction.response.send_message(
            "Salvando o mundo e desligando o servidor... Espera um pouquim pra garantir que fechou direitinho."
        )
        log(f"Enviando comando 'stop' para a sessao tmux '{SESSAO_TMUX}'...")

        sucesso, erro_detalhe = enviar_comando_console("stop")
        if not sucesso:
            log(f"Falha ao enviar 'stop' no tmux: {erro_detalhe}", "ERRO")
            await interaction.followup.send("Não consegui mandar o comando de desligar pro console =(. Pede pro Frank olhar os logs.")
            return

        for segundo in range(0, 60, 2):
            await asyncio.sleep(2)
            if not processo_java_ativo():
                log(f"Servidor encerrado com seguranca (levou ~{segundo + 2}s).")
                await interaction.followup.send("Servidor **OFFLINE**! Mundo salvo e tudo desligado com segurança =D")
                return

        log("Timeout: o processo Java ainda nao encerrou apos 60s do comando 'stop'.", "ERRO")
        await interaction.followup.send(
            "Mandei o comando pra desligar, mas ele tá demorando mais que o normal pra fechar. Dá uma olhada com `/status` daqui a pouco."
        )

    @tree.command(name="status", description="Verifica se o servidor do Minecraft e o Playit estão online")
    async def status(interaction: discord.Interaction):
        log(f"Comando /status solicitado por {interaction.user}")

        mc_pronto = servidor_pronto_para_entrar()
        mc_processo = processo_java_ativo()
        tunnel_on = playit_ativo()

        if mc_pronto and tunnel_on:
            await interaction.response.send_message(
                "O servidor está **ONLINE** e o túnel do Playit também! Já dá pra entrar e jogar =D"
            )
        elif mc_pronto and not tunnel_on:
            await interaction.response.send_message(
                "O servidor do Minecraft está **ONLINE**, mas o **Playit está OFF**, então não dá pra acessar externamente =(. "
                "Usa `/iniciar` que eu ligo o Playit pra você!"
            )
        elif mc_processo:
            estado_playit = "online" if tunnel_on else "offline"
            await interaction.response.send_message(
                f"O servidor ainda está **CARREGANDO**... (O Playit tá {estado_playit} no momento). Espera só mais um pouquim!"
            )
        else:
            estado_playit = "online" if tunnel_on else "offline"
            await interaction.response.send_message(
                f"O servidor está **OFFLINE** (Playit {estado_playit}). Usa `/iniciar` quando quiser abrir!"
            )

    @tree.command(name="kick", description="Expulsa um jogador que está online no servidor")
    @app_commands.describe(
        nick="Nick exato do jogador no Minecraft",
        motivo="Motivo opcional que vai aparecer pro jogador na tela",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.checks.has_role(CARGO_ADMIN_ID)
    async def kick(interaction: discord.Interaction, nick: str, motivo: str = "Expulso pelo administrador via Discord"):
        nick = nick.strip()
        motivo = motivo.strip()
        log(f"Comando /kick '{nick}' (motivo: '{motivo}') solicitado por {interaction.user}")

        if not nick_valido(nick):
            await interaction.response.send_message(
                "Esse nick parece inválido! Usa só letras, números, `_` (ou `.` pro Bedrock) com até 16 caracteres.",
                ephemeral=True,
            )
            return

        motivo_limpo = motivo.replace("\n", " ").replace("\r", " ").replace('"', "").replace("'", "")

        if not processo_java_ativo():
            log("Tentativa de /kick ignorada: servidor esta offline.")
            await interaction.response.send_message("O servidor tá offline, não tem quem kickar não men")
            return

        comando_mc = f"kick {nick} {motivo_limpo}".strip()
        log(f"Enviando '{comando_mc}' para a sessao tmux '{SESSAO_TMUX}'...")

        sucesso, erro_detalhe = enviar_comando_console(comando_mc)
        if not sucesso:
            log(f"Falha ao enviar kick no tmux: {erro_detalhe}", "ERRO")
            await interaction.response.send_message("Não consegui mandar o comando pro console do servidor =(. Pede pro Frank olhar os logs.")
            return

        log(f"Comando '{comando_mc}' enviado com sucesso.")
        await interaction.response.send_message(f"Mandei kickar **{nick}** do servidor! (Motivo: *{motivo_limpo}*)")
