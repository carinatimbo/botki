import asyncio
import os
import shutil
import tempfile
import time
from datetime import datetime
from config import (
    ARQUIVO_LOG_BACKUP,
    BACKUP_DESTINO_DRIVE,
    BACKUP_FUSO,
    BACKUP_RETENCAO_QUANTIDADE,
    BACKUP_TIMEOUT_MINUTOS,
    PASTA_SERVIDOR,
    RCLONE_REMOTE,
    log,
)
from servicos.sistema import (
    LOCK_CICLO_VIDA,
    _executar_comando,
    aguardar_minecraft_pronto,
    enviar_comando_console,
    iniciar_playit,
    iniciar_sessao_minecraft,
    listar_pids_java,
    parar_minecraft,
    processo_java_ativo,
    sessao_minecraft_viva,
    servidor_pronto_para_entrar,
)

PREFIXO_ARQUIVO = "backup-tribu-ki-"

# Exclusoes relativas a raiz do servidor (tar e executado com -C PASTA_SERVIDOR .)
_EXCLUSOES_TAR = (
    "./cache",
    "./libraries",
    "./versions",
    "./logs/*.gz",
    "*.tmp",
    "session.lock",
)

# Contagem regressiva no chat antes de desligar: (mensagem, segundos de espera depois dela)
_CONTAGEM_REGRESSIVA = (
    ("[Aviso] O servidor vai fechar em 5 minutos para backup diario!", 240),
    ("[Aviso] Backup em 1 minuto! Salvem suas coisas e fiquem em um lugar seguro.", 50),
    ("[Aviso] Backup em 10...", 5),
    ("[Aviso] 5...", 2),
    ("[Aviso] 3...", 1),
    ("[Aviso] 2...", 1),
    ("[Aviso] 1...", 1),
)

_backup_em_andamento = False


class ErroBackup(Exception):
    """Falha esperada no fluxo de backup (mensagem ja pronta para o log)."""


def backup_em_andamento() -> bool:
    return _backup_em_andamento


def rclone_disponivel() -> bool:
    return shutil.which("rclone") is not None


def _agora() -> datetime:
    return datetime.now(BACKUP_FUSO)


def _formatar_data(momento: datetime) -> str:
    return momento.strftime("%d/%m/%Y %H:%M:%S")


def _formatar_duracao(segundos: float) -> str:
    minutos, seg = divmod(int(segundos), 60)
    return f"{minutos}min {seg:02d}s" if minutos else f"{seg}s"


def _resumir_erro(texto: str, limite: int = 400) -> str:
    texto = " ".join(texto.split())
    return texto[:limite] + ("..." if len(texto) > limite else "")


# --- backup.log -------------------------------------------------------------

def _escrever_backup_log(linha: str) -> None:
    with open(ARQUIVO_LOG_BACKUP, "a", encoding="utf-8") as f:
        f.write(linha + "\n")


def _registrar(mensagem: str, tipo: str = "INFO") -> None:
    """Registra no backup.log e no bot.log ao mesmo tempo."""
    _escrever_backup_log(f"[{_formatar_data(_agora())}] [{tipo}] {mensagem}")
    log(f"[BACKUP] {mensagem}", tipo)


def _iniciar_backup_log(origem: str, inicio: datetime) -> None:
    """Apaga e recria o backup.log para conter somente o ultimo backup."""
    with open(ARQUIVO_LOG_BACKUP, "w", encoding="utf-8") as f:
        f.write("=== BACKUP TRIBU KI ===\n")
        f.write(f"INICIO={_formatar_data(inicio)}\n")
        f.write(f"ORIGEM={origem}\n")
        f.write("STATUS=EM_ANDAMENTO\n")
        f.write("-" * 40 + "\n")


def _finalizar_backup_log(campos: dict[str, str]) -> None:
    _escrever_backup_log("-" * 40)
    for chave, valor in campos.items():
        _escrever_backup_log(f"{chave}={valor}")


def ler_resumo_ultimo_backup() -> dict[str, str] | None:
    """Le os campos CHAVE=VALOR do backup.log (o ultimo valor de cada chave prevalece)."""
    if not ARQUIVO_LOG_BACKUP.exists():
        return None

    resumo: dict[str, str] = {}
    with open(ARQUIVO_LOG_BACKUP, "r", encoding="utf-8", errors="replace") as f:
        for linha in f:
            linha = linha.rstrip("\r\n")
            if linha.startswith("[") or "=" not in linha:
                continue
            chave, valor = linha.split("=", 1)
            if chave.isupper():
                resumo[chave] = valor
    return resumo


# --- Etapas do backup ---------------------------------------------------------

async def _contagem_regressiva() -> None:
    _registrar("Iniciando contagem regressiva de 5 minutos no chat do servidor.")
    for mensagem, espera in _CONTAGEM_REGRESSIVA:
        sucesso, erro = await enviar_comando_console(f"say {mensagem}")
        if not sucesso:
            _registrar(f"Nao foi possivel enviar aviso no chat: {erro}", "AVISO")
        await asyncio.sleep(espera)


async def _compactar(caminho_arquivo: str) -> float:
    _registrar(f"Compactando '{PASTA_SERVIDOR}' em '{caminho_arquivo}'...")
    inicio = time.monotonic()

    args = ["tar", "-czf", caminho_arquivo]
    args += [f"--exclude={padrao}" for padrao in _EXCLUSOES_TAR]
    args += ["-C", PASTA_SERVIDOR, "."]

    rc, _, stderr = await _executar_comando(*args, timeout=None)
    # GNU tar retorna 1 quando algum arquivo mudou durante a leitura (arquivo ainda e gerado)
    if rc == 1:
        _registrar(f"tar terminou com avisos: {_resumir_erro(stderr)}", "AVISO")
    elif rc != 0:
        raise ErroBackup(f"Falha na compactacao (tar codigo {rc}): {_resumir_erro(stderr)}")

    if not os.path.exists(caminho_arquivo):
        raise ErroBackup("O arquivo compactado nao foi gerado.")

    tamanho_mb = os.path.getsize(caminho_arquivo) / (1024 * 1024)
    _registrar(f"Compactacao concluida: {tamanho_mb:.1f} MB em {_formatar_duracao(time.monotonic() - inicio)}.")
    return tamanho_mb


async def _enviar_para_drive(caminho_arquivo: str) -> None:
    destino = f"{RCLONE_REMOTE}:{BACKUP_DESTINO_DRIVE}"
    _registrar(f"Enviando backup para '{destino}' via rclone...")
    inicio = time.monotonic()

    rc, _, stderr = await _executar_comando("rclone", "copy", caminho_arquivo, destino, timeout=None)
    if rc != 0:
        raise ErroBackup(f"Falha no upload (rclone codigo {rc}): {_resumir_erro(stderr)}")

    _registrar(f"Upload concluido em {_formatar_duracao(time.monotonic() - inicio)}.")


async def _aplicar_retencao() -> None:
    destino = f"{RCLONE_REMOTE}:{BACKUP_DESTINO_DRIVE}"
    _registrar(
        f"Aplicando retencao em '{destino}' (manter os {BACKUP_RETENCAO_QUANTIDADE} backups mais recentes)..."
    )

    rc, stdout, stderr = await _executar_comando(
        "rclone",
        "lsf",
        "--files-only",
        "--include",
        f"{PREFIXO_ARQUIVO}*.tar.gz",
        destino,
        timeout=None,
    )
    if rc != 0:
        # O backup novo ja esta no Drive; falha na limpeza nao invalida o backup
        _registrar(f"Falha ao listar backups para retencao (rclone codigo {rc}): {_resumir_erro(stderr)}", "AVISO")
        return

    arquivos = sorted(linha.strip() for linha in stdout.splitlines() if linha.strip())
    if len(arquivos) <= BACKUP_RETENCAO_QUANTIDADE:
        _registrar(
            f"Retencao concluida: {len(arquivos)} backup(s) no Drive (limite: {BACKUP_RETENCAO_QUANTIDADE})."
        )
        return

    para_apagar = arquivos[:-BACKUP_RETENCAO_QUANTIDADE]
    apagados = 0
    for nome in para_apagar:
        caminho_remoto = f"{destino}{nome}" if destino.endswith(":") else f"{destino.rstrip('/')}/{nome}"
        rc_del, _, stderr_del = await _executar_comando("rclone", "deletefile", caminho_remoto, timeout=None)
        if rc_del != 0:
            _registrar(
                f"Falha ao remover backup antigo '{nome}' (rclone codigo {rc_del}): {_resumir_erro(stderr_del)}",
                "AVISO",
            )
        else:
            apagados += 1
            _registrar(f"Backup antigo removido do Drive: {nome}")

    _registrar(
        f"Retencao concluida: {apagados}/{len(para_apagar)} backup(s) antigo(s) removido(s); "
        f"mantidos os {BACKUP_RETENCAO_QUANTIDADE} mais recentes."
    )


async def _fluxo_backup(estado: dict) -> None:
    if not rclone_disponivel():
        raise ErroBackup("rclone nao encontrado no PATH. Instale e configure com 'rclone config'.")
    if not shutil.which("tar"):
        raise ErroBackup("tar nao encontrado no PATH.")
    if not os.path.isdir(PASTA_SERVIDOR):
        raise ErroBackup(f"PASTA_SERVIDOR '{PASTA_SERVIDOR}' nao existe.")

    estado["estava_online"] = await processo_java_ativo()
    _registrar(f"Servidor estava {'ONLINE' if estado['estava_online'] else 'OFFLINE'} no inicio do backup.")

    if estado["estava_online"]:
        if not await sessao_minecraft_viva():
            pids_txt = ", ".join(str(pid) for pid, _ in await listar_pids_java()) or "desconhecido"
            raise ErroBackup(
                f"Processo Java detectado fora da sessao tmux 'minecraft' (PIDs: {pids_txt}). "
                "Nao e possivel desligar com seguranca."
            )

        if await servidor_pronto_para_entrar():
            await _contagem_regressiva()
        else:
            _registrar(
                "Servidor nao esta aceitando conexoes na porta; pulando contagem regressiva e tentando parar.",
                "AVISO",
            )

        resultado, erro, segundos = await parar_minecraft()
        if resultado != "parado":
            raise ErroBackup(f"Nao foi possivel desligar o servidor com seguranca: {erro}")
        _registrar(f"Servidor desligado com seguranca em ~{segundos}s.")

    nome_arquivo = f"{PREFIXO_ARQUIVO}{_agora().strftime('%Y-%m-%d_%H-%M')}.tar.gz"
    estado["arquivo"] = os.path.join(tempfile.gettempdir(), nome_arquivo)

    estado["tamanho_mb"] = await _compactar(estado["arquivo"])
    await _enviar_para_drive(estado["arquivo"])
    await _aplicar_retencao()


async def _religar_servidor() -> str:
    """Religa Playit e Minecraft apos o backup. Retorna 'SUCESSO' ou 'FALHA'."""
    _registrar("Religando o servidor, pois ele estava online antes do backup...")

    sucesso_playit, erro_playit = await iniciar_playit()
    if not sucesso_playit:
        _registrar(f"Nao foi possivel religar o Playit: {erro_playit}", "AVISO")

    if await processo_java_ativo():
        if await servidor_pronto_para_entrar():
            _registrar("O processo Java ainda esta ativo e aceitando conexoes; nao e necessario iniciar o Minecraft.", "AVISO")
            return "SUCESSO" if sucesso_playit else "FALHA"

        _registrar(
            "Processo Java ainda ativo, mas a porta ja fechou (encerramento em andamento). Aguardando ate 60s para religar...",
            "AVISO",
        )
        for _ in range(30):
            await asyncio.sleep(2)
            if not await processo_java_ativo():
                break
        else:
            _registrar("Processo Java nao encerrou apos aguardar mais 60s; abortando religamento.", "ERRO")
            return "FALHA"

    sucesso_mc, erro_mc = await iniciar_sessao_minecraft()
    if not sucesso_mc:
        _registrar(f"Falha ao religar o Minecraft: {erro_mc}", "ERRO")
        return "FALHA"

    resultado, segundos = await aguardar_minecraft_pronto()
    if resultado == "pronto":
        _registrar(f"Servidor religado e aceitando conexoes em ~{segundos}s.")
        return "SUCESSO" if sucesso_playit else "FALHA"

    _registrar(f"Servidor nao ficou pronto apos o backup (resultado: {resultado}).", "ERRO")
    return "FALHA"


def _remover_arquivo_temporario(caminho: str | None) -> None:
    if not caminho or not os.path.exists(caminho):
        return
    try:
        os.remove(caminho)
        _registrar("Arquivo temporario removido do armazenamento local.")
    except OSError as e:
        _registrar(f"Nao foi possivel remover o arquivo temporario '{caminho}': {e}", "AVISO")


# --- Ponto de entrada ---------------------------------------------------------

async def executar_backup(origem: str = "automatico") -> bool:
    """Executa o ciclo completo de backup. Retorna True em caso de sucesso."""
    global _backup_em_andamento

    if _backup_em_andamento:
        log("[BACKUP] Ja existe um backup em andamento. Nova execucao ignorada.", "AVISO")
        return False

    _backup_em_andamento = True
    try:
        if LOCK_CICLO_VIDA.locked():
            log("[BACKUP] Aguardando outra operacao de ligar/desligar terminar...", "AVISO")

        async with LOCK_CICLO_VIDA:
            return await _executar_backup_com_lock(origem)
    finally:
        _backup_em_andamento = False


async def _executar_backup_com_lock(origem: str) -> bool:
    inicio = _agora()
    inicio_monotonic = time.monotonic()
    _iniciar_backup_log(origem, inicio)
    _registrar(f"Backup iniciado (origem: {origem}, timeout: {BACKUP_TIMEOUT_MINUTOS} min).")

    estado: dict = {"estava_online": False, "arquivo": None, "tamanho_mb": None}
    status = "FALHA"
    motivo = ""

    try:
        await asyncio.wait_for(_fluxo_backup(estado), timeout=BACKUP_TIMEOUT_MINUTOS * 60)
        status = "SUCESSO"
    except asyncio.TimeoutError:
        decorrido = _formatar_duracao(time.monotonic() - inicio_monotonic)
        motivo = f"TIMEOUT - Tempo limite excedido ({BACKUP_TIMEOUT_MINUTOS} min)"
        _registrar(f"Backup cancelado por TIMEOUT apos {decorrido}. Subprocessos encerrados.", "ERRO")
    except ErroBackup as e:
        motivo = str(e)
        _registrar(motivo, "ERRO")
    except Exception as e:
        motivo = f"Erro inesperado: {e}"
        _registrar(motivo, "ERRO")
    finally:
        _remover_arquivo_temporario(estado["arquivo"])

    duracao = _formatar_duracao(time.monotonic() - inicio_monotonic)
    _registrar(f"Backup finalizado com status {status} em {duracao}.", "INFO" if status == "SUCESSO" else "ERRO")

    religar = "NAO_NECESSARIO"
    if estado["estava_online"]:
        try:
            religar = await _religar_servidor()
        except Exception as e:
            religar = "FALHA"
            _registrar(f"Erro inesperado ao religar o servidor: {e}", "ERRO")

    campos = {
        "STATUS": status,
        "TERMINO": _formatar_data(_agora()),
        "DURACAO": duracao,
        "TAMANHO_MB": f"{estado['tamanho_mb']:.1f}" if estado["tamanho_mb"] is not None else "-",
        "RELIGAR_SERVIDOR": religar,
    }
    if motivo:
        campos["MOTIVO"] = motivo
    _finalizar_backup_log(campos)

    return status == "SUCESSO"
