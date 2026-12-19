"""Запускає N вузлів (за замовч. 3) як окремі процеси на портах 5001, 5002, ...
   python run_network.py            # 3 вузли, дані зберігаються в data/
   python run_network.py --fresh    # почати з чистого генезису
Зупинка: Ctrl+C."""
import argparse
import os
import shutil
import subprocess
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")

ap = argparse.ArgumentParser()
ap.add_argument("--nodes", type=int, default=3)
ap.add_argument("--base-port", type=int, default=5001)
ap.add_argument("--bits", type=int, default=16)
ap.add_argument("--fresh", action="store_true")
ap.add_argument("--data-root", default=None, help="каталог для даних вузлів (за замовч. ./data)")
a = ap.parse_args()

here = os.path.dirname(os.path.abspath(__file__))
ports = [a.base_port + i for i in range(a.nodes)]
procs = []
for port in ports:
    data = os.path.join(a.data_root or os.path.join(here, "data"), f"node{port}")
    if a.fresh and os.path.isdir(data):
        shutil.rmtree(data, ignore_errors=True)
    peers = ",".join(f"http://127.0.0.1:{q}" for q in ports if q != port)
    procs.append(subprocess.Popen(
        [sys.executable, os.path.join(here, "cli.py"), "node", "--port", str(port),
         "--peers", peers, "--data", data, "--bits", str(a.bits)], cwd=here))
time.sleep(1.0)
print(f"\nМережа з {a.nodes} вузлів запущена: " + ", ".join(f"http://127.0.0.1:{p}" for p in ports))
print("Керування: python cli.py --node http://127.0.0.1:5001 info   |   Ctrl+C — зупинити всі вузли\n")
try:
    while all(p.poll() is None for p in procs):
        time.sleep(0.5)
except KeyboardInterrupt:
    pass
finally:
    for p in procs:
        p.terminate()

