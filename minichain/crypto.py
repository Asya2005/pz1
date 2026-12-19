"""Криптографічні примітиви: хеш, детермінована серіалізація, гаманець (Ed25519).

Із зовнішніх бібліотек використовується лише `cryptography` — для ключів і підпису.
Усе, що стосується самого блокчейну, написано в інших модулях власноруч.
"""
from __future__ import annotations

import hashlib
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


def sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(obj) -> bytes:
    """Детермінована серіалізація: ключі відсортовані, без пробілів, лише ASCII.

    Ті самі дані ЗАВЖДИ дають ті самі байти на будь-якому вузлі, тому підпис,
    зроблений на одному вузлі, перевіряється на іншому.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def address_from_pubkey(pubkey_hex: str) -> str:
    """Адреса = перші 20 байтів (40 hex) SHA-256 від публічного ключа."""
    return sha256_hex(bytes.fromhex(pubkey_hex))[:40]


def verify_signature(pubkey_hex: str, signature_hex: str, message: bytes) -> bool:
    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex))
        key.verify(bytes.fromhex(signature_hex), message)
        return True
    except (InvalidSignature, ValueError):
        return False


class Wallet:
    """Пара ключів Ed25519. Приватний ключ ніколи не залишає файл гаманця."""

    def __init__(self, private_key: Ed25519PrivateKey):
        self._private = private_key
        raw_pub = private_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        self.public_hex = raw_pub.hex()
        self.address = address_from_pubkey(self.public_hex)

    @classmethod
    def generate(cls) -> "Wallet":
        return cls(Ed25519PrivateKey.generate())

    @classmethod
    def from_private_hex(cls, private_hex: str) -> "Wallet":
        return cls(Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_hex)))

    @property
    def private_hex(self) -> str:
        return self._private.private_bytes(
            serialization.Encoding.Raw,
            serialization.PrivateFormat.Raw,
            serialization.NoEncryption(),
        ).hex()

    def sign(self, message: bytes) -> str:
        return self._private.sign(message).hex()

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {"private_key": self.private_hex, "public_key": self.public_hex, "address": self.address},
                f,
                indent=2,
            )

    @classmethod
    def load(cls, path: str) -> "Wallet":
        with open(path, encoding="utf-8") as f:
            return cls.from_private_hex(json.load(f)["private_key"])
