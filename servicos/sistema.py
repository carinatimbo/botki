import os
import asyncio
import socket
import subprocess
from config import (
    PASTA_SERVIDOR,
    COMANDO_PLAYIT,
    SESSAO_TMUX,
    SESSAO_PLAYIT,
    log,
)


def servidor_online_mode() -> bool:
    props_path = os.path.join(PASTA_SERVIDOR, "server.properties")
    if not os.path.exists(props_path):
        return True
    with open(props_path, "r", encoding="utf-8") as f:
        for linha in f:
            if linha.strip().startswith("online-mode="):
                return linha.strip().split("=", 1)[1].lower() == "true"
    return True


def processo_java_ativo() -> bool:
    resultado = subprocess.run(
        ["pgrep", "-f", "paper.jar"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return resultado.returncode == 0


def servidor_pronto_para_entrar(porta: int = 25565) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(1.0)
        return s.connect_ex(("127.0.0.1", porta)) == 0


def ler_tela_playit(ultimas_linhas: int = 10) -> str:
    """Captura o texto atual visível no terminal da sessão tmux do Playit."""
    res = subprocess.run(
        ["tmux", "capture-pane", "-pt", SESSAO_PLAYIT, "-S", f"-{ultimas_linhas}"],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        return ""
    linhas = [l.rstrip() for l in res.stdout.splitlines() if l.strip()]
    return "\n".join(linhas[-ultimas_linhas:])


def playit_ativo() -> bool:
    # 1. Verifica se a sessão tmux 'playit' está viva
    sessao = subprocess.run(
        ["tmux", "has-session", "-t", SESSAO_PLAYIT],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if sessao.returncode == 0:
        # Garante que não está travado em erro de sessão não configurada
        tela = ler_tela_playit(15)
        if "SessionNotSetup" in tela or "command not found" in tela:
            return False
        return True

    # 2. Fallback: detecta se o Playit foi iniciado manualmente fora da sessão tmux
    proc = subprocess.run(
        ["pgrep", "-f", "[p]layit"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc.returncode == 0


async def iniciar_playit() -> tuple[bool, str]:
    if playit_ativo():
        return True, ""

    # Se havia uma sessão antiga travada em erro, limpa antes de subir uma nova
    subprocess.run(
        ["tmux", "kill-session", "-t", SESSAO_PLAYIT],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    log(f"Playit nao detectado. Abrindo sessao tmux '{SESSAO_PLAYIT}'...")
    # Executa sem redirecionar stdout (> arquivo) para preservar o TTY interativo exigido pelo Playit
    res_playit = subprocess.run(
        ["tmux", "new-session", "-d", "-s", SESSAO_PLAYIT, COMANDO_PLAYIT],
        capture_output=True,
        text=True,
    )

    if res_playit.returncode != 0:
        erro_playit = res_playit.stderr.strip() or "Erro ao criar sessao tmux do Playit."
        log(f"Falha ao iniciar o Playit: {erro_playit}", "ERRO")
        return False, erro_playit

    # Aguarda até 10 segundos para o proot-distro carregar o Ubuntu e estabilizar o túnel
    for _ in range(5):
        await asyncio.sleep(2)
        sessao = subprocess.run(
            ["tmux", "has-session", "-t", SESSAO_PLAYIT],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if sessao.returncode != 0:
            log("A sessao tmux do Playit encerrou logo apos iniciar.", "ERRO")
            return False, "A sessao do Playit fechou sozinha."

        tela = ler_tela_playit(10)
        if "SessionNotSetup" in tela:
            log(f"Playit travou em SessionNotSetup. Tela:\n{tela}", "ERRO")
            return False, "Playit sem sessao autenticada (SessionNotSetup)."

    log("Playit iniciado com sucesso.")
    return True, ""


def iniciar_sessao_minecraft() -> tuple[bool, str]:
    log(f"Abrindo sessao tmux '{SESSAO_TMUX}' na pasta '{PASTA_SERVIDOR}'...")
    resultado = subprocess.run(
        ["tmux", "new-session", "-d", "-s", SESSAO_TMUX, "-c", PASTA_SERVIDOR, "./start.sh"],
        capture_output=True,
        text=True,
    )
    if resultado.returncode != 0:
        erro_detalhe = resultado.stderr.strip() or "Erro desconhecido ao executar o tmux."
        log(f"Falha ao executar tmux: {erro_detalhe}", "ERRO")
        return False, erro_detalhe
    return True, ""


def enviar_comando_console(comando: str) -> tuple[bool, str]:
    resultado = subprocess.run(
        ["tmux", "send-keys", "-t", SESSAO_TMUX, comando, "Enter"],
        capture_output=True,
        text=True,
    )
    if resultado.returncode != 0:
        erro = resultado.stderr.strip() or f"Nao foi possivel enviar '{comando}' para a sessao tmux."
        return False, erro
    return True, ""