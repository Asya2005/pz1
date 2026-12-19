"""Ланцюг блоків: стан рахунків, правила валідності, складність, збереження у файл."""
from __future__ import annotations

import json
import math
import os

from .block import Block, meets_difficulty
from .merkle import merkle_root
from .params import DEFAULT, GENESIS_TS, Params, ValidationError
from .transaction import Transaction, is_address


class ChainState:
    """Стан, що отримується повторним проходом по ланцюгу: баланси, nonce, відомі txid."""

    def __init__(self):
        self.balances: dict[str, int] = {}
        self.nonces: dict[str, int] = {}   # наступний очікуваний nonce відправника
        self.txids: set[str] = set()

    def copy(self) -> "ChainState":
        c = ChainState()
        c.balances = dict(self.balances)
        c.nonces = dict(self.nonces)
        c.txids = set(self.txids)
        return c


def make_genesis(params: Params = DEFAULT) -> Block:
    """Генезис однаковий у всіх вузлів: усе в ньому фіксоване константами."""
    return Block(0, GENESIS_TS, "0" * 64, merkle_root([]), params.initial_bits, 0, [])


def expected_bits(prev_blocks: list, params: Params) -> int:
    """Яка складність МАЄ бути в наступного блоку. Детермінована функція від ланцюга,
    тому кожен вузол сам перераховує її й не довіряє значенню в чужому блоці.

    Кожні K блоків порівнюємо фактичний час із цільовим. Складність у бітах, тому
    поправка = round(log2(цільовий/фактичний)): блоки вдвічі швидші за ціль → +1 біт.
    Поправка обмежена ±max_adjust_bits (як у Bitcoin обмежено 4×).
    """
    h = len(prev_blocks)
    last = prev_blocks[-1].difficulty
    k = params.adjust_interval
    if h < k or h % k != 0:
        return last
    window = prev_blocks[max(h - k, 1):h]  # генезис (штучний час) у вікно не входить
    intervals = len(window) - 1
    if intervals < 1:
        return last
    actual = max(window[-1].timestamp - window[0].timestamp, 1)
    target = intervals * params.block_time_ms
    delta = round(math.log2(target / actual))
    delta = max(-params.max_adjust_bits, min(params.max_adjust_bits, delta))
    return max(params.min_bits, last + delta)


def validate_block(block: Block, prev_blocks: list, state: ChainState, params: Params) -> None:
    """Повна перевірка одного блоку. Змінює `state` (передавайте копію).

    Порядок: зв'язок із попереднім → час → складність → PoW → корінь Меркла →
    транзакції (підпис, nonce, баланс) → coinbase (не завищена винагорода).
    """
    prev = prev_blocks[-1]
    if block.index != len(prev_blocks):
        raise ValidationError(f"номер блоку {block.index}, очікувався {len(prev_blocks)}")
    if block.prev_hash != prev.hash():
        raise ValidationError("prev_hash не збігається з хешем попереднього блоку (розрив ланцюга)")
    if block.timestamp < prev.timestamp:
        raise ValidationError("мітка часу раніша, ніж у попереднього блоку")
    want = expected_bits(prev_blocks, params)
    if block.difficulty != want:
        raise ValidationError(f"складність {block.difficulty}, а за правилами має бути {want}")
    if not meets_difficulty(block.hash(), block.difficulty):
        raise ValidationError("хеш блоку не відповідає складності (немає Proof of Work)")
    txs = block.transactions
    if block.merkle_root != merkle_root([t.txid() for t in txs]):
        raise ValidationError("корінь Меркла не збігається з транзакціями блоку")
    if not txs or not txs[0].is_coinbase:
        raise ValidationError("першою транзакцією блоку має бути винагорода майнеру")
    if len(txs) - 1 > params.max_block_txs:
        raise ValidationError(f"забагато транзакцій у блоці (ліміт {params.max_block_txs})")

    fees = 0
    for tx in txs[1:]:
        tx.check_signature()  # також відхиляє другу coinbase
        expected_nonce = state.nonces.get(tx.sender, 0)
        if tx.nonce != expected_nonce:
            raise ValidationError(
                f"nonce {tx.nonce} від {tx.sender[:8]}…, очікувався {expected_nonce} "
                "(повторне надсилання або подвійна витрата)"
            )
        if state.balances.get(tx.sender, 0) < tx.amount + tx.fee:
            raise ValidationError(f"{tx.sender[:8]}… витрачає більше, ніж має")
        state.balances[tx.sender] -= tx.amount + tx.fee
        state.balances[tx.recipient] = state.balances.get(tx.recipient, 0) + tx.amount
        state.nonces[tx.sender] = expected_nonce + 1
        state.txids.add(tx.txid())
        fees += tx.fee

    cb = txs[0]
    if cb.fee != 0 or cb.nonce != block.index or cb.pubkey or cb.signature:
        raise ValidationError("некоректна coinbase-транзакція")
    if not isinstance(cb.amount, int) or cb.amount != params.reward + fees:
        raise ValidationError(
            f"винагорода майнера {cb.amount}, а має бути рівно {params.reward + fees} (нагорода + комісії)"
        )
    if not is_address(cb.recipient):
        raise ValidationError("некоректна адреса майнера")
    state.balances[cb.recipient] = state.balances.get(cb.recipient, 0) + cb.amount
    state.txids.add(cb.txid())


def validate_chain(blocks: list, params: Params = DEFAULT) -> ChainState:
    """ПОВНА перевірка ланцюга з нуля. Повертає стан або кидає ValidationError з причиною."""
    if not blocks:
        raise ValidationError("порожній ланцюг")
    if blocks[0].to_dict() != make_genesis(params).to_dict():
        raise ValidationError("генезис-блок відрізняється від еталонного")
    state = ChainState()
    for i in range(1, len(blocks)):
        try:
            validate_block(blocks[i], blocks[:i], state, params)
        except ValidationError as e:
            raise ValidationError(f"блок #{i}: {e}")
    return state


def chain_work(blocks: list) -> int:
    """Сумарна робота ланцюга: Σ 2^difficulty (генезис не рахуємо — він у всіх однаковий)."""
    return sum(b.work() for b in blocks[1:])


class Blockchain:
    def __init__(self, params: Params = DEFAULT):
        self.params = params
        self.blocks: list[Block] = [make_genesis(params)]
        self.state = ChainState()

    # ---- доступ ----
    @property
    def tip(self) -> Block:
        return self.blocks[-1]

    @property
    def height(self) -> int:
        """Кількість блоків = індекс наступного блоку."""
        return len(self.blocks)

    def total_work(self) -> int:
        return chain_work(self.blocks)

    def next_difficulty(self) -> int:
        return expected_bits(self.blocks, self.params)

    def balance(self, address: str) -> int:
        return self.state.balances.get(address, 0)

    def next_nonce(self, address: str) -> int:
        return self.state.nonces.get(address, 0)

    # ---- зміна ----
    def add_block(self, block: Block) -> None:
        new_state = self.state.copy()
        validate_block(block, self.blocks, new_state, self.params)
        self.blocks.append(block)
        self.state = new_state

    def try_replace(self, blocks: list):
        """Перехід на інший ланцюг, якщо він коректний і має СТРОГО більше сумарної роботи.

        Повертає None, якщо не замінено, інакше — список транзакцій зі старого ланцюга,
        яких немає в новому (їх треба повернути в мемпул).
        """
        state = validate_chain(blocks, self.params)  # кидає ValidationError
        if chain_work(blocks) <= self.total_work():
            return None
        new_ids = {tx.txid() for b in blocks for tx in b.transactions}
        dropped = [tx for b in self.blocks for tx in b.transactions
                   if not tx.is_coinbase and tx.txid() not in new_ids]
        self.blocks = list(blocks)
        self.state = state
        return dropped

    # ---- перевірка ----
    def is_valid(self) -> tuple[bool, str]:
        """Перевірка ВСЬОГО ланцюга з нуля (кеш стану не використовується)."""
        try:
            validate_chain(self.blocks, self.params)
            return True, "ланцюг коректний"
        except ValidationError as e:
            return False, str(e)

    def find_tx(self, txid: str):
        for b in self.blocks:
            for i, tx in enumerate(b.transactions):
                if tx.txid() == txid:
                    return b, i
        return None

    # ---- файл ----
    def save(self, path: str) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"blocks": [b.to_dict() for b in self.blocks]}, f)
        os.replace(tmp, path)  # атомарно: файл ніколи не лишається напівзаписаним

    @classmethod
    def load(cls, path: str, params: Params = DEFAULT) -> "Blockchain":
        """Завантажує й ПОВНІСТЮ перевіряє ланцюг; зіпсований файл дає ValidationError."""
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        blocks = [Block.from_dict(b) for b in data["blocks"]]
        chain = cls(params)
        chain.state = validate_chain(blocks, params)
        chain.blocks = blocks
        return chain
