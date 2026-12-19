"""Дерево Меркла — власна реалізація (без бібліотек).

Листки — txid транзакцій. Якщо на рівні непарна кількість хешів, останній дублюється.
"""
from __future__ import annotations

from .crypto import sha256_hex


def _pair_hash(left: str, right: str) -> str:
    return sha256_hex(bytes.fromhex(left) + bytes.fromhex(right))


def merkle_root(leaves: list[str]) -> str:
    if not leaves:
        return sha256_hex(b"")  # корінь порожнього списку
    level = list(leaves)
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])  # непарна кількість: дублюємо останній
        level = [_pair_hash(level[i], level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def merkle_proof(leaves: list[str], index: int) -> list[tuple[str, bool]]:
    """Доказ входження листка: список (хеш-сусід, сусід_справа?) від листка до кореня."""
    if not 0 <= index < len(leaves):
        raise IndexError("немає такого листка")
    proof = []
    level = list(leaves)
    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])
        sibling = index ^ 1
        proof.append((level[sibling], sibling > index))
        level = [_pair_hash(level[i], level[i + 1]) for i in range(0, len(level), 2)]
        index //= 2
    return proof


def verify_proof(leaf: str, proof: list[tuple[str, bool]], root: str) -> bool:
    h = leaf
    for sibling, sibling_is_right in proof:
        h = _pair_hash(h, sibling) if sibling_is_right else _pair_hash(sibling, h)
    return h == root
