#!/usr/bin/env python3
"""Own test: how many of a full block's transactions has an inbound peer been told about when
the block arrives, on a local custom signet with a chosen block interval?

Two nodes built from the pinned commit, loopback only, own blocks, no other connection.
Node 1 connects to node 0, so node 0 treats it as an inbound peer and announces transactions
to it through the inbound inventory bucket (count rate -txsendrate, default 14 per second).

In every interval node 0 receives one block's worth of standard 735-byte P2MR spends by RPC,
in --batches equal batches spread evenly from the start of the interval to 20 s before its end. Shortly before the end of the interval the mempool sizes of
both nodes are read. Then node 0 mines the block (all of the interval's spends) and node 1
fetches it; node 1's log says how many transactions it had to request to rebuild the block.

The spends are fillers of exactly the size and weight of a stateful SHRINCS spend (two-leaf
tree, 549-byte witness item, 735 bytes, 1,017 weight units); one real SHRINCS spend is checked
with testmempoolaccept to show the size is that of a standard signed spend.

Options: --blocktime N (150 by default; 600 leaves -signetblocktime out), --blocks N, --txsendrate N
(-txsendrate for node 0), --outbound (node 0 opens the connection, so node 1 is its outbound peer;
this switch was added after the first three runs had started and does not change the other paths),
--out FILE (JSON result). Run with the functional-test framework's usual --configfile.
"""
import hashlib
import json
import re
import sys
import time

# Set NODE_FUNCTIONAL to the test/functional directory of a checkout of the pinned commit.
sys.path.insert(0, __import__("os").environ.get("NODE_FUNCTIONAL", "test/functional"))

from test_framework.authproxy import JSONRPCException
from test_framework.messages import COIN, COutPoint, CTransaction, CTxIn, CTxInWitness, CTxOut, MAGIC_BYTES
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
from test_framework.script import CScript, OP_1, OP_2DROP, OP_CHECKSIG, SIGHASH_ALL
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal

AMOUNT = 10_000
FEE = 1_000
ANYONE = "raw(51)"
CHALLENGE = "51"
ITEM = 549
MAXTRIES = 2_000_000_000
FUND_OUTPUTS = 5_000
RECON = re.compile(r"Successfully reconstructed block ([0-9a-f]{64}) with (\d+) txn prefilled, (\d+) txn from mempool \(incl at least (\d+) from extra pool\) and (\d+) txn \((\d+) bytes\) requested")
BACKLOG = re.compile(r"Transaction rate-limiting backlog inbound=(\d+) itok=([-0-9.]+) isz=([-0-9.]+) outbound=(\d+)")


class InvRateSignet(BitcoinTestFramework):
    def add_options(self, parser):
        parser.add_argument("--blocktime", type=int, default=150, help="-signetblocktime and wall seconds between full blocks (600: option left out)")
        parser.add_argument("--blocks", type=int, default=4, help="full blocks to mine")
        parser.add_argument("--txsendrate", type=int, default=0, help="-txsendrate for node 0 (0: default)")
        parser.add_argument("--batches", type=int, default=15, help="RPC batches per interval")
        parser.add_argument("--outbound", action="store_true", help="node 0 connects to node 1 instead (node 1 is then node 0's outbound peer)")
        parser.add_argument("--out", default="", help="write results as JSON to this file")

    def set_test_params(self):
        self.chain = "signet"
        self.num_nodes = 2
        self.setup_clean_chain = True
        self.rpc_timeout = 1200

    def setup_network(self):
        common = [f"-signetchallenge={CHALLENGE}", "-testactivationheight=p2mr@1", "-debug=net", "-debug=cmpctblock"]
        if self.options.blocktime != 600:
            common.append(f"-signetblocktime={self.options.blocktime}")
        a0 = list(common)
        if self.options.txsendrate:
            a0.append(f"-txsendrate={self.options.txsendrate}")
        self.extra_args = [a0, common]
        self.setup_nodes()

    def mine_txs(self, hexes):
        calls = 0
        while True:
            calls += 1
            try:
                return self.generateblock(self.nodes[0], ANYONE, hexes, sync_fun=self.no_op)["hash"], calls
            except JSONRPCException as e:
                assert "Failed to make block" in str(e), e

    def spend(self, outpoint, leaf, stack, out_script):
        tx = CTransaction()
        tx.version = 2
        tx.vin = [CTxIn(outpoint, nSequence=0xfffffffd)]
        tx.vout = [CTxOut(AMOUNT - FEE, out_script)]
        w = CTxInWitness()
        w.scriptWitness.stack = list(stack) + [bytes(leaf.script), p2mr_control_block(leaf)]
        tx.wit.vtxinwit = [w]
        return tx

    def lines(self, i, rx, start=0):
        out = []
        with open(self.nodes[i].debug_log_path, encoding="utf-8") as f:
            f.seek(start)
            for line in f:
                m = rx.search(line)
                if m:
                    out.append((line[:27], m.groups()))
            return out, f.tell()

    def run_test(self):
        A, B = self.nodes
        ch = bytes.fromhex(CHALLENGE)
        MAGIC_BYTES["signet"] = hashlib.sha256(hashlib.sha256(bytes([len(ch)]) + ch).digest()).digest()[:4]
        interval = float(self.options.blocktime)
        nblocks = self.options.blocks
        res = {"label": "inv_rate_signet", "subversion": A.getnetworkinfo()["subversion"], "chain": A.getblockchaininfo()["chain"],
               "node0_args": self.extra_args[0], "node1_args": self.extra_args[1], "interval_wall_seconds": interval}
        assert_equal(res["chain"], "signet")

        self.log.info("0: 101 blocks, then funding")
        first = self.generatetodescriptor(A, 1, ANYONE, MAXTRIES, sync_fun=self.no_op)[0]
        self.generatetodescriptor(A, 100, ANYONE, MAXTRIES, sync_fun=self.no_op)
        key = ShrincsKey(b"inv-rate")
        sig_script = CScript([pqc_shrincs_pubkey(key), OP_CHECKSIG])
        drop_script = CScript([bytes(48), OP_2DROP, OP_1])
        tree = p2mr_construct([("sig", sig_script, LEAF_VERSION_PQC), ("drop", drop_script, LEAF_VERSION_PQC)])
        sig_leaf, drop_leaf = tree.leaves["sig"], tree.leaves["drop"]
        spk = tree.scriptPubKey
        weight = 1017
        per_block = (4_000_000 - 2_000) // weight
        want = 1 + nblocks * per_block
        cb = A.getblock(first, 2)["tx"][0]
        change = (COutPoint(int(cb["txid"], 16), 0), int(cb["vout"][0]["value"] * COIN))
        funded, ftxs = [], []
        while len(funded) < want:
            n = min(FUND_OUTPUTS, want - len(funded))
            tx = CTransaction()
            tx.version = 2
            tx.vin = [CTxIn(change[0])]
            left = change[1] - AMOUNT * n - 100_000
            tx.vout = [CTxOut(left, CScript([OP_1]))] + [CTxOut(AMOUNT, spk) for _ in range(n)]
            ftxs.append(tx)
            txid = tx.txid_int
            funded += [(COutPoint(txid, 1 + i), tx.vout[1 + i]) for i in range(n)]
            change = (COutPoint(txid, 0), left)
        for i in range(0, len(ftxs), 4):
            self.mine_txs([t.serialize().hex() for t in ftxs[i:i + 4]])

        op0, spent0 = funded[0]
        unsigned = self.spend(op0, sig_leaf, [b""], spk)
        sig = sign_pqc_shrincs(key, p2mr_sighash(unsigned, [spent0], SIGHASH_ALL, 0, sig_leaf, key_version=KEY_TYPE_SHRINCS), SIGHASH_ALL)
        real = self.spend(op0, sig_leaf, [sig], spk)
        acc = A.testmempoolaccept(rawtxs=[real.serialize().hex()], maxfeerate=0)[0]
        assert acc["allowed"], acc
        filler0 = self.spend(op0, drop_leaf, [bytes(ITEM)], spk)
        assert_equal((len(filler0.serialize()), filler0.get_weight()), (len(real.serialize()), weight))
        res["spend"] = {"signature_item_bytes": len(sig), "tx_bytes": len(real.serialize()), "tx_weight": weight, "tx_vsize": acc["vsize"],
                        "real_spend_standard": acc["allowed"], "per_block": per_block}
        self.log.info(json.dumps(res["spend"]))

        if self.options.outbound:
            self.log.info("1: node 0 connects to node 1 and syncs")
            self.connect_nodes(0, 1)
        else:
            self.log.info("1: node 1 connects to node 0 and syncs")
            self.connect_nodes(1, 0)
        self.sync_blocks()
        pa = [p for p in A.getpeerinfo()]
        assert_equal([p["inbound"] for p in pa], [not self.options.outbound])
        res["node0_peers"] = [{"inbound": p["inbound"], "subver": p["subver"]} for p in pa]
        assert not B.getblockchaininfo()["initialblockdownload"]
        time.sleep(8)  # let the first inventory timers pass

        cursor = 1
        pos_a = self.lines(0, BACKLOG)[1]
        pos_b = self.lines(1, RECON)[1]
        blocks = []
        nb = self.options.batches
        t_slot = time.time()
        for b in range(1, nblocks + 1):
            txs = []
            for _ in range(per_block):
                o, _ = funded[cursor]
                txs.append(self.spend(o, drop_leaf, [b"\x02" * (ITEM - 8) + cursor.to_bytes(8, "big")], spk))
                cursor += 1
            hexes = [t.serialize().hex() for t in txs]
            feed_span = interval - 20.0
            t_feed = 0.0
            for k in range(nb):
                due = t_slot + feed_span * k / nb
                if due > time.time():
                    time.sleep(due - time.time())
                t0 = time.time()
                for h in hexes[k * len(hexes) // nb:(k + 1) * len(hexes) // nb]:
                    A.sendrawtransaction(h, 0)
                t_feed += time.time() - t0
            t_end = t_slot + interval
            if t_end - 6 > time.time():
                time.sleep(t_end - 6 - time.time())
            want_ids = {t.txid_hex for t in txs}
            pool_a = set(A.getrawmempool())
            pool_b = set(B.getrawmempool())
            before = {"node0_mempool": len(pool_a), "node1_mempool": len(pool_b), "node1_has_of_this_block": len(pool_b & want_ids),
                      "node0_has_of_this_block": len(pool_a & want_ids)}
            rx0 = B.getpeerinfo()[0]["bytesrecv_per_msg"]
            if t_end > time.time():
                time.sleep(t_end - time.time())
            bh, calls = self.mine_txs(hexes)
            t_mined = time.time()
            self.sync_blocks(timeout=600)
            t_synced = time.time()
            hdr = A.getblockheader(bh)
            blk = A.getblock(bh, 1)
            rec, pos_b = self.lines(1, RECON, pos_b)
            rec = [g for _, g in rec if g[0] == bh]
            bl, pos_a = self.lines(0, BACKLOG, pos_a)
            rx1 = B.getpeerinfo()[0]["bytesrecv_per_msg"]
            delta = {k: rx1.get(k, 0) - rx0.get(k, 0) for k in ("blocktxn", "cmpctblock", "block", "tx")}
            entry = {"n": b, "hash": bh, "height": hdr["height"], "ntx": blk["nTx"], "size": blk["size"], "weight": blk["weight"],
                     "wall_seconds_slot": round(t_mined - t_slot, 1), "seconds_feeding_rpc": round(t_feed, 1), "generateblock_calls": calls,
                     "seconds_node1_sync": round(t_synced - t_mined, 2), "before_block": before,
                     "node1_reconstruction": ({"prefilled": int(rec[0][1]), "from_mempool": int(rec[0][2]), "from_extra_pool": int(rec[0][3]),
                                               "requested": int(rec[0][4]), "requested_bytes": int(rec[0][5])} if rec else None),
                     "node1_bytes_received_during_block": delta,
                     "node0_backlog_log": {"lines": len(bl), "max_inbound_backlog": max([int(g[0]) for _, g in bl], default=0),
                                           "max_outbound_backlog": max([int(g[3]) for _, g in bl], default=0),
                                           "last": (bl[-1][0] + " inbound=" + bl[-1][1][0] + " itok=" + bl[-1][1][1]) if bl else None}}
            blocks.append(entry)
            self.log.info(json.dumps(entry))
            t_slot = t_slot + interval if t_slot + interval > time.time() - 30 else time.time()
        res["blocks"] = blocks
        res["mempool_after"] = {"node0": A.getmempoolinfo()["size"], "node1": B.getmempoolinfo()["size"]}
        if self.options.out:
            with open(self.options.out, "w", encoding="utf-8") as f:
                json.dump(res, f, indent=1)
        self.log.info("RESULT " + json.dumps({"interval": interval, "blocks": [(e["n"], e["before_block"]["node1_has_of_this_block"], (e["node1_reconstruction"] or {}).get("requested")) for e in blocks]}))


if __name__ == "__main__":
    InvRateSignet(__file__).main()
