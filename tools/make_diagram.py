"""Схема модулів → screens/modules.png"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

fig, ax = plt.subplots(figsize=(10, 6.6))
ax.set_xlim(0, 100); ax.set_ylim(0, 66); ax.axis("off")


def box(x, y, w, h, title, sub="", fc="#e8f0fe"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.3,rounding_size=1.2", fc=fc, ec="#333", lw=1.2))
    ax.text(x + w / 2, y + h - 3.2, title, ha="center", va="center", fontsize=10.5, fontweight="bold")
    if sub:
        ax.text(x + w / 2, y + h / 2 - 1.8, sub, ha="center", va="center", fontsize=8.5, color="#222", linespacing=1.35)


def arrow(x1, y1, x2, y2):
    ax.annotate("", xy=(x2, y2), xytext=(x1, y1), arrowprops=dict(arrowstyle="->", color="#555", lw=1.3))


box(2, 54, 46, 10, "cli.py / run_network.py", "консольний інтерфейс, запуск мережі", "#fff3cd")
box(52, 54, 46, 10, "node.py (REST-вузол)", "розсилка, синхронізація, reorg", "#fff3cd")
box(2, 36, 22, 13, "mempool.py", "черга: підпис,\nдублікат, nonce,\nбаланс", "#d4edda")
box(27, 36, 22, 13, "miner.py", "coinbase,\nProof of Work", "#d4edda")
box(52, 36, 22, 13, "chain.py", "правила блоку,\nперевірка ланцюга,\nскладність, файл", "#d4edda")
box(77, 36, 21, 13, "lightclient.py", "заголовки +\nдоказ Меркла", "#d4edda")
box(2, 17, 30, 13, "transaction.py", "Transaction:\nпідпис, txid, перевірка", "#fde2e2")
box(35, 17, 30, 13, "block.py", "Block: заголовок,\nхеш SHA-256", "#fde2e2")
box(68, 17, 30, 13, "merkle.py", "корінь Меркла,\nдоказ входження", "#fde2e2")
box(2, 2, 46, 10, "crypto.py", "SHA-256, canonical JSON, Ed25519, адреса", "#e2e3f5")
box(52, 2, 46, 10, "params.py", "Params, ValidationError, GENESIS_TS", "#e2e3f5")
arrow(48.5, 59, 51.5, 59)
ax.plot([13, 87], [51.5, 51.5], color="#555", lw=1.3)
ax.plot([75, 75], [54, 51.5], color="#555", lw=1.3)
for x in (13, 38, 63, 87):
    arrow(x, 51.5, x, 49.5)
for x in (13, 38, 63):
    arrow(x, 36, x, 30.5)
arrow(87, 36, 85, 30.5)
arrow(17, 17, 17, 12.5); arrow(50, 17, 40, 12.5); arrow(83, 17, 75, 12.5)
plt.tight_layout()
os.makedirs("screens", exist_ok=True)
plt.savefig("screens/modules.png", dpi=150)
