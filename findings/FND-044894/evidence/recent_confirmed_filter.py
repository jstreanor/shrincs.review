#!/usr/bin/env python3
"""how many blocks does the node's "recently confirmed transactions" filter cover when
blocks are full of P2MR (leaf version 0xc2) spends of the size and weight of a stateful SHRINCS spend?

Own test, written for this review. Uses the pin's functional test framework (read only) and the
pin's bitcoind. Local regtest, one node, one P2P test peer on loopback.

What it does
 1. Builds one real stateful SHRINCS spend (549-byte signature item, two-leaf tree) and checks with
    testmempoolaccept that it is standard; records its size and weight.
 2. Fills --blocks blocks with as many one-input P2MR spends of exactly that size and weight as
    fit in 4,000,000 weight units ("filler" spends: same 51-byte leaf size, a 549-byte item that
    the script drops). The first spend of the first block carries the real SHRINCS signature.
 3. After every block, a P2P peer announces (INV, MSG_WTX) marker transactions of the first full
    block and records whether the node answers with GETDATA, i.e. whether the filter
    (src/node/txdownloadman_impl.h, CRollingBloomFilter(48'000, 0.000'001)) still knows them.
 4. When the node asks, the peer delivers the transaction and the test records what the node does
    with it (reject reason in the log, orphanage content).
 5. Counts the filter insertions of every connected block (one per txid, one more per witness
    transaction) and compares the observed block with the one predicted from
    CRollingBloomFilter::insert (generations of 24,000 entries, three kept).

Regtest has a fixed 600 s target interval; nothing here depends on the interval. The filter is
filled per confirmed transaction, so the run shows its reach in blocks and transactions.
"""
import json
import sys
import time

# Set NODE_FUNCTIONAL to the test/functional directory of a checkout of the pinned commit.
sys.path.insert(0, __import__("os").environ.get("NODE_FUNCTIONAL", "test/functional"))

from test_framework.messages import (
    CInv,
    COutPoint,
    CTransaction,
    CTxIn,
    CTxInWitness,
    CTxOut,
    MSG_WTX,
    msg_inv,
    msg_tx,
)
from test_framework.p2mr import (
    KEY_TYPE_SHRINCS,
    LEAF_VERSION_PQC,
    ShrincsKey,
    p2mr_construct,
    p2mr_control_block,
    p2mr_sighash,
    pqc_shrincs_pubkey,
    sign_pqc_shrincs,
)
from test_framework.p2p import P2PInterface, p2p_lock
from test_framework.script import (
    CScript,
    OP_1,
    OP_2DROP,
    OP_CHECKSIG,
    SIGHASH_ALL,
)
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal
from test_framework.wallet import MiniWallet

AMOUNT = 10_000
FEE = 1_000
ANYONE = "raw(51)"
STATEFUL_ITEM = 548 + 1  # signature item of the real spend built below: signature plus the hash type byte
FILTER_ELEMENTS = 48_000  # src/node/txdownloadman_impl.h L127
GENERATION = (FILTER_ELEMENTS + 1) // 2  # src/common/bloom.cpp L169


class Peer(P2PInterface):
    def __init__(self):
        super().__init__()
        self.requested = []  # (inv type, hash) in arrival order

    def on_getdata(self, message):
        for inv in message.inv:
            self.requested.append((inv.type, inv.hash))


class RecentConfirmedFilter(BitcoinTestFramework):
    def add_options(self, parser):
        parser.add_argument("--blocks", dest="blocks", type=int, default=11, help="full blocks to mine")
        parser.add_argument("--out", dest="out", default="", help="write results as JSON to this file")
        parser.add_argument("--before", dest="before", type=int, default=-1,
                            help="mine padding blocks so that the filter has had exactly this many insertions before the first measured block (-1: no padding)")

    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.extra_args = [[
            "-testactivationheight=p2mr@1",
            "-debug=net",
            "-debug=txpackages",
            "-debug=mempoolrej",
        ]]
        self.rpc_timeout = 600

    # ---- helpers -------------------------------------------------------
    def fund(self, script, count):
        out = []
        for start in range(0, count, 500):
            n = min(500, count - start)
            tx = self.wallet.create_self_transfer(fee_rate=0)["tx"]
            tx.vout[0].nValue -= AMOUNT * n + 200_000
            for _ in range(n):
                tx.vout.append(CTxOut(AMOUNT, script))
            self.wallet.sendrawtransaction(from_node=self.nodes[0], tx_hex=tx.serialize().hex())
            out += [(COutPoint(tx.txid_int, 1 + i), tx.vout[1 + i]) for i in range(n)]
        return out

    def spend(self, outpoint, leaf, stack, out_script, value=AMOUNT - FEE):
        tx = CTransaction()
        tx.version = 2
        tx.vin = [CTxIn(outpoint, nSequence=0xfffffffd)]
        tx.vout = [CTxOut(value, out_script)]
        w = CTxInWitness()
        w.scriptWitness.stack = list(stack) + [bytes(leaf.script), p2mr_control_block(leaf)]
        tx.wit.vtxinwit = [w]
        return tx

    def log_lines(self, needle):
        with open(self.nodes[0].debug_log_path, encoding="utf-8") as f:
            return [line.strip() for line in f if needle in line]

    def block_inserts(self, block_hash):
        """Filter insertions BlockConnected makes for this block: txid, and wtxid if the tx has a witness."""
        blk = self.nodes[0].getblock(block_hash, 2)
        return [(tx["txid"], tx["hash"], 1 + (tx["hash"] != tx["txid"])) for tx in blk["tx"]]

    # ---- test ----------------------------------------------------------
    def run_test(self):
        node = self.nodes[0]
        res = {"label": "recent_confirmed_filter", "subversion": node.getnetworkinfo()["subversion"], "chain": node.getblockchaininfo()["chain"]}
        self.wallet = MiniWallet(node)
        self.generate(self.wallet, 110)
        self.generate(node, 100)
        assert "P2MR" in node.getdeploymentinfo()["script_flags"]

        key = ShrincsKey(b"h3-net")
        sig_script = CScript([pqc_shrincs_pubkey(key), OP_CHECKSIG])
        drop_script = CScript([bytes(48), OP_2DROP, OP_1])
        assert_equal(len(sig_script), 51)
        assert_equal(len(drop_script), 51)
        tree = p2mr_construct([("sig", sig_script, LEAF_VERSION_PQC), ("drop", drop_script, LEAF_VERSION_PQC)])
        sig_leaf, drop_leaf = tree.leaves["sig"], tree.leaves["drop"]
        spk = tree.scriptPubKey

        self.log.info("1: one real stateful SHRINCS spend and one filler of the same size")
        (op0, spent0), = self.fund(spk, 1)
        self.generate(node, 1)
        unsigned = self.spend(op0, sig_leaf, [b""], spk)
        sig = sign_pqc_shrincs(key, p2mr_sighash(unsigned, [spent0], SIGHASH_ALL, 0, sig_leaf, key_version=KEY_TYPE_SHRINCS), SIGHASH_ALL)
        assert_equal(len(sig), STATEFUL_ITEM)
        real = self.spend(op0, sig_leaf, [sig], spk)
        filler = self.spend(op0, drop_leaf, [bytes(STATEFUL_ITEM)], spk)
        acc = node.testmempoolaccept(rawtxs=[real.serialize().hex()], maxfeerate=0)[0]
        assert acc["allowed"], acc
        acc_f = node.testmempoolaccept(rawtxs=[filler.serialize().hex()], maxfeerate=0)[0]
        weight = real.get_weight()
        assert_equal((len(filler.serialize()), filler.get_weight()), (len(real.serialize()), weight))
        res["spend"] = {"signature_item_bytes": len(sig), "tx_bytes": len(real.serialize()), "tx_stripped_bytes": len(real.serialize_without_witness()),
                        "tx_weight": weight, "tx_vsize": acc["vsize"], "real_spend_standard": acc["allowed"], "filler_standard": acc_f["allowed"],
                        "filler_reject_reason": acc_f.get("reject-reason")}
        self.log.info(json.dumps(res["spend"]))

        nblocks = self.options.blocks
        per_block = (4_000_000 - 2_000) // weight
        self.log.info(f"2: fund {nblocks} x {per_block} P2MR outputs")
        npad = 0 if self.options.before < 0 else (self.options.before // 2 + 1)
        funded = [(op0, spent0)] + self.fund(spk, nblocks * per_block + npad)
        while node.getmempoolinfo()["size"]:
            self.generate(node, 1)

        cursor = 0
        if self.options.before >= 0:
            have = sum(n for height in range(1, node.getblockcount() + 1) for _, _, n in self.block_inserts(node.getblockhash(height)))
            need = self.options.before - have
            assert need >= 0 and need % 2 == 0, (have, need)
            res["padding"] = {"insertions_before_padding": have, "blocks": []}
            while need:
                k = min(per_block, (need - 2) // 2)  # the coinbase has a witness: two insertions
                pad = []
                for _ in range(k):
                    o, _ = funded[len(funded) - 1 - cursor]  # take padding outputs from the end
                    pad.append(self.spend(o, drop_leaf, [b"\x01" * (STATEFUL_ITEM - 8) + cursor.to_bytes(8, "big")], spk))
                    cursor += 1
                self.generateblock(node, ANYONE, [tx.serialize().hex() for tx in pad], sync_fun=self.no_op)
                res["padding"]["blocks"].append(k + 1)
                need -= 2 * k + 2
            funded = funded[:len(funded) - cursor]
            cursor = 0
            node.syncwithvalidationinterfacequeue()

        peer = node.add_p2p_connection(Peer())

        # Block 1: the real spend first, then fillers. Markers: first, second, middle, last.
        # The output of the second one ("spent") is spent in block 2, the others stay unspent.
        blocks = []  # per full block: hash, tx list
        markers = {}
        carry = None  # (outpoint, txout) of the marker output to spend in block 2
        for b in range(1, nblocks + 1):
            txs = []
            n = per_block
            if b == 2:
                txs.append(self.spend(carry[0], drop_leaf, [bytes(STATEFUL_ITEM)], spk, value=AMOUNT - 2 * FEE))
                n -= 1
            for i in range(n):
                o, _ = funded[cursor]
                if b == 1 and i == 0:
                    tx = real
                else:
                    item = b"\x00" * (STATEFUL_ITEM - 8) + cursor.to_bytes(8, "big")
                    tx = self.spend(o, drop_leaf, [item], spk)
                cursor += 1
                txs.append(tx)
            for tx in txs:
                assert_equal(tx.get_weight(), weight)
            if b == 1:
                markers = {"first_real_shrincs": txs[0], "second_output_spent_later": txs[1], "middle": txs[len(txs) // 2], "last": txs[-1]}
                carry = (COutPoint(txs[1].txid_int, 0), txs[1].vout[0])
            t = time.time()
            h = self.generateblock(node, ANYONE, [tx.serialize().hex() for tx in txs], sync_fun=self.no_op)["hash"]
            hdr = node.getblock(h, 1)
            blocks.append({"n": b, "hash": h, "height": hdr["height"], "ntx": hdr["nTx"], "size": hdr["size"], "weight": hdr["weight"], "time": hdr["time"],
                           "seconds_generateblock": round(time.time() - t, 2)})
            self.log.info(json.dumps(blocks[-1]))
            node.syncwithvalidationinterfacequeue()

            # Probe every marker that the node has not asked for yet.
            row = {"after_full_block": b, "full_blocks_after_block_1": b - 1, "getdata": []}
            pending = [(name, tx) for name, tx in markers.items() if "observed_getdata_after_block" not in res.setdefault("markers", {}).setdefault(name, {})]
            if pending:
                peer.send_without_ping(msg_inv([CInv(MSG_WTX, tx.wtxid_int) for _, tx in pending]))
                peer.sync_with_ping()
                time.sleep(3.5)  # NONPREF_PEER_TX_DELAY is 2 s for an inbound peer
                peer.sync_with_ping()
                with p2p_lock:
                    asked = list(peer.requested)
                for name, tx in pending:
                    if any(hsh == tx.wtxid_int for _, hsh in asked):
                        m = res["markers"][name]
                        m["observed_getdata_after_block"] = b
                        m["observed_full_blocks_after_block_1"] = b - 1
                        row["getdata"].append(name)
                        peer.send_and_ping(msg_tx(tx))
                        node.syncwithvalidationinterfacequeue()
                        m["node_log_after_delivery"] = [line[28:] for line in self.log_lines(tx.wtxid_hex)][-3:]
                        m["in_orphanage_after_delivery"] = tx.txid_hex in node.getorphantxs()
                        m["parent_txid"] = f"{tx.vin[0].prevout.hash:064x}"
                if row["getdata"]:
                    time.sleep(5.5)  # an orphan's parent is asked for by txid after NONPREF_PEER_TX_DELAY + TXID_RELAY_DELAY (4 s)
                    peer.sync_with_ping()
            res.setdefault("probes", []).append(row)
            self.log.info(json.dumps(row))

        # Other GETDATA the node sent (parents of an orphan are asked for by txid).
        with p2p_lock:
            asked = list(peer.requested)
        marker_wtxids = {tx.wtxid_int for tx in markers.values()}
        res["other_getdata"] = [{"type": t, "hash": f"{hsh:064x}"} for t, hsh in asked if hsh not in marker_wtxids]
        res["orphanage_at_end"] = node.getorphantxs(1)
        for o in res["orphanage_at_end"]:
            o.pop("hex", None)
        res["marker_log_lines"] = {name: [line for line in self.log_lines(tx.wtxid_hex)] + [line for line in self.log_lines(m_parent) if "Requesting" in line]
                                   for name, tx in markers.items() for m_parent in [f"{tx.vin[0].prevout.hash:064x}"]}

        self.log.info("5: count the filter insertions of every connected block and predict")
        total = 0
        first_index = {}  # wtxid hex -> index of its wtxid insertion (0-based)
        cumulative = {}  # height -> insertions up to and including that block
        for height in range(1, node.getblockcount() + 1):
            for txid, wtxid, n in self.block_inserts(node.getblockhash(height)):
                first_index[wtxid] = total + n - 1
                total += n
            cumulative[height] = total
        h1 = blocks[0]["height"]
        res["filter"] = {"elements": FILTER_ELEMENTS, "entries_per_generation": GENERATION, "insertions_before_block_1": cumulative[h1 - 1],
                         "insertions_per_full_block": cumulative[blocks[2]["height"]] - cumulative[blocks[1]["height"]],
                         "insertions_total": total}
        for name, tx in markers.items():
            idx = first_index[tx.wtxid_hex]
            # The generation that holds idx is wiped by the insertion with index (idx // GENERATION + 3) * GENERATION.
            wipe_at = (idx // GENERATION + 3) * GENERATION
            height = next((h for h in sorted(cumulative) if cumulative[h] > wipe_at), None)
            m = res["markers"][name]
            m["txid"], m["wtxid"] = tx.txid_hex, tx.wtxid_hex
            m["wtxid_insertion_index"] = idx
            m["wiped_by_insertion_index"] = wipe_at
            m["insertions_remembered"] = wipe_at - idx
            m["predicted_getdata_after_block"] = None if height is None else height - h1 + 1
            self.log.info(f"{name}: {json.dumps(m)}")
            assert_equal(m.get("observed_getdata_after_block"), m["predicted_getdata_after_block"])

        res["blocks"] = blocks
        if self.options.out:
            with open(self.options.out, "w", encoding="utf-8") as f:
                json.dump(res, f, indent=1)
        self.log.info("RESULT " + json.dumps({k: res[k] for k in ("spend", "filter", "markers", "other_getdata", "orphanage_at_end")}))


if __name__ == "__main__":
    RecentConfirmedFilter(__file__).main()
