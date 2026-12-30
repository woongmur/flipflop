"""Password required before a phone is unlocked or jailbroken.

Only a scrypt hash is stored, in a root-owned file. No file means locked.
This stops misuse through FLIPFLOP; root on this machine can always replace it.
"""
import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

PATH = Path("/etc/flipflop/unlock.json")
MIN_LENGTH = 10


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26)


def is_set() -> bool:
    return PATH.exists()


def store(password: str) -> None:
    if len(password) < MIN_LENGTH:
        raise ValueError(f"비밀번호는 {MIN_LENGTH}자 이상이어야 합니다")
    salt = secrets.token_bytes(16)
    PATH.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    temp = PATH.with_suffix(".tmp")
    temp.write_text(json.dumps({"salt": salt.hex(), "hash": _hash(password, salt).hex()}))
    os.chmod(temp, 0o644)
    temp.replace(PATH)


def verify(password: str) -> bool:
    try:
        saved = json.loads(PATH.read_text())
        return hmac.compare_digest(_hash(password, bytes.fromhex(saved["salt"])), bytes.fromhex(saved["hash"]))
    except (OSError, ValueError, KeyError, TypeError):
        return False
