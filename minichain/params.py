"""Параметри мережі. Мають бути однаковими на всіх вузлах (інакше генезис різний)."""
from dataclasses import dataclass


class ValidationError(Exception):
    """Будь-яке порушення правил: транзакції, блоку чи ланцюга. Текст — причина відхилення."""


@dataclass(frozen=True)
class Params:
    initial_bits: int = 16        # початкова складність: кількість провідних нульових БІТІВ хешу
    block_time: int = 10          # цільовий середній час блоку, секунди
    adjust_interval: int = 10     # K: кожні K блоків складність перераховується
    reward: int = 50              # фіксована винагорода майнеру
    max_block_txs: int = 100      # ліміт транзакцій у блоці (без coinbase)
    max_adjust_bits: int = 2      # за один перерахунок складність змінюється не більш ніж на ±2 біти
    min_bits: int = 1

    @property
    def block_time_ms(self) -> int:
        return self.block_time * 1000


DEFAULT = Params()
GENESIS_TS = 1_700_000_000_000  # мс; фіксована мітка часу генезис-блоку
