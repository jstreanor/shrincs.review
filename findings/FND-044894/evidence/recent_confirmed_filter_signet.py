#!/usr/bin/env python3
"""the run of recent_confirmed_filter.py on a local custom signet with the fork's
documented options (doc/p2mr-pqc.md L227-233):

    signet=1, signetchallenge=51 (OP_TRUE), signetblocktime=150, testactivationheight=p2mr@1

Own test, written for this review. One node, one P2P test peer on loopback, no other connection
(the framework starts the node with -connect=0 semantics: it binds to 127.0.0.1 and has no seeds;
a custom challenge has no seed nodes, src/kernel/chainparams.cpp L474-475). Own blocks only.

The full blocks are mined --interval seconds of wall time apart (default 150), so the block
timestamps and the elapsed time are those of the documented network. The run then shows after how
many minutes the node asks again for a transaction that it has confirmed.

Differences from the regtest test, all forced by signet:
 - no MiniWallet (its addresses are regtest ones): coins come from the coinbase of block 1, an
   OP_TRUE output, through a chain of funding transactions mined directly with generateblock;
 - generateblock stops after 1,000,000 hash attempts (src/rpc/mining.cpp L429), fewer than a
   signet block needs on average, so every call is repeated until it finds a block;
 - the P2P test peer needs the message start of this challenge.
"""
import hashlib
import json
import sys
import time

# Set NODE_FUNCTIONAL to the test/functional directory of a checkout of the pinned commit.
sys.path.insert(0, __import__("os").environ.get("NODE_FUNCTIONAL", "test/functional"))

from test_framework.authproxy import JSONRPCException
from test_framework.messages import (
    CInv,
    COIN,
    COutPoint,
    CTransaction,
    CTxIn,
    CTxInWitness,
    CTxOut,
    MAGIC_BYTES,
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

AMOUNT = 10_000
FEE = 1_000
ANYONE = "raw(51)"
OP_TRUE_SCRIPT = CScript([OP_1])
CHALLENGE = "51"
BLOCKTIME = 150
STATEFUL_ITEM = 548 + 1
FILTER_ELEMENTS = 48_000
GENERATION = (FILTER_ELEMENTS + 1) // 2
MAXTRIES = 2_000_000_000
FUND_OUTPUTS = 5_000


class Peer(P2PInterface):
    def __init__(self):
        super().__init__()
        self.requested = []  # (inv type, hash, wall time)

    def on_getdata(self, message):
        for inv in message.inv:
            self.requested.append((inv.type, inv.hash, time.time()))


class RecentConfirmedFilterSignet(BitcoinTestFramework):
    def add_options(self, parser):
        parser.add_argument("--blocks", dest="blocks", type=int, default=9, help="full blocks to mine")
        parser.add_argument("--interval", dest="interval", type=float, default=float(BLOCKTIME), help="wall seconds between the full blocks")
        parser.add_argument("--before", dest="before", type=int, default=16136,
                            help="filter insertions before the first measured block (-1: no padding)")
        parser.add_argument("--out", dest="out", default="", help="write results as JSON to this file")

    def set_test_params(self):
        self.chain = "signet"
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.extra_args = [[
            f"-signetchallenge={CHALLENGE}",
            f"-signetblocktime={BLOCKTIME}",
            "-testactivationheight=p2mr@1",
            "-debug=net",
            "-debug=txpackages",
            "-debug=mempoolrej",
        ]]
        self.rpc_timeout = 1200

    # ---- helpers -------------------------------------------------------
    def mine(self, n):
        return self.generatetodescriptor(self.nodes[0], n, ANYONE, MAXTRIES, sync_fun=self.no_op)

    def mine_txs(self, txs):
        """generateblock, repeated until its 1,000,000 attempts find a block."""
        hexes = [tx.serialize().hex() for tx in txs]
        calls = 0
        while True:
            calls += 1
            try:
                return self.generateblock(self.nodes[0], ANYONE, hexes, sync_fun=self.no_op)["hash"], calls
            except JSONRPCException as e:
                assert "Failed to make block" in str(e), e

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
        blk = self.nodes[0].getblock(block_hash, 2)
        return [(tx["txid"], tx["hash"], 1 + (tx["hash"] != tx["txid"])) for tx in blk["tx"]]

    # ---- test ----------------------------------------------------------
    def run_test(self):
        node = self.nodes[0]
        # Message start of a custom signet: first four bytes of the double SHA-256 of the serialized challenge
        # (src/kernel/chainparams.cpp L537-541). Set for this process only; no file is changed.
        ch = bytes.fromhex(CHALLENGE)
        MAGIC_BYTES["signet"] = hashlib.sha256(hashlib.sha256(bytes([len(ch)]) + ch).digest()).digest()[:4]

        info = node.getblockchaininfo()
        res = {"label": "recent_confirmed_filter_signet", "subversion": node.getnetworkinfo()["subversion"], "chain": info["chain"],
               "signet_challenge": node.getmininginfo().get("signet_challenge"), "node_args": self.extra_args[0],
               "interval_wall_seconds": self.options.interval}
        assert_equal(info["chain"], "signet")

        self.log.info("0: 101 blocks so that the coinbase of block 1 can be spent")
        t = time.time()
        first = self.mine(1)[0]
        res["seconds_first_block"] = round(time.time() - t, 2)
        self.mine(100)
        res["seconds_101_blocks"] = round(time.time() - t, 2)
        self.log.info(f"101 blocks in {res['seconds_101_blocks']} s")
        assert "P2MR" in node.getdeploymentinfo()["script_flags"]
        assert not node.getblockchaininfo()["initialblockdownload"]
        assert_equal(node.getconnectioncount(), 0)

        key = ShrincsKey(b"h3-net")
        sig_script = CScript([pqc_shrincs_pubkey(key), OP_CHECKSIG])
        drop_script = CScript([bytes(48), OP_2DROP, OP_1])
        tree = p2mr_construct([("sig", sig_script, LEAF_VERSION_PQC), ("drop", drop_script, LEAF_VERSION_PQC)])
        sig_leaf, drop_leaf = tree.leaves["sig"], tree.leaves["drop"]
        spk = tree.scriptPubKey

        nblocks = self.options.blocks
        weight = 1017
        per_block = (4_000_000 - 2_000) // weight
        npad = 0 if self.options.before < 0 else (self.options.before // 2 + 1)
        want = 1 + nblocks * per_block + npad

        self.log.info(f"1: fund {want} P2MR outputs from the coinbase of block 1")
        cb = node.getblock(first, 2)["tx"][0]
        change = (COutPoint(int(cb["txid"], 16), 0), int(cb["vout"][0]["value"] * COIN))
        funded, ftxs = [], []
        while len(funded) < want or len(ftxs) % 2:
            n = min(FUND_OUTPUTS, want - len(funded))
            tx = CTransaction()
            tx.version = 2
            tx.vin = [CTxIn(change[0])]
            left = change[1] - AMOUNT * n - 100_000
            tx.vout = [CTxOut(left, OP_TRUE_SCRIPT)] + [CTxOut(AMOUNT, spk) for _ in range(n)]
            ftxs.append(tx)
            txid = tx.txid_int  # not cached by the framework: compute once
            funded += [(COutPoint(txid, 1 + i), tx.vout[1 + i]) for i in range(n)]
            change = (COutPoint(txid, 0), left)
        for i in range(0, len(ftxs), 4):
            self.mine_txs(ftxs[i:i + 4])
        res["funding"] = {"transactions": len(ftxs), "outputs": len(funded)}

        self.log.info("2: one real stateful SHRINCS spend and one filler of the same size")
        op0, spent0 = funded[0]
        unsigned = self.spend(op0, sig_leaf, [b""], spk)
        sig = sign_pqc_shrincs(key, p2mr_sighash(unsigned, [spent0], SIGHASH_ALL, 0, sig_leaf, key_version=KEY_TYPE_SHRINCS), SIGHASH_ALL)
        assert_equal(len(sig), STATEFUL_ITEM)
        real = self.spend(op0, sig_leaf, [sig], spk)
        filler = self.spend(op0, drop_leaf, [bytes(STATEFUL_ITEM)], spk)
        acc = node.testmempoolaccept(rawtxs=[real.serialize().hex()], maxfeerate=0)[0]
        assert acc["allowed"], acc
        acc_f = node.testmempoolaccept(rawtxs=[filler.serialize().hex()], maxfeerate=0)[0]
        assert_equal(real.get_weight(), weight)
        assert_equal((len(filler.serialize()), filler.get_weight()), (len(real.serialize()), weight))
        res["spend"] = {"signature_item_bytes": len(sig), "tx_bytes": len(real.serialize()), "tx_stripped_bytes": len(real.serialize_without_witness()),
                        "tx_weight": weight, "tx_vsize": acc["vsize"], "real_spend_standard": acc["allowed"], "filler_standard": acc_f["allowed"]}
        self.log.info(json.dumps(res["spend"]))

        cursor = 0
        if self.options.before >= 0:
            have = sum(n for height in range(1, node.getblockcount() + 1) for _, _, n in self.block_inserts(node.getblockhash(height)))
            need = self.options.before - have
            assert need >= 0 and need % 2 == 0, (have, need)
            res["padding"] = {"insertions_before_padding": have, "blocks": []}
            while need:
                k = min(per_block, (need - 2) // 2)
                pad = []
                for _ in range(k):
                    o, _ = funded[len(funded) - 1 - cursor]
                    pad.append(self.spend(o, drop_leaf, [b"\x01" * (STATEFUL_ITEM - 8) + cursor.to_bytes(8, "big")], spk))
                    cursor += 1
                self.mine_txs(pad)
                res["padding"]["blocks"].append(k + 1)
                need -= 2 * k + 2
            funded = funded[:len(funded) - cursor]
            cursor = 0
            node.syncwithvalidationinterfacequeue()

        peer = node.add_p2p_connection(Peer())
        res["peers"] = [{"addr": p["addr"], "inbound": p["inbound"], "subver": p["subver"]} for p in node.getpeerinfo()]

        blocks = []
        markers = {}
        carry = None
        t_block1 = None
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
                    tx = self.spend(o, drop_leaf, [b"\x00" * (STATEFUL_ITEM - 8) + cursor.to_bytes(8, "big")], spk)
                cursor += 1
                txs.append(tx)
            if b == 1:
                markers = {"first_real_shrincs": txs[0], "second_output_spent_later": txs[1], "middle": txs[len(txs) // 2], "last": txs[-1]}
                carry = (COutPoint(txs[1].txid_int, 0), txs[1].vout[0])
            if t_block1 is not None:
                wait = t_block1 + (b - 1) * self.options.interval - time.time()
                if wait > 0:
                    self.log.info(f"waiting {wait:.0f} s for the slot of full block {b}")
                    # keep the P2P connection alive while waiting (the node pings every 2 minutes; the peer answers)
                    while wait > 0:
                        time.sleep(min(30, wait))
                        peer.sync_with_ping()
                        wait = t_block1 + (b - 1) * self.options.interval - time.time()
            t = time.time()
            h, calls = self.mine_txs(txs)
            t_mined = time.time()
            if t_block1 is None:
                t_block1 = t
            hdr = node.getblock(h, 1)
            blocks.append({"n": b, "hash": h, "height": hdr["height"], "ntx": hdr["nTx"], "size": hdr["size"], "weight": hdr["weight"],
                           "header_time": hdr["time"], "header_time_minus_block_1": hdr["time"] - (blocks[0]["header_time"] if blocks else hdr["time"]),
                           "wall_seconds_since_block_1_call": round(t_mined - t_block1, 1), "generateblock_calls": calls, "seconds_mining": round(t_mined - t, 1)})
            self.log.info(json.dumps(blocks[-1]))
            node.syncwithvalidationinterfacequeue()

            row = {"after_full_block": b, "full_blocks_after_block_1": b - 1, "getdata": []}
            pending = [(name, tx) for name, tx in markers.items() if "observed_getdata_after_block" not in res.setdefault("markers", {}).setdefault(name, {})]
            if pending:
                peer.send_without_ping(msg_inv([CInv(MSG_WTX, tx.wtxid_int) for _, tx in pending]))
                peer.sync_with_ping()
                time.sleep(3.5)
                peer.sync_with_ping()
                with p2p_lock:
                    asked = list(peer.requested)
                for name, tx in pending:
                    hit = [w for _, hsh, w in asked if hsh == tx.wtxid_int]
                    if hit:
                        m = res["markers"][name]
                        m["observed_getdata_after_block"] = b
                        m["observed_full_blocks_after_block_1"] = b - 1
                        m["getdata_wall_seconds_after_block_1_mined"] = round(hit[0] - (t_block1 + blocks[0]["seconds_mining"]), 1)
                        m["getdata_header_time_after_block_1"] = hdr["time"] - blocks[0]["header_time"]
                        row["getdata"].append(name)
                        peer.send_and_ping(msg_tx(tx))
                        node.syncwithvalidationinterfacequeue()
                        m["node_log_after_delivery"] = [line[28:] for line in self.log_lines(tx.wtxid_hex)][-3:]
                        m["in_orphanage_after_delivery"] = tx.txid_hex in node.getorphantxs()
                        m["parent_txid"] = f"{tx.vin[0].prevout.hash:064x}"
                if row["getdata"]:
                    time.sleep(5.5)
                    peer.sync_with_ping()
            res.setdefault("probes", []).append(row)
            self.log.info(json.dumps(row))

        with p2p_lock:
            asked = list(peer.requested)
        marker_wtxids = {tx.wtxid_int for tx in markers.values()}
        res["other_getdata"] = [{"type": t, "hash": f"{hsh:064x}"} for t, hsh, _ in asked if hsh not in marker_wtxids]
        res["orphanage_at_end"] = node.getorphantxs(1)
        res["marker_log_lines"] = {name: [line for line in self.log_lines(tx.wtxid_hex)] + [line for line in self.log_lines(parent) if "Requesting" in line]
                                   for name, tx in markers.items() for parent in [f"{tx.vin[0].prevout.hash:064x}"]}
        res["startup_log_lines"] = [line for line in self.log_lines("signetblocktime")][:4] + [line for line in self.log_lines("Signet with challenge")][:1]

        self.log.info("5: count the filter insertions of every connected block and predict")
        total = 0
        first_index = {}
        cumulative = {}
        for height in range(1, node.getblockcount() + 1):
            for txid, wtxid, n in self.block_inserts(node.getblockhash(height)):
                first_index[wtxid] = total + n - 1
                total += n
            cumulative[height] = total
        h1 = blocks[0]["height"]
        res["filter"] = {"elements": FILTER_ELEMENTS, "entries_per_generation": GENERATION, "insertions_before_block_1": cumulative[h1 - 1],
                         "insertions_per_full_block": cumulative[blocks[2]["height"]] - cumulative[blocks[1]["height"]], "insertions_total": total}
        for name, tx in markers.items():
            idx = first_index[tx.wtxid_hex]
            wipe_at = (idx // GENERATION + 3) * GENERATION
            height = next((h for h in sorted(cumulative) if cumulative[h] > wipe_at), None)
            m = res["markers"][name]
            m["txid"], m["wtxid"] = tx.txid_hex, tx.wtxid_hex
            m["wtxid_insertion_index"] = idx
            m["wiped_by_insertion_index"] = wipe_at
            m["insertions_remembered"] = wipe_at - idx
            m["predicted_getdata_after_block"] = None if height is None else height - h1 + 1
            self.log.info(f"{name}: {json.dumps(m)}")

        res["blocks"] = blocks
        if self.options.out:
            with open(self.options.out, "w", encoding="utf-8") as f:
                json.dump(res, f, indent=1)
        for name in markers:
            m = res["markers"][name]
            assert_equal(m.get("observed_getdata_after_block"), m["predicted_getdata_after_block"])
        self.log.info("RESULT " + json.dumps({k: res[k] for k in ("spend", "filter", "markers", "other_getdata", "orphanage_at_end")}))


if __name__ == "__main__":
    RecentConfirmedFilterSignet(__file__).main()
