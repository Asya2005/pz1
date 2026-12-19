"""Знімає екрани: запускає РЕАЛЬНІ команди проєкту й малює їхній вивід як вікно терміналу.
   python tools/make_screens.py   → screens/*.png"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time

sys.stdout.reconfigure(encoding="utf-8")
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "screens")
os.makedirs(OUT, exist_ok=True)
os.chdir(ROOT)
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
FONT = ImageFont.truetype(r"C:\Windows\Fonts\consola.ttf", 21)
BOLD = ImageFont.truetype(r"C:\Windows\Fonts\consolab.ttf", 21)
UI = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 17)
W_CHARS = 98
LH = 28


def wrap(lines):
    out = []
    for ln in lines:
        ln = ln.rstrip("\r\n").replace("\t", "    ")
        if not ln:
            out.append("")
        while ln:
            out.append(ln[:W_CHARS])
            ln = ln[W_CHARS:]
            if ln:
                ln = "  " + ln
    return out


def color(line):
    l = line.lower()
    if "відбито" in l or "відхилено" in l and "результат" in l or line.startswith("OK") or "... ok" in l \
            or "коректний" in l and "не" not in l[:3] or "підтверджена" in l and "не " not in l:
        return (120, 220, 120)
    if "атака пройшла" in l or "fail" in l or "error" in l or "помилка" in l:
        return (240, 100, 100)
    if line.startswith("=") or line.startswith("АТАКА") or line.startswith("---"):
        return (110, 190, 255)
    return (215, 215, 215)


def render(name, command, lines, title="Windows PowerShell"):
    body = wrap([f"PS C:\\minichain> {command}", ""] + lines)
    h = 40 + LH * len(body) + 24
    w = 24 + int(FONT.getlength("M") * W_CHARS) + 24
    img = Image.new("RGB", (w, h), (30, 30, 34))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, 36], fill=(52, 52, 58))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([14 + i * 22, 11, 26 + i * 22, 23], fill=c)
    d.text((100, 7), title, font=UI, fill=(200, 200, 200))
    y = 48
    for i, ln in enumerate(body):
        if i == 0:
            d.text((14, y), ln, font=BOLD, fill=(255, 224, 130))
        else:
            d.text((14, y), ln, font=FONT, fill=color(ln))
        y += LH
    img.save(os.path.join(OUT, name + ".png"))
    print("збережено", name)


def run(args, **kw):
    r = subprocess.run([sys.executable, *args], capture_output=True, text=True, encoding="utf-8", env=ENV,
                       cwd=ROOT, **kw)
    return (r.stdout + r.stderr).splitlines()


# ---------------------------------------------------------------- тести
lines = run(["-m", "unittest", "discover", "-s", "tests", "-v"])
short = []
for ln in lines:
    m = re.match(r"(test_\d+_\w+) \(.*\) \.\.\. (\w+)", ln)
    short.append(f"{m.group(1):<62} {m.group(2)}" if m else ln)
tests_ok = sorted(l for l in short if l.startswith("test_"))
tail = [l for l in short if not l.startswith("test_")]
render("tests", "python -m unittest discover -s tests -v", tests_ok + tail)

# ---------------------------------------------------------------- атаки
lines = run(["attacks.py"])
text = "\n".join(lines)
parts = re.split(r"\n={78}\n", "\n" + text)
prep = parts[0].strip().splitlines()
for i, p in enumerate(parts[1:], 1):
    body = p.splitlines()
    render(f"attack{i}", "python attacks.py", ["=" * 78] + body)

# ---------------------------------------------------------------- мережа
data_dirs = os.path.join(ROOT, "data")
net_log = os.path.join(tempfile.gettempdir(), "net_pz1.log")
logf = open(net_log, "w", encoding="utf-8")
net = subprocess.Popen([sys.executable, "run_network.py", "--fresh", "--data-root", os.path.join(tempfile.gettempdir(), "pz1_nodes")], cwd=ROOT, env=ENV, stdout=logf, stderr=logf)
time.sleep(4)
demo = run(["demo_network.py"])
time.sleep(1)
subprocess.run(["taskkill", "/F", "/T", "/PID", str(net.pid)], capture_output=True)
logf.close()
nodelog = open(net_log, encoding="utf-8").read().splitlines()

sections, cur = [], []
for ln in demo:
    if ln.startswith("=== ") and cur:
        sections.append(cur); cur = []
    cur.append(ln)
sections.append(cur)
sec = {}
for s in sections:
    m = re.match(r"=== (\d)", s[0] if s[0].startswith("===") else "")
    if m:
        sec[int(m.group(1))] = s
sync_lines = [l for l in sections[0]] + sec[1] + sec[2]
render("net_sync", "python demo_network.py   (кроки 1-2: синхронізація трьох вузлів)",
       [l for l in sync_lines if l.strip()])
render("net_fork", "python demo_network.py   (крок 3: штучне розгалуження)", [l for l in sec[3] if l.strip()])
render("net_resolve", "python demo_network.py   (кроки 4-5: розв'язання розгалуження)",
       [l for l in sec[4] + sec[5] if l.strip()])
keep = [l for l in nodelog if any(k in l for k in ("НАМАЙНЕНО", "ВІД'ЄДНАНО", "REORG", "підключено", "отримано блок #4",
                                                    "отримано блок #6", "57f3fc16c1"))]
render("net_logs", "python run_network.py --fresh   (журнал вузлів, фрагмент)", keep[:30])

# ---------------------------------------------------------------- CLI + легкий клієнт
tmp = tempfile.mkdtemp()
env2 = dict(ENV, WALLET_DIR=os.path.join(tmp, "w"))
node = subprocess.Popen([sys.executable, "cli.py", "node", "--port", "5101", "--data", os.path.join(tmp, "d"),
                         "--bits", "12"], cwd=ROOT, env=env2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2)


def cli(*a):
    r = subprocess.run([sys.executable, "cli.py", "--node", "http://127.0.0.1:5101", *a], capture_output=True,
                       text=True, encoding="utf-8", env=env2, cwd=ROOT)
    return (r.stdout + r.stderr).splitlines()


seq = []
def step(cmd, *a, keep=None):
    out = cli(*a)
    seq.append(("python cli.py " + cmd, out if keep is None else keep(out)))
    return out

step("wallet new alice", "wallet", "new", "alice", keep=lambda o: o[:2])
step("wallet new bob", "wallet", "new", "bob", keep=lambda o: o[:2])
step("mine --miner alice", "mine", "--miner", "alice", keep=lambda o: [l for l in o if "status" in l or "attempts" in l])
send = step("send --from alice --to bob --amount 10 --fee 1", "send", "--from", "alice", "--to", "bob", "--amount", "10", "--fee", "1")
step("mempool", "mempool")
step("mine --miner alice", "mine", "--miner", "alice", keep=lambda o: [l for l in o if "status" in l or "attempts" in l])
step("balance bob", "balance", "bob")
step("balance alice", "balance", "alice")
step("chain", "chain")
step("validate", "validate")
txid = json.loads("\n".join(send))["txid"]
step(f"light-verify {txid[:12]}… --bits 12", "light-verify", txid, "--bits", "12")
step("info", "info", keep=lambda o: [l for l in o if any(k in l for k in ("height", "tip", "difficulty", "mempool", "offline"))])
# --- add-peer і sync: другий вузол із довшим ланцюгом
node2 = subprocess.Popen([sys.executable, "cli.py", "node", "--port", "5102", "--data", os.path.join(tmp, "d2"),
                          "--bits", "12"], cwd=ROOT, env=env2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(2)


def cli_on(url, *a):
    r = subprocess.run([sys.executable, "cli.py", "--node", url, *a], capture_output=True, text=True,
                       encoding="utf-8", env=env2, cwd=ROOT)
    return (r.stdout + r.stderr).splitlines()


for _ in range(3):
    cli_on("http://127.0.0.1:5102", "mine", "--miner", "bob")
seq_net = []
for cmd, args, flt in [
    ("info   # вузол :5001 до синхронізації", ("info",), lambda o: [l for l in o if '"height"' in l]),
    ("add-peer http://127.0.0.1:5102", ("add-peer", "http://127.0.0.1:5102"), None),
    ("sync", ("sync",), None),
    ("info   # після синхронізації", ("info",), lambda o: [l for l in o if '"height"' in l or '"tip"' in l]),
    ("validate", ("validate",), None),
]:
    out = cli_on("http://127.0.0.1:5101", *args)
    seq_net.append(f"PS C:\\minichain> python cli.py {cmd}")
    seq_net += (flt(out) if flt else out) + [""]
render("cli_net", "# add-peer і sync: вузол :5001 переходить на ланцюг вузла :5002",
       seq_net[:-1])
subprocess.run(["taskkill", "/F", "/T", "/PID", str(node2.pid)], capture_output=True)
subprocess.run(["taskkill", "/F", "/T", "/PID", str(node.pid)], capture_output=True)
a, b, c = [], [], []
for i, (cmd, out) in enumerate(seq):
    target = a if i < 6 else (b if i < 10 else c)
    target += [f"PS C:\\minichain> {cmd}"] + out + [""]
render("cli_wallet", "# робота з консольним інтерфейсом: гаманці, майнінг, транзакція", a[:-1])
render("cli_chain", "# баланси, ланцюг, повна перевірка", b[:-1])
render("cli_light", "# легкий клієнт: доказ Меркла", c[:-1])

# ---------------------------------------------------------------- експеримент
raw = open(os.path.join(ROOT, "experiment_output.txt"), "rb").read()
txt = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig")
render("experiment", "python experiment.py --runs 40", txt.splitlines())

import shutil
shutil.rmtree(data_dirs, ignore_errors=True)
shutil.rmtree(tmp, ignore_errors=True)
print("готово")



