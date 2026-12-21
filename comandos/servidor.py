import asyncio
import discord
from discord import app_commands
from config import SESSAO_TMUX, TIMEOUT_INICIAR_MC, TIMEOUT_PARAR_MC, log
from comandos.comum import comando_adm, responder_erro_admin, validar_nick_ou_responder
from servicos.sistema import (
    enviar_comando_console,
    iniciar_playit,
    iniciar_sessao_minecraft,
    listar_jogadores_online,
    playit_ativo,
    processo_java_ativo,
    servidor_pronto_para_entrar,
)

_lock_ciclo_vida = asyncio.Lock()


def _sanitizar_texto_console(texto: str, limite: int = 150, padrao: str = "") -> str:
    sem_controle = "".join(ch if ord(ch) >= 32 else " " for ch in texto)
    limpo = sem_controle.replace('"', "").replace("'", "")
    limpo = " ".join(limpo.split())[:limite]
    return limpo or padrao


def _sanitizar_motivo(motivo: str) -> str:
    return _sanitizar_texto_console(
        motivo,
        limite=150,
        padrao="Expulso pelo administrador via Discord",
    )


def registrar_comandos_servidor(tree: app_commands.CommandTree):
    @tree.command(name="iniciar", description="Inicia o servidor (ou religa o Playit) e avisa quando estiver pronto")
    async def iniciar(interaction: discord.Interaction):
        log(f"Comando /iniciar solicitado por {interaction.user}")

        if _lock_ciclo_vida.locked():
            await interaction.response.send_message(
                "Já tem uma operação de ligar ou desligar o servidor acontecendo agora, espera só um pouquim!",
                ephemeral=True,
            )
            return

        async with _lock_ciclo_vida:
            java_ativo, mc_pronto, tunnel_on = await asyncio.gather(
                processo_java_ativo(),
                servidor_pronto_para_entrar(),
                playit_ativo(),
            )

            # Caso o Minecraft já esteja aberto ou carregando
            if java_ativo:
                if not tunnel_on:
                    log("Minecraft ja esta rodando, mas Playit estava parado. Iniciando apenas o Playit...")
                    await interaction.response.send_message(
                        "O servidor do Minecraft já tá rodando, mas vi que o **Playit tava parado**. "
                        "Vou ligar o túnel agora pra vocês conseguirem entrar!"
                    )

                    sucesso, _ = await iniciar_playit()
                    if sucesso:
                        await interaction.followup.send("Prontinho! O **Playit tá ONLINE** agora, já podem entrar no servidor =D!")
                    else:
                        await responder_erro_admin(interaction, "Tentei ligar o Playit mas não deu certo =(.")
                    return

                if not mc_pronto:
                    log("Tentativa de inicio ignorada: servidor ainda carregando e Playit ativo.")
                    await interaction.response.send_message(
                        "O servidor ainda tá **CARREGANDO** e o Playit já tá ligado! Espera só mais um pouquim e confere com `/status`."
                    )
                    return

                log("Tentativa de inicio ignorada: Minecraft e Playit ja estao ativos.")
                await interaction.response.send_message("O servidor e o Playit já estão rodando! Pode entrar lá =D")
                return

            # Fluxo normal: Minecraft está parado
            await interaction.response.send_message(
                "Iniciando o servidor do Minecraft... Espera um pouquim ai que eu te aviso quando der certo."
            )

            sucesso_playit, _ = await iniciar_playit()
            if not sucesso_playit:
                await responder_erro_admin(
                    interaction,
                    "Não consegui ligar o túnel do Playit pro pessoal de fora entrar =(.",
                )
                return

            sucesso_mc, _ = await iniciar_sessao_minecraft()
            if not sucesso_mc:
                await responder_erro_admin(interaction, "Não foi possível iniciar o servidor.")
                return

            await asyncio.sleep(2)

            intervalo = 2
            for segundo in range(0, TIMEOUT_INICIAR_MC, intervalo):
                if not await processo_java_ativo():
                    log("O processo Java encerrou inesperadamente durante a inicializacao.", "ERRO")
                    await responder_erro_admin(
                        interaction,
                        "O servidor fechou sozinho quando tava abrindo, não sei porque =(.",
                    )
                    return

                if await servidor_pronto_para_entrar():
                    tempo_total = segundo + 2
                    log(f"Servidor pronto e aceitando conexoes (levou ~{tempo_total}s).")
                    await interaction.followup.send(
                        f"Servidor **ONLINE** e pronto para jogar, divirta-se =D! (Iniciado em ~{tempo_total}s)"
                    )
                    return

                await asyncio.sleep(intervalo)

            log(f"Timeout: o servidor demorou mais de {TIMEOUT_INICIAR_MC}s para abrir a porta.", "ERRO")
            await interaction.followup.send(
                "O servidor iniciou, mas está demorando muito para abrir. Espera um pouquim e use `/status` pra ver se deu certo."
            )

    @tree.command(name="parar", description="Desliga o servidor do Minecraft")
    @comando_adm
    async def parar(interaction: discord.Interaction):
        log(f"Comando /parar solicitado por {interaction.user}")

        if _lock_ciclo_vida.locked():
            await interaction.response.send_message(
                "Já tem uma operação de ligar ou desligar o servidor acontecendo agora, espera terminar e tenta de novo!",
                ephemeral=True,
            )
            return

        async with _lock_ciclo_vida:
            if not await processo_java_ativo():
                log("Tentativa de parada ignorada: servidor ja esta offline.")
                await interaction.response.send_message("O servidor já tá desligado!")
                return

            await interaction.response.send_message(
                "Salvando o mundo e desligando o servidor... Espera um pouquim pra garantir que fechou direitinho."
            )
            log(f"Enviando comando 'stop' para a sessao tmux '{SESSAO_TMUX}'...")

            sucesso, erro_detalhe = await enviar_comando_console("stop")
            if not sucesso:
                log(f"Falha ao enviar 'stop' no tmux: {erro_detalhe}", "ERRO")
                await responder_erro_admin(
                    interaction,
                    "Não consegui mandar o comando de desligar pro console =(.",
                )
                return

            for segundo in range(0, TIMEOUT_PARAR_MC, 2):
                await asyncio.sleep(2)
                if not await processo_java_ativo():
                    log(f"Servidor encerrado com seguranca (levou ~{segundo + 2}s).")
                    await interaction.followup.send("Servidor **OFFLINE**! Mundo salvo e tudo desligado com segurança =D")
                    return

            log(f"Timeout: o processo Java ainda nao encerrou apos {TIMEOUT_PARAR_MC}s do comando 'stop'.", "ERRO")
            await interaction.followup.send(
                "Mandei o comando pra desligar, mas ele tá demorando mais que o normal pra fechar. Dá uma olhada com `/status` daqui a pouco."
            )

    @tree.command(name="status", description="Verifica se o servidor do Minecraft e o Playit estão online")
    async def status(interaction: discord.Interaction):
        log(f"Comando /status solicitado por {interaction.user}")

        mc_pronto, mc_processo, tunnel_on = await asyncio.gather(
            servidor_pronto_para_entrar(),
            processo_java_ativo(),
            playit_ativo(),
        )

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
    @comando_adm
    async def kick(interaction: discord.Interaction, nick: str, motivo: str = "Expulso pelo administrador via Discord"):
        nick = nick.strip()
        motivo_limpo = _sanitizar_motivo(motivo)
        log(f"Comando /kick '{nick}' (motivo: '{motivo_limpo}') solicitado por {interaction.user}")

        if not await validar_nick_ou_responder(interaction, nick):
            return

        if not await processo_java_ativo():
            log("Tentativa de /kick ignorada: servidor esta offline.")
            await interaction.response.send_message("O servidor tá offline, não tem quem kickar não men")
            return

        comando_mc = f"kick {nick} {motivo_limpo}"
        log(f"Enviando '{comando_mc}' para a sessao tmux '{SESSAO_TMUX}'...")

        sucesso, erro_detalhe = await enviar_comando_console(comando_mc)
        if not sucesso:
            log(f"Falha ao enviar kick no tmux: {erro_detalhe}", "ERRO")
            await responder_erro_admin(interaction, "Não consegui mandar o comando pro console do servidor =(.")
            return

        log(f"Comando '{comando_mc}' enviado com sucesso.")
        await interaction.response.send_message(f"Mandei kickar **{nick}** do servidor! (Motivo: *{motivo_limpo}*)")

    @tree.command(name="jogadores", description="Lista quem tá online agora no servidor")
    async def jogadores(interaction: discord.Interaction):
        log(f"Comando /jogadores solicitado por {interaction.user}")

        if not await processo_java_ativo():
            log("Tentativa de /jogadores ignorada: servidor esta offline.")
            await interaction.response.send_message("O servidor tá offline, não tem ninguém jogando agora =(")
            return

        if not await servidor_pronto_para_entrar():
            log("Tentativa de /jogadores ignorada: servidor ainda esta carregando.")
            await interaction.response.send_message(
                "O servidor ainda tá **CARREGANDO**! Espera só um pouquim pra eu ver quem tá online."
            )
            return

        await interaction.response.defer()
        sucesso, online, maximo, lista_jogadores, erro = await listar_jogadores_online()

        if not sucesso:
            log(f"Falha ao listar jogadores: {erro}", "ERRO")
            await responder_erro_admin(interaction, "Não consegui ver quem tá jogando agora =(.")
            return

        if online == 0 or not lista_jogadores:
            await interaction.followup.send(f"Não tem ninguém jogando agora (`0/{maximo}` online). Bora entrar lá!")
            return

        nicks_formatados = "\n".join(f"• `{nick}`" for nick in sorted(lista_jogadores, key=str.lower))
        mensagem = f"**Galera jogando agora ({online}/{maximo}):**\n{nicks_formatados}"
        if len(mensagem) > 1950:
            mensagem = mensagem[:1950] + "\n... *(lista truncada)*"

        await interaction.followup.send(mensagem)

    @tree.command(name="aviso", description="Envia uma mensagem de aviso no chat para todos os jogadores online")
    @app_commands.describe(mensagem="Mensagem que vai aparecer no chat do servidor")
    @comando_adm
    async def aviso(interaction: discord.Interaction, mensagem: str):
        mensagem_limpa = _sanitizar_texto_console(mensagem, limite=200)
        log(f"Comando /aviso '{mensagem_limpa}' solicitado por {interaction.user}")

        if not mensagem_limpa:
            await interaction.response.send_message(
                "Escreve alguma mensagem válida pro pessoal ver no jogo né =P",
                ephemeral=True,
            )
            return

        if not await processo_java_ativo():
            log("Tentativa de /aviso ignorada: servidor esta offline.")
            await interaction.response.send_message("O servidor tá offline, não tem ninguém online pra ver o aviso!")
            return

        if not await servidor_pronto_para_entrar():
            log("Tentativa de /aviso ignorada: servidor ainda esta carregando.")
            await interaction.response.send_message(
                "O servidor ainda tá **CARREGANDO**, espera ele abrir antes de mandar aviso!"
            )
            return

        comando_mc = f"say [AVISO] {mensagem_limpa}"
        sucesso, erro_detalhe = await enviar_comando_console(comando_mc)
        if not sucesso:
            log(f"Falha ao enviar aviso no tmux: {erro_detalhe}", "ERRO")
            await responder_erro_admin(interaction, "Não consegui mandar o aviso pro console do servidor =(.")
            return

        log(f"Aviso enviado com sucesso para o servidor: '{mensagem_limpa}'.")
        await interaction.response.send_message(f"Aviso enviado pra galera no servidor: *{mensagem_limpa}*")
