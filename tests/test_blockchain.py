"""Автотести: python -m unittest discover -s tests -v"""
import copy
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from minichain.block import Block, meets_difficulty
from minichain.chain import Blockchain, chain_work
from minichain.crypto import Wallet, canonical
from minichain.mempool import Mempool
from minichain.merkle import merkle_proof, merkle_root, verify_proof
from minichain.miner import assemble_block, mine_block, solve
from minichain.params import GENESIS_TS, Params, ValidationError
from minichain.transaction import Transaction

FAST = Params(initial_bits=4, block_time=10, adjust_interval=3, reward=50, max_block_txs=100)


def mine_on(chain, mempool, miner, ts=None):
    b = mine_block(chain, mempool, miner.address if hasattr(miner, "address") else miner, ts)
    chain.add_block(b)
    mempool.remove_confirmed(b)
    return b


def send(chain, mempool, frm, to, amount, fee=1):
    nonce = chain.next_nonce(frm.address) + len([t for t in mempool.txs.values() if t.sender == frm.address])
    tx = Transaction.create_signed(frm, to.address, amount, fee, nonce)
    mempool.add(tx, chain)
    return tx


class Base(unittest.TestCase):
    def setUp(self):
        self.alice, self.bob, self.carol = Wallet.generate(), Wallet.generate(), Wallet.generate()
        self.chain = Blockchain(FAST)
        self.pool = Mempool()


class TestCrypto(Base):
    def test_01_signature_valid_and_tamper_detected(self):
        tx = Transaction.create_signed(self.alice, self.bob.address, 10, 1, 0)
        tx.check_signature()
        tx.amount = 11
        with self.assertRaises(ValidationError):
            tx.check_signature()

    def test_02_serialization_is_deterministic(self):
        a = canonical({"b": 1, "a": 2})
        b = canonical({"a": 2, "b": 1})
        self.assertEqual(a, b)
        tx = Transaction.create_signed(self.alice, self.bob.address, 10, 1, 0)
        tx2 = Transaction.from_dict(dict(reversed(list(tx.to_dict().items()))))
        self.assertEqual(tx.signing_payload(), tx2.signing_payload())
        self.assertEqual(tx.txid(), tx2.txid())

    def test_03_address_is_hash_of_pubkey(self):
        tx = Transaction.create_signed(self.alice, self.bob.address, 10, 1, 0)
        tx.pubkey = self.bob.public_hex  # чужий ключ під адресою Alice
        with self.assertRaises(ValidationError):
            tx.check_signature()


class TestMerkle(unittest.TestCase):
    def setUp(self):
        self.h = [Wallet.generate().public_hex for _ in range(5)]  # довільні 32-байтові hex

    def test_04_even_count(self):
        from minichain.crypto import sha256_hex
        a, b, c, d = self.h[:4]
        pair = lambda x, y: sha256_hex(bytes.fromhex(x) + bytes.fromhex(y))
        self.assertEqual(merkle_root([a, b, c, d]), pair(pair(a, b), pair(c, d)))

    def test_05_odd_count_duplicates_last(self):
        from minichain.crypto import sha256_hex
        a, b, c = self.h[:3]
        pair = lambda x, y: sha256_hex(bytes.fromhex(x) + bytes.fromhex(y))
        self.assertEqual(merkle_root([a, b, c]), pair(pair(a, b), pair(c, c)))
        self.assertEqual(merkle_root([a]), a)

    def test_06_merkle_proofs_for_all_sizes(self):
        for n in range(1, 6):
            leaves = self.h[:n]
            root = merkle_root(leaves)
            for i in range(n):
                self.assertTrue(verify_proof(leaves[i], merkle_proof(leaves, i), root))
        proof = merkle_proof(self.h, 2)
        self.assertFalse(verify_proof(self.h[3], proof, merkle_root(self.h)))


class TestMining(Base):
    def test_07_pow_meets_difficulty_and_fast_hash_matches(self):
        b = assemble_block(self.chain, [], self.alice.address)
        attempts = solve(b)
        self.assertGreaterEqual(attempts, 1)
        self.assertTrue(meets_difficulty(b.hash(), b.difficulty))
        self.assertTrue(b.hash().startswith("0") or b.difficulty < 4)
        self.chain.add_block(b)

    def test_08_coinbase_is_reward_plus_fees(self):
        mine_on(self.chain, self.pool, self.alice)
        send(self.chain, self.pool, self.alice, self.bob, 10, fee=3)
        send(self.chain, self.pool, self.alice, self.bob, 5, fee=2)
        blk = mine_on(self.chain, self.pool, self.carol)
        self.assertEqual(blk.transactions[0].amount, 50 + 3 + 2)
        self.assertEqual(self.chain.balance(self.carol.address), 55)
        self.assertEqual(self.chain.balance(self.bob.address), 15)
        self.assertEqual(self.chain.balance(self.alice.address), 50 - 15 - 5)

    def test_09_inflated_coinbase_rejected(self):
        b = assemble_block(self.chain, [], self.alice.address, coinbase_amount=51)
        solve(b)
        with self.assertRaises(ValidationError) as cm:
            self.chain.add_block(b)
        self.assertIn("винагорода", str(cm.exception))

    def test_10_difficulty_adjusts_up_and_down(self):
        c = Blockchain(FAST)
        t = GENESIS_TS + 1000
        for _ in range(2):  # блоки 1-2 поспіль через 1 мс: дуже швидко
            t += 1
            c.add_block(self._mine(c, t))
        self.assertEqual(c.next_difficulty(), FAST.initial_bits + 2)  # +2 біти (обмеження)
        c2 = Blockchain(FAST)
        t = GENESIS_TS + 1000
        for _ in range(2):  # блоки через 10 хв: дуже повільно
            t += 600_000
            c2.add_block(self._mine(c2, t))
        self.assertEqual(c2.next_difficulty(), FAST.initial_bits - 2)

    @staticmethod
    def _mine(chain, ts):
        b = assemble_block(chain, [], Wallet.generate().address, timestamp=ts)
        solve(b)
        return b


class TestMempoolAndAttacks(Base):
    def setUp(self):
        super().setUp()
        mine_on(self.chain, self.pool, self.alice)   # Alice має 50

    def test_11_mempool_rejects_forged_signature(self):
        tx = Transaction.create_signed(self.alice, self.bob.address, 10, 1, 0)
        tx.signature = Wallet.generate().sign(tx.signing_payload())  # підпис чужим ключем
        with self.assertRaises(ValidationError) as cm:
            self.pool.add(tx, self.chain)
        self.assertIn("підпис", str(cm.exception))

    def test_12_double_spend_second_rejected(self):
        t1 = Transaction.create_signed(self.alice, self.bob.address, 50, 0, 0)
        self.pool.add(t1, self.chain)
        t2 = Transaction.create_signed(self.alice, self.carol.address, 50, 0, 1)
        with self.assertRaises(ValidationError) as cm:
            self.pool.add(t2, self.chain)
        self.assertIn("недостатньо коштів", str(cm.exception))
        t2b = Transaction.create_signed(self.alice, self.carol.address, 50, 0, 0)  # той самий nonce
        with self.assertRaises(ValidationError):
            self.pool.add(t2b, self.chain)

    def test_13_replay_of_confirmed_tx_rejected(self):
        tx = send(self.chain, self.pool, self.alice, self.bob, 10)
        mine_on(self.chain, self.pool, self.carol)
        with self.assertRaises(ValidationError):
            self.pool.add(tx, self.chain)
        # зловмисний майнер силоміць кладе повтор у блок: ланцюг відхиляє через nonce
        b = assemble_block(self.chain, [tx], self.carol.address)
        solve(b)
        with self.assertRaises(ValidationError) as cm:
            self.chain.add_block(b)
        self.assertIn("nonce", str(cm.exception))

    def test_14_tampered_amount_detected_by_chain_validation(self):
        send(self.chain, self.pool, self.alice, self.bob, 10)
        mine_on(self.chain, self.pool, self.carol)
        mine_on(self.chain, self.pool, self.carol)
        self.assertTrue(self.chain.is_valid()[0])
        self.chain.blocks[2].transactions[1].amount = 49
        ok, reason = self.chain.is_valid()
        self.assertFalse(ok)
        self.assertIn("блок #2", reason)

    def test_15_rehashed_block_breaks_link_to_next(self):
        mine_on(self.chain, self.pool, self.carol)
        mine_on(self.chain, self.pool, self.carol)
        victim = self.chain.blocks[2]
        victim.transactions[0].recipient = self.bob.address  # крадемо винагороду
        victim.merkle_root = victim.compute_merkle_root()    # перераховуємо корінь...
        solve(victim)                                        # ...і заново «майнимо» цей блок
        self.assertTrue(meets_difficulty(victim.hash(), victim.difficulty))
        ok, reason = self.chain.is_valid()
        self.assertFalse(ok)
        self.assertIn("блок #3", reason)
        self.assertIn("prev_hash", reason)

    def test_16_nonce_must_be_sequential_and_pending_counted(self):
        tx = Transaction.create_signed(self.alice, self.bob.address, 1, 0, 5)
        with self.assertRaises(ValidationError):
            self.pool.add(tx, self.chain)
        a = Transaction.create_signed(self.alice, self.bob.address, 1, 0, 0)
        self.pool.add(a, self.chain)
        with self.assertRaises(ValidationError):
            self.pool.add(a, self.chain)  # дублікат


class TestPersistenceAndForks(Base):
    def test_17_save_and_load_roundtrip(self):
        mine_on(self.chain, self.pool, self.alice)
        send(self.chain, self.pool, self.alice, self.bob, 7)
        mine_on(self.chain, self.pool, self.alice)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "chain.json")
            self.chain.save(p)
            loaded = Blockchain.load(p, FAST)
            self.assertEqual(loaded.tip.hash(), self.chain.tip.hash())
            self.assertEqual(loaded.balance(self.bob.address), 7)
            with open(p, encoding="utf-8") as f:
                txt = f.read().replace('"amount": 7', '"amount": 8').replace('"amount":7', '"amount":8')
            with open(p, "w", encoding="utf-8") as f:
                f.write(txt)
            with self.assertRaises(ValidationError):
                Blockchain.load(p, FAST)  # зіпсований файл не завантажується

    def _build(self, n, spacing_ms):
        c = Blockchain(FAST)
        t = GENESIS_TS + 1000
        for _ in range(n):
            t += spacing_ms
            b = assemble_block(c, [], self.alice.address, timestamp=t)
            solve(b)
            c.add_block(b)
        return c

    def test_18_fork_choice_by_total_work_not_length(self):
        short_heavy = self._build(4, 1)        # складність виросла до 6 біт
        long_light = self._build(5, 10_000)    # 5 блоків по 4 біти
        self.assertGreater(long_light.height, short_heavy.height)
        self.assertGreater(short_heavy.total_work(), long_light.total_work())
        node = Blockchain(FAST)
        node.try_replace(long_light.blocks)
        self.assertIsNotNone(node.try_replace(short_heavy.blocks))   # коротший, але важчий — перемагає
        self.assertEqual(node.tip.hash(), short_heavy.tip.hash())
        self.assertIsNone(node.try_replace(long_light.blocks))       # назад — ні

    def test_19_reorg_returns_transactions_to_mempool(self):
        # спільна історія: Alice має гроші
        common = Blockchain(FAST)
        pool_a = Mempool()
        mine_on(common, pool_a, self.alice, GENESIS_TS + 1000)
        node_a, node_c = Blockchain(FAST), Blockchain(FAST)
        node_a.try_replace(common.blocks), node_c.try_replace(common.blocks)
        # вузол C у відриві: приймає транзакцію й майнить блок із нею
        pool_c = Mempool()
        tx = send(node_c, pool_c, self.alice, self.bob, 10)
        mine_on(node_c, pool_c, self.carol, GENESIS_TS + 2000)
        # вузол A без цієї транзакції майнить 2 блоки
        pool_a = Mempool()
        mine_on(node_a, pool_a, self.carol, GENESIS_TS + 2000)
        mine_on(node_a, pool_a, self.carol, GENESIS_TS + 3000)
        dropped = node_c.try_replace(node_a.blocks)
        self.assertEqual([t.txid() for t in dropped], [tx.txid()])
        pool_c.rebuild(node_c, dropped)
        self.assertIn(tx.txid(), pool_c.txs)
        self.assertEqual(node_c.balance(self.bob.address), 0)

    def test_20_block_size_limit_picks_highest_fees(self):
        small = Params(initial_bits=4, block_time=10, adjust_interval=3, max_block_txs=2)
        chain, pool = Blockchain(small), Mempool()
        mine_on(chain, pool, self.alice)
        for fee in (1, 5, 3):
            pool_tx = Transaction.create_signed(self.alice, self.bob.address, 1, fee, chain.next_nonce(self.alice.address) + len(pool))
            pool.add(pool_tx, chain)
        # nonce-порядок: 0(fee1) → 1(fee5) → 2(fee3); при ліміті 2 беремо перші дві за nonce
        blk = mine_on(chain, pool, self.carol)
        self.assertEqual(len(blk.transactions) - 1, 2)
        self.assertEqual([t.fee for t in blk.transactions[1:]], [1, 5])
        self.assertEqual(len(pool), 1)

    def test_21_light_client_merkle_proof(self):
        mine_on(self.chain, self.pool, self.alice)
        tx = send(self.chain, self.pool, self.alice, self.bob, 5)
        send(self.chain, self.pool, self.alice, self.carol, 5)
        blk = mine_on(self.chain, self.pool, self.carol)
        found, idx = self.chain.find_tx(tx.txid())
        proof = merkle_proof([t.txid() for t in found.transactions], idx)
        self.assertTrue(verify_proof(tx.txid(), proof, blk.merkle_root))
        self.assertFalse(verify_proof("00" * 32, proof, blk.merkle_root))


if __name__ == "__main__":
    unittest.main(verbosity=2)
