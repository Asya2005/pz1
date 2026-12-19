"""Вузол мережі: ланцюг + мемпул + сусіди + REST API (лише стандартна бібліотека).

Правила узгодження:
  * новий блок, що продовжує наш кінчик, — приймаємо й розсилаємо далі;
  * блок «з іншої гілки» — тягнемо ланцюги сусідів і переходимо на коректний ланцюг
    із СТРОГО більшою сумарною роботою (при рівності лишаємось на своєму);
  * транзакції з блоків, що програли, повертаються в мемпул і розсилаються знову.
"""
from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .block import Block
from .chain import Blockchain, chain_work, validate_chain
from .mempool import Mempool
from .merkle import merkle_proof
from .miner import assemble_block, solve
from .params import DEFAULT, Params, ValidationError
from .transaction import Transaction, is_address


def http_json(method: str, url: str, payload=None, timeout: float = 30.0):
    """Мінімальний HTTP-клієнт. Повертає (status, json). Помилку HTTP повертає як статус."""
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


class Offline(Exception):
    pass


class Node:
    def __init__(self, port: int, data_dir: str, params: Params = DEFAULT, peers=(), host: str = "127.0.0.1"):
        self.port, self.host, self.params = port, host, params
        self.url = f"http://{host}:{port}"
        self.lock = threading.RLock()
        self.mempool = Mempool()
        self.peers: set[str] = set(p.rstrip("/") for p in peers if p)
        self.offline = False  # «від'єднаний від мережі»: не розсилає й не приймає розсилку (для демо розгалуження)
        self.chain_path = os.path.join(data_dir, "chain.json")
        self.chain = Blockchain(params)
        if os.path.exists(self.chain_path):
            try:
                self.chain = Blockchain.load(self.chain_path, params)
                self.log(f"ланцюг відновлено з файлу: {self.chain.height} блоків")
            except (ValidationError, ValueError, KeyError) as e:
                self.log(f"УВАГА: файл ланцюга пошкоджений ({e}); стартуємо з генезису")

    def log(self, msg: str) -> None:
        print(f"[вузол :{self.port}] {msg}", flush=True)

    # ---------- розсилка ----------
    def _broadcast(self, path: str, payload: dict) -> None:
        if self.offline:
            return
        for peer in list(self.peers):
            threading.Thread(target=self._post_quiet, args=(peer + path, payload), daemon=True).start()

    @staticmethod
    def _post_quiet(url, payload):
        try:
            http_json("POST", url, payload, timeout=10)
        except Exception:
            pass

    def _persist(self) -> None:
        self.chain.save(self.chain_path)

    # ---------- операції ----------
    def info(self) -> dict:
        with self.lock:
            return {
                "port": self.port, "height": self.chain.height, "tip": self.chain.tip.hash(),
                "difficulty_bits": self.chain.tip.difficulty, "next_difficulty_bits": self.chain.next_difficulty(),
                "total_work": self.chain.total_work(), "mempool": len(self.mempool),
                "peers": sorted(self.peers), "offline": self.offline,
            }

    def submit_tx(self, d: dict, relay: bool = True) -> dict:
        tx = Transaction.from_dict(d)
        with self.lock:
            self.mempool.add(tx, self.chain)  # кидає ValidationError з причиною
        if relay:
            self._broadcast("/gossip/tx", d)
        self.log(f"транзакцію {tx.txid()[:10]} прийнято в мемпул")
        return {"status": "accepted", "txid": tx.txid()}

    def receive_block(self, d: dict) -> dict:
        block = Block.from_dict(d)
        with self.lock:
            h = block.hash()
            if block.index < self.chain.height and self.chain.blocks[block.index].hash() == h:
                return {"status": "known"}
            if block.index == self.chain.height and block.prev_hash == self.chain.tip.hash():
                self.chain.add_block(block)  # кидає ValidationError
                self.mempool.remove_confirmed(block)
                self._persist()
                accepted = True
            else:
                accepted = False
        if accepted:
            self.log(f"отримано блок #{block.index} {h[:10]}")
            self._broadcast("/gossip/block", d)
            return {"status": "accepted"}
        # блок не стикується з нашим кінчиком: можливо, ми відстали або це інша гілка
        res = self.sync()
        return {"status": "synced" if res["replaced"] else "ignored", **res}

    def mine(self, miner: str) -> dict:
        if not is_address(miner):
            raise ValidationError("некоректна адреса майнера")
        with self.lock:
            txs = self.mempool.select(self.params.max_block_txs)
            block = assemble_block(self.chain, txs, miner)
        attempts = solve(block)  # довга операція — поза блокуванням
        with self.lock:
            if block.prev_hash != self.chain.tip.hash():
                return {"status": "stale", "note": "поки майнили, кінчик ланцюга змінився"}
            self.chain.add_block(block)
            self.mempool.remove_confirmed(block)
            self._persist()
        self.log(f"НАМАЙНЕНО блок #{block.index} {block.hash()[:10]} ({attempts} спроб, {len(txs)} тр.)")
        self._broadcast("/gossip/block", block.to_dict())
        return {"status": "mined", "index": block.index, "hash": block.hash(), "attempts": attempts,
                "transactions": len(txs)}

    def sync(self) -> dict:
        """Забирає ланцюги сусідів, обирає коректний із найбільшою сумарною роботою."""
        if self.offline:
            raise Offline("вузол від'єднано від мережі")
        best, best_work = None, 0
        for peer in list(self.peers):
            try:
                code, data = http_json("GET", peer + "/chain", timeout=15)
                if code != 200:
                    continue
                blocks = [Block.from_dict(b) for b in data["blocks"]]
                validate_chain(blocks, self.params)       # ніколи не довіряємо сусіду
            except Exception as e:
                self.log(f"ланцюг від {peer} відхилено: {e}")
                continue
            w = chain_work(blocks)
            if w > best_work:
                best, best_work = blocks, w
        result = {"replaced": False, "returned_to_mempool": 0}
        if best is None:
            result["height"] = self.chain.height
            return result
        returned = []
        with self.lock:
            old_height = self.chain.height
            dropped = self.chain.try_replace(best)
            if dropped is not None:
                returned = self.mempool.rebuild(self.chain, dropped)
                self._persist()
                result.update(replaced=True, old_height=old_height, dropped_txs=len(dropped),
                              returned_to_mempool=len(returned))
                self.log(f"REORG: перейшли на ланцюг із більшою роботою ({old_height} → {self.chain.height} блоків); "
                         f"повернуто в мемпул: {len(returned)}")
            result["height"] = self.chain.height
        for tx in returned:
            self._broadcast("/gossip/tx", tx.to_dict())
        return result

    def add_peer(self, url: str, reciprocal: bool = True) -> dict:
        url = url.rstrip("/")
        if not url.startswith("http") or url == self.url:
            raise ValidationError("некоректна адреса сусіда")
        self.peers.add(url)
        if reciprocal:
            self._post_quiet(url + "/peers", {"url": self.url, "reciprocal": False})
        return {"peers": sorted(self.peers)}

    # ---------- маршрутизація ----------
    def handle(self, method: str, parts: list, body):
        head = parts[0] if parts else "info"
        if method == "GET":
            if head == "info":
                return 200, self.info()
            if head == "chain":
                with self.lock:
                    return 200, {"blocks": [b.to_dict() for b in self.chain.blocks],
                                 "total_work": self.chain.total_work()}
            if head == "headers":
                with self.lock:
                    return 200, {"headers": [{**b.header(), "hash": b.hash()} for b in self.chain.blocks]}
            if head == "account" and len(parts) == 2:
                with self.lock:
                    addr = parts[1]
                    pending = [t for t in self.mempool.txs.values() if t.sender == addr]
                    return 200, {"address": addr, "balance": self.chain.balance(addr),
                                 "next_nonce": self.chain.next_nonce(addr) + len(pending),
                                 "pending_out": sum(t.amount + t.fee for t in pending)}
            if head == "mempool":
                with self.lock:
                    return 200, {"transactions": [dict(t.to_dict(), txid=t.txid()) for t in self.mempool.txs.values()]}
            if head == "validate":
                with self.lock:
                    ok, reason = self.chain.is_valid()
                return 200, {"valid": ok, "reason": reason, "blocks": self.chain.height}
            if head == "proof" and len(parts) == 2:
                with self.lock:
                    found = self.chain.find_tx(parts[1])
                    if not found:
                        return 404, {"error": "транзакцію не знайдено в ланцюгу"}
                    block, idx = found
                    proof = merkle_proof([t.txid() for t in block.transactions], idx)
                    return 200, {"txid": parts[1], "block_index": block.index, "proof": proof}
            return 404, {"error": "невідомий маршрут"}
        if method == "POST":
            body = body or {}
            if head == "tx":
                return 200, self.submit_tx(body)
            if head == "gossip" and len(parts) == 2:
                if self.offline:
                    raise Offline("вузол від'єднано від мережі")
                if parts[1] == "tx":
                    return 200, self.submit_tx(body)
                if parts[1] == "block":
                    return 200, self.receive_block(body)
            if head == "mine":
                return 200, self.mine(body.get("miner", ""))
            if head == "sync":
                return 200, self.sync()
            if head == "peers":
                return 200, self.add_peer(body.get("url", ""), body.get("reciprocal", True))
            if head == "offline":
                self.offline = bool(body.get("offline", True))
                self.log("ВІД'ЄДНАНО від мережі" if self.offline else "підключено до мережі")
                return 200, {"offline": self.offline}
            return 404, {"error": "невідомий маршрут"}
        return 405, {"error": "метод не підтримується"}

    # ---------- HTTP ----------
    def serve(self) -> None:
        node = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # без шуму в консолі
                pass

            def _reply(self, code, obj):
                raw = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _run(self, method):
                parts = [p for p in urlparse(self.path).path.split("/") if p]
                try:
                    body = None
                    if method == "POST":
                        n = int(self.headers.get("Content-Length") or 0)
                        body = json.loads(self.rfile.read(n) or b"{}")
                    code, obj = node.handle(method, parts, body)
                except ValidationError as e:
                    code, obj = 400, {"error": str(e)}
                except Offline as e:
                    code, obj = 503, {"error": str(e)}
                except (ValueError, KeyError, TypeError) as e:
                    code, obj = 400, {"error": f"некоректний запит: {e}"}
                except Exception as e:  # не валимо вузол через один поганий запит
                    code, obj = 500, {"error": repr(e)}
                self._reply(code, obj)

            def do_GET(self):
                self._run("GET")

            def do_POST(self):
                self._run("POST")

        srv = ThreadingHTTPServer((self.host, self.port), Handler)
        self.log(f"слухаю {self.url}; сусіди: {sorted(self.peers) or '—'}; блоків: {self.chain.height}")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
