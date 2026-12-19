import hashlib
import json
import os
import tempfile
import uuid
import aiohttp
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


async def buscar_uuid_mojang(nick: str) -> str | None:
    """Consulta a API da Mojang de forma assincrona; retorna None se a conta nao existir."""
    url = f"https://api.mojang.com/users/profiles/minecraft/{nick}"
    timeout = aiohttp.ClientTimeout(total=5)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url) as resp:
            if resp.status == 200:
                dados = await resp.json()
                return str(uuid.UUID(hex=dados["id"]))
            if resp.status in (204, 404):
                return None
            raise RuntimeError(f"API da Mojang retornou status HTTP {resp.status}.")


def ler_whitelist() -> list[dict]:
    caminho = caminho_whitelist()
    if not os.path.exists(caminho):
        return []
    try:
        with open(caminho, "r", encoding="utf-8") as f:
            conteudo = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(f"Arquivo whitelist.json invalido ou corrompido: {e}") from e

    if not isinstance(conteudo, list):
        raise ValueError("Estrutura inesperada no whitelist.json (esperada uma lista).")
    return conteudo


def salvar_whitelist(whitelist: list[dict]) -> None:
    caminho = caminho_whitelist()
    pasta = os.path.dirname(caminho) or "."
    os.makedirs(pasta, exist_ok=True)

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            dir=pasta,
            prefix=".whitelist_",
            suffix=".tmp",
            encoding="utf-8",
            delete=False,
        ) as tmp:
            tmp_path = tmp.name
            json.dump(whitelist, tmp, indent=2, ensure_ascii=False)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_path, caminho)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise
