import asyncio
import os
import re
from config import (
    COMANDO_PLAYIT,
    PASTA_SERVIDOR,
    PORTA_MINECRAFT,
    SESSAO_PLAYIT,
    SESSAO_TMUX,
    TIMEOUT_INICIAR_MC,
    TIMEOUT_PARAR_MC,
    TIMEOUT_PLAYIT,
    log,
)

# Lock compartilhado que impede /iniciar, /parar e backup de rodarem ao mesmo tempo
LOCK_CICLO_VIDA = asyncio.Lock()

_SINAIS_ERRO_PLAYIT = (
    "playitd error:",
    "command not found",
    "shutdown complete",
    "claim",
    "failed to",
    "secret key invalid",
)

_SINAIS_ONLINE_PLAYIT = (
    "tunnels loaded",
    'account_status="verified"',
    "playit connected",
    "new tcp client",
    "tcp_clients",
    "tunnel_id:",
    "tunnel running",
    ".ply.gg",
    "control channel connected",
    "registered",
)


async def _executar_comando(*args: str, timeout: float | None = 10.0) -> tuple[int, str, str]:
    """Executa um comando externo sem bloquear o event loop.

    Use timeout=None para processos longos (ex.: tar/rclone) controlados por um timeout externo.
    Se a corrotina for cancelada (ex.: asyncio.wait_for externo estourou), o subprocesso e encerrado.
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError:
        binario = args[0] if args else "comando"
        return 127, "", f"Comando '{binario}' nao encontrado no sistema."

    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return 124, "", f"Tempo esgotado ao executar '{args[0]}'."
    except asyncio.CancelledError:
        if proc.returncode is None:
            log(f"Encerrando subprocesso '{args[0]}' (PID {proc.pid}) apos cancelamento.", "AVISO")
            proc.kill()
            await proc.wait()
        raise

    return (
        proc.returncode if proc.returncode is not None else 1,
        stdout.decode("utf-8", errors="replace"),
        stderr.decode("utf-8", errors="replace"),
    )


def servidor_online_mode() -> bool:
    props_path = os.path.join(PASTA_SERVIDOR, "server.properties")
    if not os.path.exists(props_path):
        return True
    try:
        with open(props_path, "r", encoding="utf-8") as f:
            for linha in f:
                if linha.strip().startswith("online-mode="):
                    return linha.strip().split("=", 1)[1].lower() == "true"
    except OSError as e:
        log(f"Nao foi possivel ler server.properties: {e}", "AVISO")
    return True


async def processo_java_ativo() -> bool:
    rc, _, _ = await _executar_comando("pgrep", "-f", r"java.*paper\.jar")
    return rc == 0


async def servidor_pronto_para_entrar(porta: int = PORTA_MINECRAFT) -> bool:
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", porta),
            timeout=1.0,
        )
        writer.close()
        await writer.wait_closed()
        return True
    except (OSError, asyncio.TimeoutError):
        return False


async def _ler_tela_tmux(nome_sessao: str, ultimas_linhas: int = 10) -> str:
    """Captura o texto atual visivel no terminal de uma sessao tmux."""
    rc, stdout, _ = await _executar_comando(
        "tmux",
        "capture-pane",
        "-J",
        "-pt",
        nome_sessao,
        "-S",
        f"-{ultimas_linhas}",
    )
    if rc != 0:
        return ""
    linhas = [linha.rstrip() for linha in stdout.splitlines() if linha.strip()]
    return "\n".join(linhas[-ultimas_linhas:])


async def ler_tela_playit(ultimas_linhas: int = 10) -> str:
    """Captura o texto atual visível no terminal da sessão tmux do Playit."""
    return await _ler_tela_tmux(SESSAO_PLAYIT, ultimas_linhas)


async def ler_tela_minecraft(ultimas_linhas: int = 20) -> str:
    """Captura o texto atual visivel no console tmux do Minecraft."""
    return await _ler_tela_tmux(SESSAO_TMUX, ultimas_linhas)


async def _sessao_tmux_viva(nome_sessao: str) -> bool:
    rc_has, _, _ = await _executar_comando("tmux", "has-session", "-t", nome_sessao)
    if rc_has != 0:
        return False

    rc_panes, stdout, _ = await _executar_comando(
        "tmux",
        "list-panes",
        "-t",
        nome_sessao,
        "-F",
        "#{pane_dead}",
    )
    if rc_panes == 0 and stdout.strip():
        estados = [linha.strip() for linha in stdout.splitlines() if linha.strip()]
        if estados and all(estado == "1" for estado in estados):
            return False
    return True


def _tela_playit_conectada(tela: str) -> bool:
    """Avalia a tela do tmux de baixo para cima para priorizar o estado mais recente."""
    for linha in reversed(tela.lower().splitlines()):
        if "claim_instructions" in linha:
            continue
        if any(erro in linha for erro in _SINAIS_ERRO_PLAYIT):
            return False
        if any(ok in linha for ok in _SINAIS_ONLINE_PLAYIT):
            return True
    return False


def _tem_erro_config_playit(tela: str) -> bool:
    """Detecta erros de configuracao/autenticacao ignorando linhas de claim_instructions."""
    for linha in tela.lower().splitlines():
        if "claim_instructions" in linha:
            continue
        if any(erro in linha for erro in ("command not found", "claim", "secret key invalid")):
            return True
    return False


async def playit_ativo() -> bool:
    if not await _sessao_tmux_viva(SESSAO_PLAYIT):
        return False

    tela = await ler_tela_playit(80)
    return _tela_playit_conectada(tela)


async def iniciar_playit() -> tuple[bool, str]:
    if await playit_ativo():
        return True, ""

    # Limpa eventual sessao antiga travada ou morta antes de subir uma nova
    await _executar_comando("tmux", "kill-session", "-t", SESSAO_PLAYIT)

    log(f"Playit nao detectado. Abrindo sessao tmux '{SESSAO_PLAYIT}'...")
    # Executa sem redirecionar stdout (> arquivo) para preservar o TTY interativo exigido pelo Playit
    rc, _, stderr = await _executar_comando(
        "tmux",
        "new-session",
        "-d",
        "-s",
        SESSAO_PLAYIT,
        COMANDO_PLAYIT,
    )

    if rc != 0:
        erro_playit = stderr.strip() or "Erro ao criar sessao tmux do Playit."
        log(f"Falha ao iniciar o Playit: {erro_playit}", "ERRO")
        return False, erro_playit

    # Aguarda ate TIMEOUT_PLAYIT para o proot-distro/playit conectar o tunel (com saida antecipada)
    intervalo = 1.5
    tentativas = max(1, int(TIMEOUT_PLAYIT / intervalo))
    ultima_tela = ""

    for _ in range(tentativas):
        await asyncio.sleep(intervalo)

        if not await _sessao_tmux_viva(SESSAO_PLAYIT):
            log("A sessao tmux do Playit encerrou logo apos iniciar.", "ERRO")
            return False, "A sessao do Playit fechou sozinha."

        ultima_tela = await ler_tela_playit(80)

        if _tem_erro_config_playit(ultima_tela):
            log(f"Playit reportou erro de configuracao. Encerrando sessao. Tela:\n{ultima_tela}", "ERRO")
            await _executar_comando("tmux", "kill-session", "-t", SESSAO_PLAYIT)
            return False, "Playit encontrou erro de autenticacao ou comando."

        if await playit_ativo():
            log("Playit iniciado e tunel conectado com sucesso.")
            return True, ""

    log(f"Playit nao confirmou conexao do tunel em {TIMEOUT_PLAYIT}s. Encerrando sessao presa. Tela:\n{ultima_tela}", "ERRO")
    await _executar_comando("tmux", "kill-session", "-t", SESSAO_PLAYIT)
    return False, "O Playit iniciou, mas nao confirmou a conexao do tunel a tempo."


async def iniciar_sessao_minecraft() -> tuple[bool, str]:
    log(f"Abrindo sessao tmux '{SESSAO_TMUX}' na pasta '{PASTA_SERVIDOR}'...")
    rc, _, stderr = await _executar_comando(
        "tmux",
        "new-session",
        "-d",
        "-s",
        SESSAO_TMUX,
        "-c",
        PASTA_SERVIDOR,
        "./start.sh",
    )
    if rc != 0:
        erro_detalhe = stderr.strip() or "Erro desconhecido ao executar o tmux."
        log(f"Falha ao executar tmux: {erro_detalhe}", "ERRO")
        return False, erro_detalhe
    return True, ""


async def parar_minecraft(timeout: int = TIMEOUT_PARAR_MC) -> tuple[str, str, int]:
    """Envia 'stop' ao console e aguarda o processo Java encerrar.

    Retorna (resultado, erro, segundos), onde resultado e 'parado', 'falha_envio' ou 'timeout'.
    """
    if not await processo_java_ativo():
        return "parado", "", 0

    log(f"Enviando comando 'stop' para a sessao tmux '{SESSAO_TMUX}'...")
    sucesso, erro = await enviar_comando_console("stop")
    if not sucesso:
        log(f"Falha ao enviar 'stop' no tmux: {erro}", "ERRO")
        return "falha_envio", erro, 0

    for segundo in range(0, timeout, 2):
        await asyncio.sleep(2)
        if not await processo_java_ativo():
            log(f"Servidor encerrado com seguranca (levou ~{segundo + 2}s).")
            return "parado", "", segundo + 2

    log(f"Timeout: o processo Java ainda nao encerrou apos {timeout}s do comando 'stop'.", "ERRO")
    return "timeout", f"O processo Java nao encerrou em {timeout}s.", timeout


async def aguardar_minecraft_pronto(timeout: int = TIMEOUT_INICIAR_MC) -> tuple[str, int]:
    """Aguarda o servidor abrir a porta apos iniciar a sessao tmux.

    Retorna (resultado, segundos), onde resultado e 'pronto', 'caiu' ou 'timeout'.
    """
    await asyncio.sleep(2)

    intervalo = 2
    for segundo in range(0, timeout, intervalo):
        if not await processo_java_ativo():
            log("O processo Java encerrou inesperadamente durante a inicializacao.", "ERRO")
            return "caiu", segundo + 2

        if await servidor_pronto_para_entrar():
            log(f"Servidor pronto e aceitando conexoes (levou ~{segundo + 2}s).")
            return "pronto", segundo + 2

        await asyncio.sleep(intervalo)

    log(f"Timeout: o servidor demorou mais de {timeout}s para abrir a porta.", "ERRO")
    return "timeout", timeout


async def enviar_comando_console(comando: str) -> tuple[bool, str]:
    rc, _, stderr = await _executar_comando(
        "tmux",
        "send-keys",
        "-t",
        SESSAO_TMUX,
        comando,
        "Enter",
    )
    if rc != 0:
        erro = stderr.strip() or f"Nao foi possivel enviar '{comando}' para a sessao tmux."
        return False, erro
    return True, ""


_REGEX_LISTA_JOGADORES = re.compile(
    r"There are (\d+) of a max of (\d+) players online:(.*)",
    re.IGNORECASE,
)


async def listar_jogadores_online() -> tuple[bool, int, int, list[str], str]:
    """Envia 'list' ao console do PaperMC e extrai a contagem e os nicks online."""
    tela_antes = await ler_tela_minecraft(20)
    sucesso, erro = await enviar_comando_console("list")
    if not sucesso:
        return False, 0, 0, [], erro

    # Aguarda o console processar o comando 'list' e imprimir a resposta
    ultima_correspondencia = None
    for tentativa in range(6):
        await asyncio.sleep(0.25)
        tela_depois = await ler_tela_minecraft(20)
        linhas = tela_depois.splitlines()

        for linha in reversed(linhas):
            match = _REGEX_LISTA_JOGADORES.search(linha)
            if match:
                ultima_correspondencia = match
                break

        # Confirma que a tela mudou apos enviar 'list' (evita ler resposta antiga)
        if ultima_correspondencia and (tela_depois != tela_antes or tentativa >= 2):
            break

    if not ultima_correspondencia:
        return False, 0, 0, [], "O console nao retornou a lista de jogadores a tempo."

    online = int(ultima_correspondencia.group(1))
    maximo = int(ultima_correspondencia.group(2))
    bruto = ultima_correspondencia.group(3).strip()
    jogadores = [nick.strip() for nick in bruto.split(",") if nick.strip()] if bruto else []
    return True, online, maximo, jogadores, ""
