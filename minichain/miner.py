"""Майнінг: складання блоку, coinbase-винагорода, підбір nonce (Proof of Work)."""
from __future__ import annotations

import hashlib
import time

from .block import Block
from .chain import Blockchain
from .crypto import canonical
from .merkle import merkle_root
from .transaction import Transaction


def assemble_block(chain: Blockchain, txs: list, miner: str, timestamp: int | None = None,
                   coinbase_amount: int | None = None) -> Block:
    """Складає (ще не розв'язаний) блок. Перша транзакція — винагорода майнеру:
    фіксована сума + комісії всіх транзакцій блоку. `coinbase_amount` потрібен лише
    тестам/атакам, щоб навмисно завищити винагороду."""
    prev = chain.tip
    index = chain.height
    fees = sum(t.fee for t in txs)
    amount = chain.params.reward + fees if coinbase_amount is None else coinbase_amount
    cb = Transaction.coinbase(miner, amount, index)
    all_txs = [cb] + list(txs)
    ts = int(time.time() * 1000) if timestamp is None else timestamp
    ts = max(ts, prev.timestamp)
    return Block(
        index=index,
        timestamp=ts,
        prev_hash=prev.hash(),
        merkle_root=merkle_root([t.txid() for t in all_txs]),
        difficulty=chain.next_difficulty(),
        nonce=0,
        transactions=all_txs,
    )


def solve(block: Block) -> int:
    """Proof of Work: підбирає nonce, поки SHA-256(заголовок) < 2^(256-bits).
    Повертає кількість спроб.

    Оптимізація: заголовок серіалізується один раз; змінюється тільки число nonce
    всередині канонічного JSON, тож хеш збігається з Block.hash() (є тест).
    """
    block.nonce = 0
    marker = b'"nonce":0'
    raw = canonical(block.header())
    i = raw.index(marker)
    prefix = raw[: i + len(b'"nonce":')]
    suffix = raw[i + len(marker):]
    target = 1 << (256 - block.difficulty)
    sha = hashlib.sha256
    n = 0
    while True:
        digest = sha(prefix + str(n).encode() + suffix).digest()
        if int.from_bytes(digest, "big") < target:
            block.nonce = n
            return n + 1
        n += 1


def mine_block(chain: Blockchain, mempool, miner: str, timestamp: int | None = None) -> Block:
    txs = mempool.select(chain.params.max_block_txs)
    block = assemble_block(chain, txs, miner, timestamp)
    solve(block)
    return block
