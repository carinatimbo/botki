import os
from pathlib import Path
from datetime import datetime
from dotenv import load_dotenv

# Carrega as variáveis do arquivo .env na raiz do projeto
load_dotenv(Path(__file__).with_name(".env"))

DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
PASTA_SERVIDOR = os.getenv("PASTA_SERVIDOR", "/app/servidor")
COMANDO_PLAYIT = os.getenv("COMANDO_PLAYIT", "playit")
CARGO_ADMIN_ID = int(os.getenv("CARGO_ADMIN_ID", "0"))

SESSAO_TMUX = "minecraft"
SESSAO_PLAYIT = "playit"


def log(mensagem: str, tipo: str = "INFO"):
    agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    print(f"[{agora}] [{tipo}] {mensagem}", flush=True)


def nick_valido(nick: str) -> bool:
    """Valida caracteres permitidos no Minecraft (Java e Bedrock) para evitar command injection."""
    return bool(nick) and len(nick) <= 16 and nick.replace("_", "").replace(".", "").isalnum()
