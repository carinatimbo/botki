import logging
import os
import re
import sys
from datetime import time as dt_time, timezone, tzinfo
from logging.handlers import RotatingFileHandler
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from dotenv import load_dotenv

# Carrega as variáveis do arquivo .env na raiz do projeto
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

_ERROS_CONFIG: list[str] = []
_ERROS_BACKUP: list[str] = []


def _ler_int_env(nome: str, padrao: int | None = None, erros: list[str] | None = None) -> int | None:
    valor = os.getenv(nome)
    if valor is None or not valor.strip():
        return padrao
    try:
        return int(valor.strip())
    except ValueError:
        (erros if erros is not None else _ERROS_CONFIG).append(
            f"Variavel {nome} invalida ('{valor}'): deve ser um numero inteiro."
        )
        return padrao


def _ler_bool_env(nome: str, padrao: bool = False) -> bool:
    valor = os.getenv(nome)
    if valor is None or not valor.strip():
        return padrao
    return valor.strip().lower() in ("1", "true", "sim", "yes", "on")


_REGEX_HORARIO = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\.?$|^(\d{1,2}):(\d{2})$", re.IGNORECASE)


def parse_horario(texto: str) -> tuple[int, int] | None:
    """Converte horarios como '04:00', '3:00', '03:00AM', '11:30 PM' ou '4am' em (hora, minuto)."""
    match = _REGEX_HORARIO.fullmatch(texto.strip())
    if not match:
        return None

    if match.group(3):  # Formato 12h com AM/PM
        hora = int(match.group(1))
        minuto = int(match.group(2) or 0)
        if not 1 <= hora <= 12 or not 0 <= minuto <= 59:
            return None
        periodo = match.group(3).lower()
        if periodo == "a":
            hora = 0 if hora == 12 else hora
        else:
            hora = 12 if hora == 12 else hora + 12
        return hora, minuto

    hora = int(match.group(4))  # Formato 24h
    minuto = int(match.group(5))
    if not 0 <= hora <= 23 or not 0 <= minuto <= 59:
        return None
    return hora, minuto


def _ler_fuso_env(nome: str, padrao: str) -> tzinfo:
    nome_fuso = (os.getenv(nome) or padrao).strip() or padrao
    try:
        return ZoneInfo(nome_fuso)
    except (ZoneInfoNotFoundError, ValueError):
        _ERROS_BACKUP.append(
            f"Variavel {nome} invalida ('{nome_fuso}'): fuso nao encontrado (instale o pacote tzdata). Usando UTC."
        )
        return timezone.utc


DISCORD_TOKEN = (os.getenv("DISCORD_TOKEN") or "").strip()
PASTA_SERVIDOR = (os.getenv("PASTA_SERVIDOR") or "/app/servidor").strip()
COMANDO_PLAYIT = (os.getenv("COMANDO_PLAYIT") or "playit").strip()
CARGO_ADMIN_ID = _ler_int_env("CARGO_ADMIN_ID", padrao=0) or 0
DISCORD_GUILD_ID = _ler_int_env("DISCORD_GUILD_ID", padrao=None)
NOME_ADMIN = (os.getenv("NOME_ADMIN") or "Frank").strip() or "Frank"

SESSAO_TMUX = "minecraft"
SESSAO_PLAYIT = "playit"
PORTA_MINECRAFT = 25565
TIMEOUT_INICIAR_MC = 120
TIMEOUT_PARAR_MC = _ler_int_env("TIMEOUT_PARAR_MC", padrao=150) or 150
TIMEOUT_PLAYIT = 30
ARQUIVO_LOG = BASE_DIR / "bot.log"
ARQUIVO_LOG_BACKUP = BASE_DIR / "backup.log"
MSG_CONTATO_ADMIN = f"Pede pro {NOME_ADMIN} olhar os logs."

# --- Backup automatico (rclone + Google Drive) ---
BACKUP_ATIVO = _ler_bool_env("BACKUP_ATIVO", padrao=False)
BACKUP_FUSO = _ler_fuso_env("BACKUP_FUSO", "America/Sao_Paulo")
BACKUP_HORARIO_TEXTO = (os.getenv("BACKUP_HORARIO") or "04:00").strip() or "04:00"
_horario_backup = parse_horario(BACKUP_HORARIO_TEXTO)
if _horario_backup is None:
    _ERROS_BACKUP.append(
        f"Variavel BACKUP_HORARIO invalida ('{BACKUP_HORARIO_TEXTO}'). Use formatos como 04:00, 3:00, 03:00AM ou 11:30 PM."
    )
    _horario_backup = (4, 0)
BACKUP_HORARIO = dt_time(hour=_horario_backup[0], minute=_horario_backup[1], tzinfo=BACKUP_FUSO)
BACKUP_TIMEOUT_MINUTOS = _ler_int_env("BACKUP_TIMEOUT_MINUTOS", padrao=60, erros=_ERROS_BACKUP) or 60
_retencao_qtd = _ler_int_env("BACKUP_RETENCAO_QUANTIDADE", padrao=None, erros=_ERROS_BACKUP)
_retencao_dias_legado = _ler_int_env("BACKUP_RETENCAO_DIAS", padrao=None, erros=_ERROS_BACKUP)
BACKUP_RETENCAO_QUANTIDADE = (
    _retencao_qtd
    if _retencao_qtd is not None
    else (_retencao_dias_legado if _retencao_dias_legado is not None else 2)
)
RCLONE_REMOTE = (os.getenv("RCLONE_REMOTE") or "gdrive").strip().rstrip(":") or "gdrive"
BACKUP_DESTINO_DRIVE = (os.getenv("BACKUP_DESTINO_DRIVE") or "Backups-Minecraft").strip() or "Backups-Minecraft"
if BACKUP_TIMEOUT_MINUTOS <= 0:
    _ERROS_BACKUP.append("Variavel BACKUP_TIMEOUT_MINUTOS deve ser maior que zero.")
    BACKUP_TIMEOUT_MINUTOS = 60
if BACKUP_RETENCAO_QUANTIDADE <= 0:
    _ERROS_BACKUP.append("Variavel BACKUP_RETENCAO_QUANTIDADE deve ser maior que zero.")
    BACKUP_RETENCAO_QUANTIDADE = 2

_REGEX_NICK_ASCII = re.compile(r"^\.?[A-Za-z0-9_]{1,16}$")

_logger = logging.getLogger("botki")
_logger.setLevel(logging.INFO)
_logger.propagate = False

if not _logger.handlers:
    _formato = logging.Formatter("[%(asctime)s] %(message)s", datefmt="%d/%m/%Y %H:%M:%S")

    _console_handler = logging.StreamHandler(sys.stdout)
    _console_handler.setFormatter(_formato)
    _logger.addHandler(_console_handler)

    _file_handler = RotatingFileHandler(
        ARQUIVO_LOG,
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    _file_handler.setFormatter(_formato)
    _logger.addHandler(_file_handler)

_NIVEIS_LOG = {
    "INFO": logging.INFO,
    "AVISO": logging.WARNING,
    "ERRO": logging.ERROR,
}


def log(mensagem: str, tipo: str = "INFO") -> None:
    nivel = _NIVEIS_LOG.get(tipo.upper(), logging.INFO)
    _logger.log(nivel, f"[{tipo}] {mensagem}")


def validar_config() -> list[str]:
    """Retorna lista de erros criticos de configuracao encontrados no .env."""
    erros = list(_ERROS_CONFIG)
    if not DISCORD_TOKEN:
        erros.append("Variavel DISCORD_TOKEN nao encontrada ou vazia! Verifique seu arquivo .env.")
    if CARGO_ADMIN_ID <= 0 and not any("CARGO_ADMIN_ID" in e for e in erros):
        erros.append("Variavel CARGO_ADMIN_ID nao configurada ou invalida! Defina um ID numerico valido no .env.")
    if not PASTA_SERVIDOR:
        erros.append("Variavel PASTA_SERVIDOR nao pode ficar vazia.")
    if not COMANDO_PLAYIT:
        erros.append("Variavel COMANDO_PLAYIT nao pode ficar vazia.")
    if BACKUP_ATIVO:
        erros.extend(_ERROS_BACKUP)
    return erros


def nick_valido(nick: str) -> bool:
    """Valida caracteres ASCII permitidos no Minecraft (Java e Bedrock) para evitar command injection."""
    if not nick or len(nick) > 16 or not _REGEX_NICK_ASCII.fullmatch(nick):
        return False
    return any(c.isalnum() for c in nick)
