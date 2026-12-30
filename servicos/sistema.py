import asyncio
import os
import re
import signal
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
    "claim your agent",
    "playit.gg/claim",
    "secret key invalid",
)

_SINAIS_CONFIG_ERRO_PLAYIT = (
    "command not found",
    "claim your agent",
    "playit.gg/claim",
    "secret key invalid",
)

_IGNORAR_COMM_PLAYIT = {
    "tmux", "bash", "sh", "dash", "zsh",
    "python", "python3", "grep", "pgrep",
    "nano", "cat", "sed", "awk", "tail", "head", "less", "more", "vi", "vim",
}

_NOMES_BINARIO_PLAYIT = ("playit", "playitd")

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


async def listar_pids_java() -> list[tuple[int, str]]:
    """Retorna lista de (pid, cmdline) de processos reais 'java' executando paper.jar."""
    rc, stdout, _ = await _executar_comando("pgrep", "-a", "-x", "java")
    if rc != 0:
        return []

    encontrados: list[tuple[int, str]] = []
    for linha in stdout.splitlines():
        partes = linha.strip().split(maxsplit=1)
        if len(partes) < 2:
            continue
        pid_str, cmdline = partes
        if "paper.jar" in cmdline.lower() and pid_str.isdigit():
            encontrados.append((int(pid_str), cmdline))
    return encontrados


async def processo_java_ativo() -> bool:
    return bool(await listar_pids_java())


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


async def _listar_panes_tmux(nome_sessao: str) -> list[dict]:
    """Consulta os panes de uma sessao tmux em uma unica chamada (retorna [] se a sessao nao existir)."""
    rc, stdout, _ = await _executar_comando(
        "tmux",
        "list-panes",
        "-t",
        nome_sessao,
        "-F",
        "#{window_index}.#{pane_index}|#{pane_current_command}|#{pane_dead}|#{pane_in_mode}",
    )
    if rc != 0 or not stdout.strip():
        return []

    panes: list[dict] = []
    for linha in stdout.splitlines():
        primeiro = linha.split("|", 1)
        if len(primeiro) != 2:
            continue
        pane_id, resto = primeiro
        ultimos = resto.rsplit("|", 2)
        if len(ultimos) != 3:
            continue
        cmd, dead, in_mode = ultimos
        panes.append({
            "id": pane_id,
            "cmd": cmd,
            "dead": dead == "1",
            "in_mode": in_mode == "1",
        })
    return panes


async def _sessao_tmux_viva(nome_sessao: str) -> bool:
    rc_has, _, _ = await _executar_comando("tmux", "has-session", "-t", nome_sessao)
    if rc_has != 0:
        return False

    panes = await _listar_panes_tmux(nome_sessao)
    if not panes:
        return True
    return any(not pane["dead"] for pane in panes)


async def sessao_minecraft_viva() -> bool:
    """Retorna True se a sessao tmux do Minecraft existir e tiver ao menos um pane vivo."""
    return await _sessao_tmux_viva(SESSAO_TMUX)


async def _estado_pane_tmux(nome_sessao: str) -> str:
    panes = await _listar_panes_tmux(nome_sessao)
    if not panes:
        return "(sessao ausente)"
    return " | ".join(
        f"{p['id']} cmd={p['cmd']} dead={int(p['dead'])} mode={int(p['in_mode'])}"
        for p in panes
    )


def _ler_proc(pid: int) -> tuple[str, list[str]]:
    try:
        with open(f"/proc/{pid}/comm", "r", encoding="utf-8", errors="replace") as f:
            comm = f.read().strip()
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            raw = f.read()
        args = [a.decode("utf-8", errors="replace") for a in raw.split(b"\x00") if a]
        return comm, args
    except OSError:
        return "", []


def _ler_stat_proc(pid: int) -> tuple[str, int]:
    """Retorna (estado, ppid) a partir de /proc/<pid>/stat."""
    try:
        with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="replace") as f:
            after = f.read().rsplit(")", 1)[1].split()
        return after[0], int(after[1])
    except (OSError, IndexError, ValueError):
        return "", 0


def _pid_vivo(pid: int) -> bool:
    estado, _ = _ler_stat_proc(pid)
    return bool(estado) and estado != "Z"


def _eh_proot_do_playit(pid: int) -> bool:
    if pid <= 1 or pid == os.getpid() or not _pid_vivo(pid):
        return False
    comm, args = _ler_proc(pid)
    return "proot" in comm.lower() and "playit" in " ".join(args).lower()


def _listar_pids_playit() -> list[int]:
    """Lista PIDs vivos (nao zumbis) dos binarios playit/playitd via /proc."""
    meu_pid = os.getpid()
    encontrados: list[int] = []
    try:
        nomes = os.listdir("/proc")
    except OSError:
        return encontrados

    for nome in nomes:
        if not nome.isdigit():
            continue
        pid = int(nome)
        if pid == meu_pid or not _pid_vivo(pid):
            continue

        comm, args = _ler_proc(pid)
        if (
            not comm
            or comm.startswith("tmux:")
            or comm.startswith("python3.")
            or comm in _IGNORAR_COMM_PLAYIT
        ):
            continue

        arg0 = args[0] if args else ""
        if (
            comm in _NOMES_BINARIO_PLAYIT
            or arg0 in _NOMES_BINARIO_PLAYIT
            or arg0.endswith(("/playit", "/playitd"))
        ):
            encontrados.append(pid)
    return encontrados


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
        if any(erro in linha for erro in _SINAIS_CONFIG_ERRO_PLAYIT):
            return True
    return False


async def playit_em_execucao() -> bool:
    """Retorna True se houver sessao tmux 'playit' aberta ou processo playit/playitd vivo."""
    rc_has, _, _ = await _executar_comando("tmux", "has-session", "-t", SESSAO_PLAYIT)
    return rc_has == 0 or bool(_listar_pids_playit())


async def playit_ativo() -> bool:
    if not await _sessao_tmux_viva(SESSAO_PLAYIT):
        return False

    tela = await ler_tela_playit(80)
    return _tela_playit_conectada(tela)


async def parar_playit(timeout: float = 8.0) -> bool:
    """Encerra o Playit de forma limpa (C-c -> SIGTERM -> SIGKILL -> kill-session) sem deixar proot orfao."""
    if await _sessao_tmux_viva(SESSAO_PLAYIT):
        await _executar_comando("tmux", "send-keys", "-t", SESSAO_PLAYIT, "C-c")
        passos = max(1, int(timeout / 0.5))
        for _ in range(passos):
            await asyncio.sleep(0.5)
            if not await _sessao_tmux_viva(SESSAO_PLAYIT) and not _listar_pids_playit():
                break

    restantes = _listar_pids_playit()
    if restantes:
        alvos: set[int] = set(restantes)
        for pid in restantes:
            _, ppid = _ler_stat_proc(pid)
            if _eh_proot_do_playit(ppid):
                alvos.add(ppid)

        log(f"Encerrando processo(s) Playit/proot restante(s): {sorted(alvos)}", "AVISO")
        for pid in alvos:
            try:
                os.kill(pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass

        for _ in range(6):
            await asyncio.sleep(0.5)
            if not any(_pid_vivo(pid) for pid in alvos):
                break

        sobreviventes = [pid for pid in alvos if _pid_vivo(pid)]
        if sobreviventes:
            log(f"Forcando SIGKILL em processo(s) Playit/proot: {sorted(sobreviventes)}", "AVISO")
            for pid in sobreviventes:
                try:
                    os.kill(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
            await asyncio.sleep(0.2)

    rc_has, _, _ = await _executar_comando("tmux", "has-session", "-t", SESSAO_PLAYIT)
    if rc_has == 0:
        await _executar_comando("tmux", "kill-session", "-t", SESSAO_PLAYIT)

    return not await playit_em_execucao()


async def iniciar_playit() -> tuple[bool, str]:
    if await playit_ativo():
        return True, ""

    # Limpa eventual sessao antiga travada ou processos proot/playit orfaos antes de subir uma nova
    await parar_playit()

    log(f"Playit nao detectado. Abrindo sessao tmux '{SESSAO_PLAYIT}'...")
    # Usa remain-on-exit temporariamente para capturar a tela real se o Playit sair nos primeiros segundos
    rc, _, stderr = await _executar_comando(
        "tmux",
        "new-session",
        "-d",
        "-s",
        SESSAO_PLAYIT,
        "sleep 30",
    )
    if rc != 0:
        erro_playit = stderr.strip() or "Erro ao criar sessao tmux do Playit."
        log(f"Falha ao iniciar o Playit: {erro_playit}", "ERRO")
        return False, erro_playit

    await _executar_comando(
        "tmux",
        "set-window-option",
        "-t",
        SESSAO_PLAYIT,
        "remain-on-exit",
        "on",
    )
    # Executa sem redirecionar stdout (> arquivo) para preservar o TTY interativo exigido pelo Playit
    rc, _, stderr = await _executar_comando(
        "tmux",
        "respawn-pane",
        "-k",
        "-t",
        SESSAO_PLAYIT,
        COMANDO_PLAYIT,
    )
    if rc != 0:
        erro_playit = stderr.strip() or "Erro ao executar comando do Playit."
        log(f"Falha ao iniciar o Playit: {erro_playit}", "ERRO")
        await parar_playit()
        return False, erro_playit

    # Aguarda ate TIMEOUT_PLAYIT para o proot-distro/playit conectar o tunel (com saida antecipada)
    intervalo = 1.5
    tentativas = max(1, int(TIMEOUT_PLAYIT / intervalo))
    ultima_tela = ""

    for _ in range(tentativas):
        await asyncio.sleep(intervalo)

        panes = await _listar_panes_tmux(SESSAO_PLAYIT)
        if not panes or all(p["dead"] for p in panes):
            ultima_tela = await ler_tela_playit(80)
            log(f"A sessao tmux do Playit encerrou logo apos iniciar. Tela:\n{ultima_tela}", "ERRO")
            await parar_playit()
            return False, "A sessao do Playit fechou sozinha."

        ultima_tela = await ler_tela_playit(80)

        if _tem_erro_config_playit(ultima_tela):
            log(f"Playit reportou erro de configuracao. Encerrando sessao. Tela:\n{ultima_tela}", "ERRO")
            await parar_playit()
            return False, "Playit encontrou erro de autenticacao ou comando."

        if _tela_playit_conectada(ultima_tela):
            await _executar_comando(
                "tmux",
                "set-window-option",
                "-t",
                SESSAO_PLAYIT,
                "remain-on-exit",
                "off",
            )
            log("Playit iniciado e tunel conectado com sucesso.")
            return True, ""

    log(f"Playit nao confirmou conexao do tunel em {TIMEOUT_PLAYIT}s. Encerrando sessao presa. Tela:\n{ultima_tela}", "ERRO")
    await parar_playit()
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
    pids = await listar_pids_java()
    if not pids:
        return "parado", "", 0

    if not await sessao_minecraft_viva():
        pids_txt = ", ".join(str(pid) for pid, _ in pids)
        erro = f"Processo Java detectado fora da sessao tmux '{SESSAO_TMUX}' (PIDs: {pids_txt})."
        log(erro, "ERRO")
        return "falha_envio", erro, 0

    log(f"Enviando comando 'stop' para a sessao tmux '{SESSAO_TMUX}'...")
    sucesso, erro = await enviar_comando_console("stop", limpar_linha=True)
    if not sucesso:
        log(f"Falha ao enviar 'stop' no tmux: {erro}", "ERRO")
        return "falha_envio", erro, 0

    for segundo in range(0, timeout, 2):
        await asyncio.sleep(2)
        if not await processo_java_ativo():
            log(f"Servidor encerrado com seguranca (levou ~{segundo + 2}s).")
            return "parado", "", segundo + 2

    pids_restantes = await listar_pids_java()
    pids_txt = ", ".join(str(pid) for pid, _ in pids_restantes) or "nenhum"
    estado_pane = await _estado_pane_tmux(SESSAO_TMUX)
    ultimas_console = await ler_tela_minecraft(15)

    log(
        f"Timeout: o processo Java ainda nao encerrou apos {timeout}s do comando 'stop' "
        f"(PIDs: {pids_txt}; pane: {estado_pane}).",
        "ERRO",
    )
    if ultimas_console:
        log(f"Ultimas linhas do console do Minecraft:\n{ultimas_console}", "ERRO")

    return "timeout", f"O processo Java nao encerrou em {timeout}s (PIDs: {pids_txt}; pane: {estado_pane}).", timeout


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


async def enviar_comando_console(comando: str, limpar_linha: bool = False) -> tuple[bool, str]:
    panes = await _listar_panes_tmux(SESSAO_TMUX)
    if not any(not p["dead"] for p in panes):
        return False, f"Sessao tmux '{SESSAO_TMUX}' nao existe ou esta com o pane encerrado."

    if any(p["in_mode"] for p in panes):
        log(f"Pane da sessao tmux '{SESSAO_TMUX}' estava em copy-mode; saindo antes de enviar comando.", "AVISO")
        await _executar_comando("tmux", "send-keys", "-t", SESSAO_TMUX, "-X", "cancel")

    if limpar_linha:
        await _executar_comando("tmux", "send-keys", "-t", SESSAO_TMUX, "C-u")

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
