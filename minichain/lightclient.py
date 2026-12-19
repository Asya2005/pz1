"""Легкий клієнт (додаткове завдання): зберігає лише заголовки й перевіряє входження
транзакції в блок через доказ Меркла, не завантажуючи самих блоків."""
from __future__ import annotations

from .block import Block, meets_difficulty
from .chain import expected_bits, make_genesis
from .merkle import verify_proof
from .node import http_json
from .params import DEFAULT, Params, ValidationError


class LightClient:
    def __init__(self, node_url: str, params: Params = DEFAULT):
        self.url = node_url.rstrip("/")
        self.params = params
        self.headers: list[Block] = []  # Block без транзакцій = лише заголовок

    def sync_headers(self) -> int:
        """Завантажує заголовки й САМ перевіряє: генезис, зв'язок prev_hash, складність за
        розкладом і Proof of Work кожного заголовка. Серверу не довіряємо."""
        code, data = http_json("GET", self.url + "/headers")
        if code != 200:
            raise ValidationError("вузол не віддав заголовки")
        hs = [Block.from_dict({**h, "transactions": []}) for h in data["headers"]]
        if hs[0].hash() != make_genesis(self.params).hash():
            raise ValidationError("невірний генезис")
        for i in range(1, len(hs)):
            h = hs[i]
            if h.prev_hash != hs[i - 1].hash():
                raise ValidationError(f"заголовок #{i}: розрив ланцюга")
            if h.difficulty != expected_bits(hs[:i], self.params):
                raise ValidationError(f"заголовок #{i}: неправильна складність")
            if not meets_difficulty(h.hash(), h.difficulty):
                raise ValidationError(f"заголовок #{i}: немає Proof of Work")
        self.headers = hs
        return len(hs)

    def verify_tx(self, txid: str) -> tuple[bool, int]:
        """Просить у вузла доказ Меркла й звіряє з коренем у НАШОМУ заголовку."""
        code, data = http_json("GET", f"{self.url}/proof/{txid}")
        if code != 200:
            return False, -1
        idx = data["block_index"]
        if not 0 <= idx < len(self.headers):
            return False, idx
        proof = [(h, bool(r)) for h, r in data["proof"]]
        return verify_proof(txid, proof, self.headers[idx].merkle_root), idx
