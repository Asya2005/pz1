"""Мемпул — черга непідтверджених транзакцій з чотирма перевірками."""
from __future__ import annotations

from .params import ValidationError
from .transaction import Transaction


class Mempool:
    def __init__(self):
        self.txs: dict[str, Transaction] = {}

    def __len__(self):
        return len(self.txs)

    def _pending_of(self, sender: str) -> list:
        return [t for t in self.txs.values() if t.sender == sender]

    def add(self, tx: Transaction, chain) -> None:
        """Приймає транзакцію або кидає ValidationError з причиною відхилення.

        1. підпис (і формат)  2. дублікат  3. nonce  4. баланс з урахуванням черги.
        """
        # 1. підпис
        tx.check_signature()

        # 2. дублікат: така сама транзакція вже в черзі або підтверджена
        tid = tx.txid()
        if tid in self.txs:
            raise ValidationError("дублікат: ця транзакція вже є в черзі")
        if tid in chain.state.txids:
            raise ValidationError(
                f"дублікат: транзакцію вже підтверджено, nonce {tx.nonce} використано (replay)"
            )

        # 3. nonce: має йти строго по порядку з урахуванням того, що вже чекає в черзі
        pending = self._pending_of(tx.sender)
        expected = chain.next_nonce(tx.sender) + len(pending)
        if tx.nonce < expected:
            raise ValidationError(
                f"nonce {tx.nonce} уже використано або зайнято чергою (очікується {expected}): "
                "повторне надсилання / подвійна витрата"
            )
        if tx.nonce > expected:
            raise ValidationError(f"пропущено nonce: очікується {expected}, отримано {tx.nonce}")

        # 4. баланс мінус усе, що відправник уже «пообіцяв» у черзі
        committed = sum(t.amount + t.fee for t in pending)
        spendable = chain.balance(tx.sender) - committed
        if tx.amount + tx.fee > spendable:
            raise ValidationError(
                f"недостатньо коштів: потрібно {tx.amount + tx.fee}, доступно {spendable} "
                f"(баланс {chain.balance(tx.sender)}, у черзі вже {committed})"
            )
        self.txs[tid] = tx

    def select(self, limit: int) -> list:
        """Обирає до `limit` транзакцій: найбільша комісія першою, але з урахуванням
        порядку nonce кожного відправника (nonce 1 не може потрапити в блок раніше за nonce 0)."""
        queues: dict[str, list] = {}
        for t in self.txs.values():
            queues.setdefault(t.sender, []).append(t)
        for q in queues.values():
            q.sort(key=lambda t: t.nonce)
        chosen = []
        while len(chosen) < limit:
            heads = [q[0] for q in queues.values() if q]
            if not heads:
                break
            best = max(heads, key=lambda t: (t.fee, -t.nonce, t.txid()))
            queues[best.sender].pop(0)
            chosen.append(best)
        return chosen

    def remove_confirmed(self, block) -> None:
        for tx in block.transactions:
            self.txs.pop(tx.txid(), None)

    def rebuild(self, chain, extra: list = ()) -> list:
        """Після зміни ланцюга (reorg): заново перевіряє всі транзакції проти нового стану.

        `extra` — транзакції з блоків, що програли. Ті, що вже є в новому ланцюгу чи стали
        недійсними, відпадають; решта повертається в чергу. Повертає список повернених.
        """
        candidates = list(self.txs.values()) + list(extra)
        self.txs.clear()
        candidates.sort(key=lambda t: (t.sender, t.nonce))
        readded = []
        for tx in candidates:
            try:
                self.add(tx, chain)
                readded.append(tx)
            except ValidationError:
                pass
        return readded
