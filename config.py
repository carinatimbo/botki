import logging
import os
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from dotenv import load_dotenv

# Carrega as variáveis do arquivo .env na raiz do projeto
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

_ERROS_CONFIG: list[str] = []


def _ler_int_env(nome: str, padrao: int | None = None) -> int | None:
    valor = os.getenv(nome)
    if valor is None or not valor.strip():
        return padrao
    try:
        return int(valor.strip())
    except ValueError:
        _ERROS_CONFIG.append(f"Variavel {nome} invalida ('{valor}'): deve ser um numero inteiro.")
        return padrao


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
TIMEOUT_PARAR_MC = 60
TIMEOUT_PLAYIT = 30
ARQUIVO_LOG = BASE_DIR / "bot.log"
MSG_CONTATO_ADMIN = f"Pede pro {NOME_ADMIN} olhar os logs."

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
    return erros


def nick_valido(nick: str) -> bool:
    """Valida caracteres ASCII permitidos no Minecraft (Java e Bedrock) para evitar command injection."""
    if not nick or len(nick) > 16 or not _REGEX_NICK_ASCII.fullmatch(nick):
        return False
    return any(c.isalnum() for c in nick)
