"""Демонстрація п'яти атак. Запуск: python attacks.py   (для скріншотів у звіт)"""
import copy
import sys

sys.stdout.reconfigure(encoding="utf-8")
from minichain.block import Block
from minichain.chain import Blockchain
from minichain.crypto import Wallet
from minichain.mempool import Mempool
from minichain.miner import assemble_block, mine_block, solve
from minichain.params import Params, ValidationError
from minichain.transaction import Transaction

P = Params(initial_bits=8, block_time=10, adjust_interval=10)


def mine(chain, pool, miner):
    b = mine_block(chain, pool, miner)
    chain.add_block(b)
    pool.remove_confirmed(b)
    return b


def fresh_world():
    alice, bob, mallory = Wallet.generate(), Wallet.generate(), Wallet.generate()
    chain, pool = Blockchain(P), Mempool()
    mine(chain, pool, alice.address)                       # блок 1: Alice отримує 50
    pool.add(Transaction.create_signed(alice, bob.address, 20, 2, 0), chain)
    mine(chain, pool, bob.address)                         # блок 2: Alice → Bob 20, майнер Bob
    mine(chain, pool, alice.address)                       # блок 3
    mine(chain, pool, alice.address)                       # блок 4
    return alice, bob, mallory, chain, pool


def header(n, title, what):
    print(f"\n{'=' * 78}\nАТАКА {n}: {title}\n  Що робить зловмисник: {what}\n{'-' * 78}")


def verdict(ok, text):
    print(f"  РЕЗУЛЬТАТ: {'ВІДБИТО' if ok else '!!! АТАКА ПРОЙШЛА !!!'} — {text}")


print("Підготовка: ланцюг із 4 блоків (блок 2 містить транзакцію Alice → Bob, 20 монет)")

# 1 ---------------------------------------------------------------------------
alice, bob, mallory, chain, pool = fresh_world()
header(1, "зміна суми в транзакції старого блоку", "у блоці #2 міняє суму 20 → 49 (щоб Bob отримав більше)")
print(f"  до атаки: {chain.is_valid()}")
chain.blocks[2].transactions[1].amount = 49
ok, reason = chain.is_valid()
print(f"  після:    {ok}, {reason}")
verdict(not ok, "перевірка ланцюга виявила підміну")

# 2 ---------------------------------------------------------------------------
alice, bob, mallory, chain, pool = fresh_world()
header(2, "зміна даних із перерахунком хешу цього ж блоку",
       "у блоці #2 підміняє отримувача винагороди (Bob → Mallory), перераховує корінь Меркла\n"
       "    і заново «майнить» блок #2 — сам блок виглядає ідеально")
victim = chain.blocks[2]
old_hash = victim.hash()
victim.transactions[0].recipient = mallory.address
victim.merkle_root = victim.compute_merkle_root()
attempts = solve(victim)
print(f"  блок #2 перемайнено за {attempts} спроб: хеш {old_hash[:12]}… → {victim.hash()[:12]}…")
print(f"  блок #3 досі посилається на {chain.blocks[3].prev_hash[:12]}…")
ok, reason = chain.is_valid()
print(f"  перевірка ланцюга: {ok}, {reason}")
verdict(not ok, "розрив зв'язку з наступним блоком; щоб приховати підміну, довелося б перемайнити ВСІ наступні блоки")

# 3 ---------------------------------------------------------------------------
alice, bob, mallory, chain, pool = fresh_world()
header(3, "транзакція з підробленим підписом", "надсилає «від імені Alice» переказ собі на 30 монет")
forged = Transaction.create_signed(alice, mallory.address, 30, 1, chain.next_nonce(alice.address))
forged.signature = mallory.sign(forged.signing_payload())     # підписав СВОЇМ ключем
for label, tx in (("підпис Mallory під адресою Alice", forged),):
    try:
        pool.add(tx, chain); verdict(False, "прийнято")
    except ValidationError as e:
        print(f"  спроба А ({label}): відхилено — {e}")
own_key = Transaction.create_signed(mallory, mallory.address, 30, 1, 0)
own_key.sender = alice.address                                   # підміна відправника
try:
    pool.add(own_key, chain); verdict(False, "прийнято")
except ValidationError as e:
    print(f"  спроба Б (чужа адреса зі своїм ключем): відхилено — {e}")
verdict(len(pool) == 0, "обидві підробки не потрапили в мемпул")

# 4 ---------------------------------------------------------------------------
alice, bob, mallory, chain, pool = fresh_world()
bal = chain.balance(alice.address)
header(4, "подвійна витрата", f"має {bal} монет і надсилає двічі по {bal}: спершу Bob, потім Mallory")
n = chain.next_nonce(alice.address)
t1 = Transaction.create_signed(alice, bob.address, bal, 0, n)
t2 = Transaction.create_signed(alice, mallory.address, bal, 0, n + 1)
t2_same_nonce = Transaction.create_signed(alice, mallory.address, bal, 0, n)
pool.add(t1, chain); print("  перша транзакція: прийнята в мемпул")
for label, t in (("з наступним nonce", t2), ("з тим самим nonce", t2_same_nonce)):
    try:
        pool.add(t, chain); verdict(False, "прийнято")
    except ValidationError as e:
        print(f"  друга транзакція ({label}): відхилено — {e}")
verdict(len(pool) == 1, "у черзі лише перша")

# 5 ---------------------------------------------------------------------------
alice, bob, mallory, chain, pool = fresh_world()
header(5, "повторне надсилання підтвердженої транзакції (replay)",
       "бере транзакцію Alice → Bob з блоку #2 і надсилає її ще раз")
old_tx = chain.blocks[2].transactions[1]
try:
    pool.add(old_tx, chain); verdict(False, "прийнято")
except ValidationError as e:
    print(f"  мемпул: відхилено — {e}")
evil = assemble_block(chain, [old_tx], mallory.address)       # майнер сам кладе повтор у блок
solve(evil)
try:
    chain.add_block(evil); verdict(False, "блок прийнято")
except ValidationError as e:
    print(f"  блок зі вставленим повтором: відхилено — {e}")
verdict(True, "повтор не проходить ні через мемпул, ні через блок: nonce уже використано")
print()
