"""Консольне керування вузлом.  Довідка:  python cli.py -h

  python cli.py node --port 5001 --peers http://127.0.0.1:5002 --data data/n1   # запуск вузла
  python cli.py wallet new alice                                                  # створити гаманець
  python cli.py mine --miner alice                                                # намайнити блок
  python cli.py send --from alice --to bob --amount 10 --fee 1                    # надіслати
  python cli.py balance alice | chain | validate | mempool | info | sync
  python cli.py add-peer http://127.0.0.1:5003 | offline on|off | light-verify <txid>
"""
import argparse
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

from minichain.crypto import Wallet
from minichain.lightclient import LightClient
from minichain.node import Node, http_json
from minichain.params import Params
from minichain.transaction import Transaction, is_address

WALLET_DIR = os.environ.get("WALLET_DIR", "wallets")


def wallet_path(name):
    return os.path.join(WALLET_DIR, f"{name}.json")


def resolve_address(who: str) -> str:
    if is_address(who):
        return who
    return Wallet.load(wallet_path(who)).address


def call(args, method, path, payload=None):
    code, data = http_json(method, args.node.rstrip("/") + path, payload)
    if code != 200:
        print(f"ПОМИЛКА ({code}): {data.get('error', data)}")
        sys.exit(1)
    return data


def main():
    p = argparse.ArgumentParser(description="minichain — керування вузлом")
    p.add_argument("--node", default="http://127.0.0.1:5001", help="адреса вузла (за замовч. :5001)")
    sub = p.add_subparsers(dest="cmd", required=True)

    n = sub.add_parser("node", help="запустити вузол")
    n.add_argument("--port", type=int, required=True)
    n.add_argument("--peers", default="", help="адреси сусідів через кому")
    n.add_argument("--data", required=True, help="каталог для chain.json")
    n.add_argument("--bits", type=int, default=Params.initial_bits, help="початкова складність (біти)")
    n.add_argument("--block-time", type=int, default=Params.block_time)
    n.add_argument("--adjust", type=int, default=Params.adjust_interval, help="K: перерахунок кожні K блоків")

    w = sub.add_parser("wallet", help="гаманці")
    ws = w.add_subparsers(dest="wcmd", required=True)
    wn = ws.add_parser("new"); wn.add_argument("name")
    wl = ws.add_parser("show"); wl.add_argument("name")

    m = sub.add_parser("mine", help="намайнити блок"); m.add_argument("--miner", required=True)
    s = sub.add_parser("send", help="надіслати монети")
    s.add_argument("--from", dest="frm", required=True); s.add_argument("--to", required=True)
    s.add_argument("--amount", type=int, required=True); s.add_argument("--fee", type=int, default=1)
    b = sub.add_parser("balance", help="баланс"); b.add_argument("who")
    c = sub.add_parser("chain", help="показати ланцюг"); c.add_argument("--full", action="store_true")
    sub.add_parser("validate", help="повна перевірка ланцюга")
    sub.add_parser("mempool", help="черга транзакцій")
    sub.add_parser("info", help="стан вузла")
    sub.add_parser("sync", help="синхронізуватись із мережею")
    ap = sub.add_parser("add-peer", help="додати сусіда"); ap.add_argument("url")
    o = sub.add_parser("offline", help="від'єднати/підключити вузол (для демо розгалуження)")
    o.add_argument("state", choices=["on", "off"])
    lv = sub.add_parser("light-verify", help="легкий клієнт: перевірити транзакцію доказом Меркла")
    lv.add_argument("txid")
    lv.add_argument("--bits", type=int, default=Params.initial_bits, help="початкова складність мережі (як у вузлів)")

    a = p.parse_args()

    if a.cmd == "node":
        params = Params(initial_bits=a.bits, block_time=a.block_time, adjust_interval=a.adjust)
        Node(a.port, a.data, params, a.peers.split(",")).serve()
    elif a.cmd == "wallet":
        if a.wcmd == "new":
            os.makedirs(WALLET_DIR, exist_ok=True)
            if os.path.exists(wallet_path(a.name)):
                print("гаманець уже існує"); sys.exit(1)
            wl_ = Wallet.generate(); wl_.save(wallet_path(a.name))
            print(f"гаманець '{a.name}' створено\nадреса: {wl_.address}\n(приватний ключ у {wallet_path(a.name)} — нікому не показуйте)")
        else:
            wl_ = Wallet.load(wallet_path(a.name))
            print(f"адреса: {wl_.address}\nпублічний ключ: {wl_.public_hex}")
    elif a.cmd == "mine":
        r = call(a, "POST", "/mine", {"miner": resolve_address(a.miner)})
        print(json.dumps(r, ensure_ascii=False, indent=2))
    elif a.cmd == "send":
        wallet = Wallet.load(wallet_path(a.frm))
        acc = call(a, "GET", f"/account/{wallet.address}")
        tx = Transaction.create_signed(wallet, resolve_address(a.to), a.amount, a.fee, acc["next_nonce"])
        print(json.dumps(call(a, "POST", "/tx", tx.to_dict()), ensure_ascii=False, indent=2))
    elif a.cmd == "balance":
        r = call(a, "GET", f"/account/{resolve_address(a.who)}")
        print(f"адреса {r['address']}\nбаланс: {r['balance']}   (у черзі виходить: {r['pending_out']}, наступний nonce: {r['next_nonce']})")
    elif a.cmd == "chain":
        data = call(a, "GET", "/chain")
        if a.full:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            print(f"{'#':>3}  {'hash':<14}{'prev':<14}{'bits':>4} {'nonce':>9} {'tx':>3}")
            for blk in data["blocks"]:
                print(f"{blk['index']:>3}  {blk['hash'][:12]}…  {blk['prev_hash'][:12]}…  {blk['difficulty']:>3} "
                      f"{blk['nonce']:>9} {len(blk['transactions']):>3}")
            print(f"сумарна робота: {data['total_work']}")
    elif a.cmd == "validate":
        r = call(a, "GET", "/validate")
        print(("КОРЕКТНИЙ: " if r["valid"] else "НЕКОРЕКТНИЙ: ") + r["reason"] + f" (блоків: {r['blocks']})")
    elif a.cmd == "mempool":
        r = call(a, "GET", "/mempool")
        for t in r["transactions"]:
            print(f"{t['txid'][:10]}…  {t['sender'][:8]}… → {t['recipient'][:8]}…  сума {t['amount']} комісія {t['fee']} nonce {t['nonce']}")
        print(f"у черзі: {len(r['transactions'])}")
    elif a.cmd == "info":
        print(json.dumps(call(a, "GET", "/info"), ensure_ascii=False, indent=2))
    elif a.cmd == "sync":
        print(json.dumps(call(a, "POST", "/sync"), ensure_ascii=False, indent=2))
    elif a.cmd == "add-peer":
        print(json.dumps(call(a, "POST", "/peers", {"url": a.url}), ensure_ascii=False, indent=2))
    elif a.cmd == "offline":
        print(json.dumps(call(a, "POST", "/offline", {"offline": a.state == "on"}), ensure_ascii=False))
    elif a.cmd == "light-verify":
        lc = LightClient(a.node, Params(initial_bits=a.bits))
        print(f"заголовків завантажено й перевірено: {lc.sync_headers()}")
        ok, idx = lc.verify_tx(a.txid)
        print(f"транзакція {'ПІДТВЕРДЖЕНА доказом Меркла в блоці #' + str(idx) if ok else 'НЕ підтверджена'}")


if __name__ == "__main__":
    main()
