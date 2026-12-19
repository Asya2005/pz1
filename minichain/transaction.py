"""Транзакція: відправник, отримувач, сума, комісія, nonce, підпис."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .crypto import Wallet, address_from_pubkey, canonical, sha256_hex, verify_signature
from .params import ValidationError

COINBASE = "COINBASE"
_ADDR = re.compile(r"^[0-9a-f]{40}$")


def is_address(s) -> bool:
    return isinstance(s, str) and _ADDR.match(s) is not None


def _is_int(x) -> bool:
    return isinstance(x, int) and not isinstance(x, bool)


@dataclass
class Transaction:
    sender: str          # адреса відправника (або "COINBASE")
    recipient: str       # адреса отримувача
    amount: int          # сума
    fee: int             # комісія майнеру
    nonce: int           # порядковий номер транзакції цього відправника (0, 1, 2, ...)
    pubkey: str = ""     # публічний ключ відправника (hex) — потрібен для перевірки підпису
    signature: str = ""  # підпис Ed25519 (hex)

    # ---- створення ----
    @classmethod
    def create_signed(cls, wallet: Wallet, recipient: str, amount: int, fee: int, nonce: int) -> "Transaction":
        tx = cls(wallet.address, recipient, amount, fee, nonce, pubkey=wallet.public_hex)
        tx.signature = wallet.sign(tx.signing_payload())
        return tx

    @classmethod
    def coinbase(cls, miner: str, amount: int, height: int) -> "Transaction":
        # nonce = номер блоку, тому coinbase різних блоків завжди мають різні txid
        return cls(COINBASE, miner, amount, 0, height)

    @property
    def is_coinbase(self) -> bool:
        return self.sender == COINBASE

    # ---- серіалізація ----
    def signing_payload(self) -> bytes:
        """Що саме підписується: ВСІ поля, крім самого підпису.

        Оскільки в повідомлення входять відправник, отримувач, сума, комісія, nonce і
        публічний ключ, підпис не можна «переклеїти» на іншу транзакцію: будь-яка зміна
        поля дає інші байти, і перевірка підпису провалюється.
        """
        return canonical(
            {
                "sender": self.sender,
                "recipient": self.recipient,
                "amount": self.amount,
                "fee": self.fee,
                "nonce": self.nonce,
                "pubkey": self.pubkey,
            }
        )

    def to_dict(self) -> dict:
        return {
            "sender": self.sender,
            "recipient": self.recipient,
            "amount": self.amount,
            "fee": self.fee,
            "nonce": self.nonce,
            "pubkey": self.pubkey,
            "signature": self.signature,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Transaction":
        try:
            tx = cls(
                d["sender"], d["recipient"], d["amount"], d["fee"], d["nonce"],
                d.get("pubkey", ""), d.get("signature", ""),
            )
        except (KeyError, TypeError) as e:
            raise ValidationError(f"некоректна транзакція: {e!r}")
        if not (isinstance(tx.sender, str) and isinstance(tx.recipient, str)
                and _is_int(tx.amount) and _is_int(tx.fee) and _is_int(tx.nonce)
                and isinstance(tx.pubkey, str) and isinstance(tx.signature, str)):
            raise ValidationError("некоректні типи полів транзакції")
        return tx

    def txid(self) -> str:
        """Ідентифікатор = SHA-256 від ПОВНОЇ транзакції (разом з підписом)."""
        return sha256_hex(canonical(self.to_dict()))

    # ---- перевірка ----
    def check_signature(self) -> None:
        """Формат + підпис. Для coinbase не викликається (вона без підпису)."""
        if self.is_coinbase:
            raise ValidationError("coinbase-транзакція не може бути надіслана ззовні")
        if not is_address(self.sender) or not is_address(self.recipient):
            raise ValidationError("некоректна адреса відправника або отримувача")
        if self.amount <= 0:
            raise ValidationError("сума має бути додатною")
        if self.fee < 0 or self.nonce < 0:
            raise ValidationError("комісія і nonce не можуть бути від'ємними")
        try:
            addr = address_from_pubkey(self.pubkey)
        except ValueError:
            raise ValidationError("публічний ключ не є коректним hex")
        if addr != self.sender:
            raise ValidationError("адреса відправника не збігається з хешем публічного ключа")
        if not verify_signature(self.pubkey, self.signature, self.signing_payload()):
            raise ValidationError("підпис недійсний")
