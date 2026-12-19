"""Сценарій для захисту: синхронізація 3 вузлів + штучне розгалуження і його розв'язання.
Потрібна запущена мережа:  python run_network.py --fresh   (в іншому терміналі)
Запуск:                    python demo_network.py"""
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
from minichain.crypto import Wallet
from minichain.node import http_json
from minichain.transaction import Transaction

N = ["http://127.0.0.1:5001", "http://127.0.0.1:5002", "http://127.0.0.1:5003"]


def get(n, path):
    return http_json("GET", N[n] + path)[1]


def post(n, path, body=None):
    return http_json("POST", N[n] + path, body or {})


def show(title):
    print(f"\n--- {title}")
    for i in range(3):
        d = get(i, "/info")
        print(f"  вузол {i + 1} (:{5001 + i}): блоків {d['height']:>2}  кінчик {d['tip'][:10]}…  "
              f"робота {d['total_work']:>7}  мемпул {d['mempool']}  {'[ВІД`ЄДНАНИЙ]' if d['offline'] else ''}")


def settle():
    time.sleep(1.5)  # час на розсилку блоків між вузлами


alice, bob, carol = Wallet.generate(), Wallet.generate(), Wallet.generate()
print(f"Alice {alice.address[:10]}…  Bob {bob.address[:10]}…  Carol {carol.address[:10]}…")

print("\n=== 1. Спільна історія: Alice майнить 2 блоки на вузлі 1 ===")
for _ in range(2):
    print(" ", post(0, "/mine", {"miner": alice.address})[1])
settle()
show("після майнінгу на вузлі 1 усі три вузли мають бути однакові")

print("\n=== 2. Транзакція Alice → Bob через вузол 2, блок майнить вузол 3 ===")
tx = Transaction.create_signed(alice, bob.address, 20, 2, get(1, f"/account/{alice.address}")["next_nonce"])
print(" ", post(1, "/tx", tx.to_dict())[1])
settle()
print("  мемпул вузла 3 отримав транзакцію:", get(2, "/info")["mempool"])
print(" ", post(2, "/mine", {"miner": carol.address})[1])
settle()
show("транзакція підтверджена, Bob має 20")
print("  баланс Bob на вузлі 1:", get(0, f"/account/{bob.address}")["balance"])

print("\n=== 3. РОЗГАЛУЖЕННЯ: відключаємо вузол 3 від мережі ===")
post(2, "/offline", {"offline": True})
tx2 = Transaction.create_signed(alice, carol.address, 5, 1, get(2, f"/account/{alice.address}")["next_nonce"])
print("  Alice → Carol (5) лише на відключеному вузлі 3:", post(2, "/tx", tx2.to_dict())[1])
print("  вузол 3 майнить блок із цією транзакцією:", post(2, "/mine", {"miner": carol.address})[1]["index"])
print("  вузли 1-2 майнять ДВА блоки без неї:")
for _ in range(2):
    print("   ", post(0, "/mine", {"miner": alice.address})[1]["index"])
settle()
show("ланцюги розійшлись: вузол 3 на своїй гілці")

print("\n=== 4. Підключаємо вузол 3 назад і синхронізуємо ===")
post(2, "/offline", {"offline": False})
print(" ", post(2, "/sync")[1])
settle()
show("після розв'язання розгалуження — один ланцюг у всіх")
mp = get(2, "/mempool")["transactions"]
print(f"  транзакція з гілки, що програла, повернулась у мемпул вузла 3: {tx2.txid() in [t['txid'] for t in mp]}")

print("\n=== 5. Будь-хто тепер може її підтвердити ===")
print(" ", post(0, "/mine", {"miner": alice.address})[1]["index"])
settle()
show("транзакція підтверджена в новому блоці")
print("  перевірка ланцюга на кожному вузлі:", [get(i, "/validate")["valid"] for i in range(3)])
