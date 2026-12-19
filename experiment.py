"""Експеримент: залежність часу майнінгу від складності.
   python experiment.py [--runs 15]   → results.csv + mining_time.png"""
import argparse
import csv
import os
import statistics
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from minichain.block import Block
from minichain.merkle import merkle_root
from minichain.miner import solve

ap = argparse.ArgumentParser()
ap.add_argument("--runs", type=int, default=15)
ap.add_argument("--levels", default="4,8,12,16,20")
a = ap.parse_args()
levels = [int(x) for x in a.levels.split(",")]

rows, summary = [], []
for bits in levels:
    times, attempts = [], []
    for r in range(a.runs):
        # кожен запуск — інший блок (випадковий prev_hash), тому випробування незалежні
        blk = Block(1, 1_700_000_000_000 + r, os.urandom(32).hex(), merkle_root([]), bits)
        t0 = time.perf_counter()
        n = solve(blk)
        dt = time.perf_counter() - t0
        times.append(dt); attempts.append(n)
        rows.append((bits, r + 1, n, dt))
    summary.append((bits, statistics.mean(times), statistics.stdev(times), min(times), max(times),
                    statistics.mean(attempts)))
    print(f"складність {bits:>2} біт ({bits / 4:g} hex-нулів): середній час {summary[-1][1]:.5f} с "
          f"± {summary[-1][2]:.5f}, спроб у середньому {summary[-1][5]:,.0f} (теорія 2^{bits} = {2 ** bits:,})",
          flush=True)

with open("results.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["bits", "run", "attempts", "seconds"])
    w.writerows(rows)

# швидкість хешування для теоретичної прямої: усього спроб / увесь час
rate = sum(r[2] for r in rows) / sum(r[3] for r in rows)
print(f"\nсередня швидкість: {rate:,.0f} хешів/с")
print("\nвідношення сусідніх рівнів (4 біти = 1 hex-нуль, теорія ×16):")
for (b1, m1, *_), (b2, m2, *_) in zip(summary, summary[1:]):
    print(f"  {b1} → {b2} біт: ×{m2 / m1:.1f}  (теорія ×{2 ** (b2 - b1)})")

xs = [s[0] for s in summary]
plt.figure(figsize=(7.5, 4.8))
# σ майнінгу ≈ середньому (геометричний розподіл), тому нижній «ус» на лог-шкалі обрізаємо до 90 % середнього
lower = [min(s[2], 0.9 * s[1]) for s in summary]
plt.errorbar(xs, [s[1] for s in summary], yerr=[lower, [s[2] for s in summary]], fmt="o-", capsize=4,
             label=f"виміряно (середнє ± σ, {a.runs} запусків)")
plt.plot(xs, [2 ** b / rate for b in xs], "--", color="gray", label=f"теорія 2^біти / {rate / 1e6:.2f} МГш/с")
plt.yscale("log")
plt.xticks(xs, [f"{b}\n({b // 4} hex)" for b in xs])
plt.xlabel("складність, біти (hex-нулі)")
plt.ylabel("час майнінгу блоку, с (лог. шкала)")
plt.title("Час майнінгу залежить від складності експоненційно")
plt.grid(True, which="both", alpha=0.3)
plt.legend()
plt.tight_layout()
plt.savefig("mining_time.png", dpi=150)
print("збережено results.csv і mining_time.png")
