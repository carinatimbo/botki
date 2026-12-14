import os
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# Carrega as variáveis do arquivo .env na raiz do projeto
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
PASTA_SERVIDOR = os.getenv("PASTA_SERVIDOR", "/app/servidor")
COMANDO_PLAYIT = os.getenv("COMANDO_PLAYIT", "playit")
CARGO_ADMIN_ID = int(os.getenv("CARGO_ADMIN_ID", "0"))

SESSAO_TMUX = "minecraft"
SESSAO_PLAYIT = "playit"
ARQUIVO_LOG = BASE_DIR / "bot.log"
ARQUIVO_LOG_PLAYIT = BASE_DIR / "playit.log"


def log(mensagem: str, tipo: str = "INFO"):
    agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    linha = f"[{agora}] [{tipo}] {mensagem}"
    print(linha, flush=True)
    with open(ARQUIVO_LOG, "a", encoding="utf-8") as f:
        f.write(linha + "\n")


def nick_valido(nick: str) -> bool:
    """Valida caracteres permitidos no Minecraft (Java e Bedrock) para evitar command injection."""
    return bool(nick) and len(nick) <= 16 and nick.replace("_", "").replace(".", "").isalnum()