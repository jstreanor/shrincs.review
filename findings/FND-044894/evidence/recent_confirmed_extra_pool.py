#!/usr/bin/env python3
"""After recent_confirmed_filter.py has made the node download confirmed transactions again,
check where the node keeps them: the extra-transaction ring used for compact-block reconstruction
(vExtraTxnForCompact, src/net_processing.cpp L2007-2017, filled from ProcessInvalidTx L3394-3396).

The check uses the node's own reconstruction: the local peer sends a compact block on top of the tip
whose short ids are those of
  - the four marker transactions of block 1 that the node asked for and received again, and
  - one control transaction of block 1 that was never announced or sent over P2P.
The node's mempool is empty. A transaction the node can fill in without asking must therefore
come from the extra ring. The node asks (GETBLOCKTXN) only for what it does not have.

The block itself is invalid (it spends outputs that are already spent); only the reconstruction
step is of interest and that step runs before validation.

Regtest only, one node, one local peer object, no outside connection.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Set NODE_FUNCTIONAL to the test/functional directory of a checkout of the pinned commit.
sys.path.insert(0, __import__("os").environ.get("NODE_FUNCTIONAL", "test/functional"))

from recent_confirmed_filter import RecentConfirmedFilter  # noqa: E402

from test_framework.blocktools import add_witness_commitment, create_block, create_coinbase  # noqa: E402
from test_framework.messages import (  # noqa: E402
    BlockTransactions,
    CBlockHeader,
    HeaderAndShortIDs,
    msg_blocktxn,
    msg_cmpctblock,
    msg_headers,
    msg_sendcmpct,
    tx_from_hex,
)
from test_framework.p2p import p2p_lock  # noqa: E402
from test_framework.util import assert_equal  # noqa: E402

MARKERS = ["first_real_shrincs", "second_output_spent_later", "middle", "last"]


class RecentConfirmedExtraPool(RecentConfirmedFilter):
    def set_test_params(self):
        super().set_test_params()
        self.extra_args[0].append("-debug=cmpctblock")

    def run_test(self):
        assert self.options.out, "--out is needed: the second part reads the marker ids from it"
        super().run_test()
        node = self.nodes[0]
        with open(self.options.out, encoding="utf-8") as f:
            res = json.load(f)
        h1 = res["blocks"][0]["hash"]

        def confirmed_tx(txid):
            return tx_from_hex(node.getrawtransaction(txid, 0, h1))

        for name in MARKERS:
            assert res["markers"][name].get("observed_getdata_after_block"), name
        stale = [confirmed_tx(res["markers"][name]["txid"]) for name in MARKERS]
        control_txid = node.getblock(h1, 1)["tx"][3]
        assert control_txid not in [res["markers"][name]["txid"] for name in MARKERS]
        control = confirmed_tx(control_txid)
        assert_equal(node.getmempoolinfo()["size"], 0)

        peer = node.p2ps[0]
        tip = node.getbestblockhash()
        block = create_block(int(tip, 16), create_coinbase(node.getblockcount() + 1), ntime=node.getblock(tip)["time"] + 1,
                             txlist=stale + [control])
        add_witness_commitment(block)
        block.solve()
        cmpct = HeaderAndShortIDs()
        cmpct.initialize_from_block(block, prefill_list=[0], use_witness=True)
        # The node ignores a compact block from a peer that never sent SENDCMPCT (net_processing.cpp L4797-4800).
        peer.send_and_ping(msg_sendcmpct(announce=False, version=2))
        peer.last_message.pop("getblocktxn", None)
        # A compact block that was not asked for is dropped unless the peer is a high-bandwidth one
        # (net_processing.cpp L4887-4890). Announce the header, wait for the node's request, then answer it.
        peer.send_and_ping(msg_headers([CBlockHeader(block)]))
        peer.wait_until(lambda: any(hsh == block.hash_int for _, hsh in peer.requested), timeout=15)
        with p2p_lock:
            block_request = [t for t, hsh in peer.requested if hsh == block.hash_int]
        peer.send_and_ping(msg_cmpctblock(cmpct.to_p2p()))
        peer.wait_until(lambda: "getblocktxn" in peer.last_message, timeout=15)
        req = peer.last_message["getblocktxn"].block_txn_request
        assert_equal(req.blockhash, block.hash_int)
        asked = req.to_absolute()
        out = {"label": "recent_confirmed_extra_pool", "mempool_size": 0, "compact_block": block.hash_hex,
               "block_tx_order": ["coinbase (prefilled)"] + MARKERS + ["control_never_sent_over_p2p"],
               "getdata_types_for_the_block": block_request, "getblocktxn_indexes": asked}
        self.log.info(json.dumps(out))
        # Only the control transaction (index 5) is missing: the four markers came from the extra ring.
        assert_equal(asked, [len(stale) + 1])

        msg = msg_blocktxn()
        msg.block_transactions = BlockTransactions(block.hash_int, [control])
        peer.send_without_ping(msg)
        time.sleep(3)
        out["node_log"] = [line[28:] for line in self.log_lines(block.hash_hex)]
        out["tip_unchanged"] = node.getbestblockhash() == tip
        for line in out["node_log"]:
            self.log.info(line)
        assert any(f"{len(stale)} txn from mempool (incl at least {len(stale)} from extra pool)" in line for line in out["node_log"]), out["node_log"]
        assert out["tip_unchanged"]
        with open(self.options.out + ".extra.json", "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1)
        self.log.info("RESULT_EXTRA " + json.dumps(out))


if __name__ == "__main__":
    RecentConfirmedExtraPool(__file__).main()
