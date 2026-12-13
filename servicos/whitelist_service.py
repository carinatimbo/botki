import os
import json
import uuid
import hashlib
import urllib.request
from config import PASTA_SERVIDOR


def caminho_whitelist() -> str:
    return os.path.join(PASTA_SERVIDOR, "whitelist.json")


def gerar_uuid_offline(nick: str) -> str:
    # Padrão oficial do Minecraft para OfflinePlayer:<nick> (UUID v3)
    hash_md5 = hashlib.md5(f"OfflinePlayer:{nick}".encode("utf-8")).digest()
    byte_array = bytearray(hash_md5)
    byte_array[6] = (byte_array[6] & 0x0F) | 0x30
    byte_array[8] = (byte_array[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(byte_array)))


def buscar_uuid_mojang(nick: str) -> str | None:
    url = f"https://api.mojang.com/users/profiles/minecraft/{nick}"
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            if resp.status == 200:
                dados = json.loads(resp.read().decode("utf-8"))
                raw = dados["id"]
                return str(uuid.UUID(hex=raw))
    except Exception:
        return None
    return None


def ler_whitelist() -> list[dict]:
    caminho = caminho_whitelist()
    if not os.path.exists(caminho):
        return []
    with open(caminho, "r", encoding="utf-8") as f:
        return json.load(f)


def salvar_whitelist(whitelist: list[dict]) -> None:
    caminho = caminho_whitelist()
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(whitelist, f, indent=2, ensure_ascii=False)
