"""Блок: заголовок + список транзакцій. Хеш блоку = SHA-256 від заголовка."""
from __future__ import annotations

from dataclasses import dataclass, field

from .crypto import canonical, sha256_hex
from .merkle import merkle_root
from .params import ValidationError
from .transaction import Transaction


def meets_difficulty(hash_hex: str, bits: int) -> bool:
    """Складність у БІТАХ: хеш (як 256-бітне число) має бути менший за 2^(256-bits)."""
    return int(hash_hex, 16) < (1 << (256 - bits))


@dataclass
class Block:
    index: int
    timestamp: int          # мілісекунди з 1970
    prev_hash: str
    merkle_root: str
    difficulty: int         # кількість провідних нульових бітів
    nonce: int = 0          # підбирає майнер
    transactions: list = field(default_factory=list)

    def header(self) -> dict:
        return {
            "index": self.index,
            "timestamp": self.timestamp,
            "prev_hash": self.prev_hash,
            "merkle_root": self.merkle_root,
            "difficulty": self.difficulty,
            "nonce": self.nonce,
        }

    def header_bytes(self) -> bytes:
        return canonical(self.header())

    def hash(self) -> str:
        # ніколи не кешується: будь-яка зміна заголовка одразу змінює хеш
        return sha256_hex(self.header_bytes())

    def compute_merkle_root(self) -> str:
        return merkle_root([tx.txid() for tx in self.transactions])

    def work(self) -> int:
        """Очікувана кількість спроб для знаходження блоку: 2^bits."""
        return 1 << self.difficulty

    def to_dict(self) -> dict:
        d = self.header()
        d["hash"] = self.hash()  # довідково; при завантаженні ігнорується й перераховується
        d["transactions"] = [tx.to_dict() for tx in self.transactions]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Block":
        try:
            blk = cls(
                d["index"], d["timestamp"], d["prev_hash"], d["merkle_root"],
                d["difficulty"], d["nonce"],
                [Transaction.from_dict(t) for t in d.get("transactions", [])],
            )
        except (KeyError, TypeError) as e:
            raise ValidationError(f"некоректний блок: {e!r}")
        ints = (blk.index, blk.timestamp, blk.difficulty, blk.nonce)
        if not all(isinstance(x, int) and not isinstance(x, bool) for x in ints):
            raise ValidationError("некоректні типи полів заголовка")
        if not (isinstance(blk.prev_hash, str) and isinstance(blk.merkle_root, str)):
            raise ValidationError("некоректні типи полів заголовка")
        if not 0 <= blk.difficulty <= 256:
            raise ValidationError("складність поза допустимими межами")
        return blk
