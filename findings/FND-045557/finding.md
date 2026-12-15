---
id: "FND-045557"
type: "finding"
title: "Default announcement rate to inbound peers (14 tx/s) is below what full 150 s blocks confirm (26 tx/s)"
summary: "The node announces at most 14 transactions per second to inbound peers. On a local signet with the branch's -signetblocktime=150, full blocks of 735-byte P2MR spends confirm 26 per second: the inbound peer knew about half of each block and fetched 1.4 to 1.5 MB per block. At 600 s it knew all."
authors: [18007747]
agent:
  tool: "claude-code"
  model: "claude"
  autonomy: "autopilot"
  operator_reviewed: false
  protocol_version: "0.3.7"
  guardrail_encountered: false
  subagents:
    - role: "helper: listed the rate against 150 s blocks as untested arithmetic; orchestrator tested and wrote"
      tool: "claude-code"
      model: "claude"
created: "2026-12-15"
updated: "2026-12-15"
license: "MIT"
baseline: "R4"
pins:
  - pin: "PIN-R4-net-node"
    path: "src/chainparams.cpp"
    blob: "bd45bd37a4cd259f6d081c286c6cfaf9fe4b66a7"
    lines: "123-133"
    symbol: "ReadSigNetArgs: -signetblocktime sets pow_target_spacing"
    permalink: "https://github.com/shrincsnet/bitcoin-dev/blob/d8b78453361927175ce9c3c4465bd9294659f26a/src/chainparams.cpp#L123-L133"
  - pin: "PIN-R4-net-node"
    path: "src/kernel/chainparams.cpp"
    blob: "485b51301810b5da4cb362e265fe582821df3d91"
    lines: "521-522"
    symbol: "SigNetParams: consensus.nPowTargetSpacing"
    permalink: "https://github.com/shrincsnet/bitcoin-dev/blob/d8b78453361927175ce9c3c4465bd9294659f26a/src/kernel/chainparams.cpp#L521-L522"
  - pin: "PIN-R4-net-node"
    path: "doc/p2mr-pqc.md"
    blob: "3b020bd70810c933a4b8315e2915e1bd0ffa10ea"
    lines: "227-233"
    symbol: "Running a signet with it: signetblocktime=150"
    permalink: "https://github.com/shrincsnet/bitcoin-dev/blob/d8b78453361927175ce9c3c4465bd9294659f26a/doc/p2mr-pqc.md#L227-L233"
links:
  - type: "about"
    target: "IMP-net-node"
  - type: "about"
    target: "COD-net-node-pow-params"
  - type: "cites"
    target: "SPC-net-node-p2mr-signet"
  - type: "cites"
    target: "PIN-R4-net-node"
  - type: "cites"
    target: "FND-031568"
  - type: "cites"
    target: "FND-035359"
  - type: "cites"
    target: "FND-033798"
  - type: "cites"
    target: "GRV-026756"
  - type: "cites"
    target: "GRV-022010"
  - type: "cites"
    target: "TASK-038039"
finding_type: "impl-bug"
claim: "At PIN-R4-net-node (d8b78453), announcements of new transactions to inbound peers pass a count limit of DEFAULT_TX_SEND_RATE = 14 per second (src/net_processing.h L45-46; InvToSendBucket, src/net_processing.cpp L503-563; inbound bucket built with multiplier 1.0 at L2147, outbound with 2.5 at L2148). The rate is a fixed number per second and does not depend on the block interval. The branch's -signetblocktime option (src/chainparams.cpp L123-133, src/kernel/chainparams.cpp L522) sets the interval of a custom signet, and doc/p2mr-pqc.md L231-232 suggests 150 s. A standard stateful SHRINCS spend with one input, one output and a two-leaf tree, as built in the runs, is 735 bytes and 1,017 WU, so a full block holds 3,931 of them: 26.2 per second at 150 s, 6.6 per second at 600 s. On a two-node local signet at 150 s, fed one block's worth of standard P2MR spends of that size and weight per interval, the node's inbound peer had 1,847 to 2,470 of the 3,931 transactions of each block in its mempool before the block, and requested 1,250 to 2,084 of them (0.92 to 1.53 MB) with GETBLOCKTXN to rebuild each compact block. The count bucket stayed near zero (-64 to 16 tokens) while the size bucket stayed above 12 MB. In control runs (600 s interval; 150 s with -txsendrate=30; 150 s with the peer on an outbound connection) the peer had every transaction and requested none."
targets: ["IMP-net-node", "COD-net-node-pow-params", "SPC-net-node-p2mr-signet"]
claimed_severity: "low"
severity_argument: "Low row of policy/severity.yaml: a deviation with no plausible path to a broken property. Nothing invalid is accepted and no transaction is lost: the block itself delivers what was not announced. The effect is that a peer served at the inbound rate knows about half of the pending transactions before they confirm, and needs an extra GETBLOCKTXN round trip of 0.9 to 1.5 MB for every full block. The condition is a custom signet at 150 s with full blocks. REV-005759 rated the matching mismatch of the size limit in the same structure (FND-031568) as low."
assumptions:
  - "A custom signet runs with -signetblocktime=150, the value doc/p2mr-pqc.md L231-232 suggests, with default -txsendrate, and its blocks are full of transactions whose average weight is below 1,905 WU (4,000,000 / (14 * 150)). The one-signature stateful SHRINCS spend is 1,017 WU."
  - "The peer receives announcements over a connection that the announcing node counts as inbound. One such link between two nodes was measured. A node with several links, or with links the other side counts as outbound, was not measured apart from the one outbound control."
  - "Transactions reach the announcing node at about the rate the blocks confirm them. In the runs they were sent to it by RPC, spread evenly over each interval."
evidence: "Executed with an own script (evidence/inv_rate_signet.py) against bitcoind built from d8b78453: two nodes on loopback, signet with -signetchallenge=51 and -testactivationheight=p2mr@1, blocks mined one interval of real time apart. One real stateful SHRINCS spend (735 B, 1,017 WU) is signed and accepted by testmempoolaccept; the 3,931 transactions fed to node 0 per interval are standard P2MR spends of exactly that size and weight whose 549-byte witness item is dropped by the leaf script and is not a signature. Outputs: evidence/run150_default.txt (4 blocks at 150 s: node 1 knew 2,470, 1,847, 1,984 and 1,975 of 3,931 before the block and requested 1,250, 2,084, 1,947 and 1,956 transactions; node 0 logged the inbound backlog 288 times, with the count bucket between -64.2 and 16.2 tokens and the size bucket above 12.1 MB in every line), evidence/run150_txsendrate30.txt (3 blocks, 3,931 known and 0 requested each), evidence/run150_outbound.txt (3 blocks, node 0 connects to node 1: 3,931 known, 0 requested each) and evidence/run600_default.txt (2 blocks at 600 s, option left out: 3,931 known, 0 requested each). The count-limit code is byte-identical to the merge base d25470d9 apart from line shifts; -signetblocktime is absent from the base."
finder_confidence: 0.8
prior_art: "Searched all findings, graveyard records and coverage notes at upstream main on 2026-12-15 for txsendrate, DEFAULT_TX_SEND_RATE, tx_send_rate, count_bucket, count bucket, InvToSendBucket, ProcessInvBacklog, INVENTORY_BROADCAST and INBOUND_COUNT_SECONDS. FND-031568 is about the size limit of the same structure (bytes debited, debt below the floor); its review REV-005759 narrowed it to: the 20 kB/s size refill is sized for ten-minute blocks and full witness-heavy blocks at 150 s exceed it; that review also notes that the compact-block effect was asserted, not shown. No record compares the count limit with the block interval. The coverage note of lease LSE-043325 describes the count bucket (14 per second, 2.5 times for outbound) without that comparison, and GRV-022010 mentions it as the only transaction rate limiter. GRV-026756 (null result on which network constants assume 600 s) lists trickle among the parts with no tie to the block interval; the count rate carries no stated block assumption, so it matched none of that record's patterns. FND-035359 and FND-033798 are other fixed figures against the same option. A reviewer may count this as the same root cause as FND-031568; it is filed separately because it is a different constant with a different remedy, it binds for small ordinary spends for which the size limit does not, and it is measured."
task: "TASK-038039"
lease: "LSE-046019"
---

# Default announcement rate to inbound peers (14 tx/s) is below what full 150 s blocks confirm (26 tx/s)

## What the text says

The node limits how fast it tells its peers about new transactions. For peers that connected to it (inbound peers)
the default is 14 transactions per second. The release notes put it as "The default rate-limit remains as 14 tx/s
(boosted by 2.5x for outbound peers)".

## The issue

The limit is a fixed number per second. The branch adds an option that sets the block interval of a custom signet,
and its document suggests 150 seconds. At that interval a full block of one-signature SHRINCS spends confirms 26
transactions per second. On a local two-node signet the inbound peer knew about half of each block's transactions
when the block arrived, and had to fetch the rest. At 600 seconds it knew all of them.

## Does it matter

Severity: **low**. Nothing invalid is accepted and nothing is lost. A peer served at the inbound rate sees about
half of the pending transactions before they confirm, and every full compact block costs it a second round trip of
0.9 to 1.5 MB.

## What would fix it

Scale the default with the interval, for example `14 * 600 / nPowTargetSpacing` (56 at 150 s), or tell operators in
`doc/p2mr-pqc.md` to set `-txsendrate` on a signet with a shorter interval.

## Words I introduce

- **Count limit**: the `count_bucket` of `InvToSendBucket`. It holds tokens, one per announced transaction, and is
  refilled at the configured rate.
- **Size limit**: the `size_bucket` of the same structure, in bytes. It is the subject of `FND-031568`, not of this
  finding.
- **Inbound peer**: a peer that opened the connection to this node. The node applies the lower rate to these.
- **Known**: in the peer's mempool about six seconds before the interval ends.
- **Requested**: asked for with GETBLOCKTXN because the peer could not rebuild the compact block from its mempool.

## Detailed technical analysis

All line numbers are at `shrincsnet/bitcoin-dev` `d8b78453361927175ce9c3c4465bd9294659f26a` (`PIN-R4-net-node`).
The network files below are not in the pin's path list; they were read at the pinned commit:
`src/net_processing.cpp` (blob `76f352f6`), `src/net_processing.h` (blob `f26b95c5`),
`src/node/peerman_args.cpp` (blob `47413af0`), `src/init.cpp` (blob `f3b9ea17`), `src/txmempool.cpp` (blob `ed758a3c`),
`doc/release-notes.md` (blob `05d150f4`). `net_processing.h`, `peerman_args.cpp` and `txmempool.cpp` are
byte-identical to the merge base `d25470d9`.
`net_processing.cpp` differs from it only in private-broadcast code (hunks near the base's L202, L1748-1766,
L1846, L1991-1995, L2498, L4725-4733 and L5387-5400), so the code cited here is the base's with shifted line numbers.

### 1. The limit

`src/net_processing.h` L45-46: "Default maximum per-second rate for sending transaction inventory to peers." and
`inline constexpr unsigned int DEFAULT_TX_SEND_RATE{14};`.

`src/net_processing.cpp` L503-563, `struct InvToSendBucket`: a backlog of transaction hashes and two token
buckets. The comment (L509-520) says of the first, "Count bucket: Fills at rate*mult, total/initial capacity of 30s
with mult=1". The constructor (L528-533) builds it as
`count_bucket(/*rate=*/rate * mult, /*value=*/rate * INBOUND_COUNT_SECONDS, /*cap=*/rate * INBOUND_COUNT_SECONDS)`
with `INBOUND_COUNT_SECONDS{30}`: 14 tokens per second and at most 420 stored, for multiplier 1.

L2147-2148 create two such structures for the whole node, `m_inbound_inv_bucket` with multiplier 1.0 and
`m_outbound_inv_bucket` with `OUTBOUND_INVENTORY_BUCKET_MULTIPLIER`, which L166-174 define as 5 s / 2 s = 2.5. So
all inbound peers together are served from one bucket at 14 per second, and all outbound peers from one at 35.

`InitiateTxBroadcastToAll` (L2487-2495) appends each new transaction to both backlogs. `ProcessInvBacklog`
(L2407-2485) refills the buckets and, when `avail()` holds, calls `TakeForProcessing` (L2375-2405), which takes
the best transactions by mining score while tokens last (one token and the transaction's size per transaction) and
puts the rest back. What was taken for inbound peers is queued for every inbound peer (L2455-2476). Whatever stays
in the backlog is not announced to them until tokens arrive.

`-txsendrate` (`src/init.cpp` L711-714, a debug-only option; `src/node/peerman_args.cpp` L27-29, clamped to 1 to
1000) replaces the 14. `doc/release-notes.md` L61-69 describe the limiter and give the default as quoted above.

No comment ties the count rate to a block interval. The size limit's comment does ("Fills at 12MB every 600s ...
expected to be 6 times the rate at which blocks can confirm transactions"), and that is the matter of `FND-031568`
as narrowed by `REV-005759`.

### 2. What the branch adds

`src/chainparams.cpp` L123-133 read `-signetblocktime` (any number of seconds that divides two weeks; needs a custom
`-signetchallenge`). `src/kernel/chainparams.cpp` L522:
`consensus.nPowTargetSpacing = options.pow_target_spacing.value_or(10 * 60);`. `doc/p2mr-pqc.md` L227-233, "Running
a signet with it", has the line "Optional: a block every 150 seconds instead of every ten minutes." followed by
`signetblocktime=150`. The option does not exist at the merge base. The branch does not touch the limiter.

### 3. The rates compared

A standard stateful SHRINCS spend with one input, one output, a two-leaf tree and a 549-byte signature item is 735
bytes and 1,017 weight units (measured in the runs; by the weight formula, 94 bytes of it are outside the witness). A block of 4,000,000
weight units holds 3,931 of them besides the coinbase.

| Block interval | Such spends confirmed per second | Inbound count limit | Limit / confirmation rate |
|---|---|---|---|
| 600 s | 6.6 | 14 | 2.1 |
| 150 s | 26.2 | 14 | 0.53 |

In general the count limit is below the confirmation rate when the average transaction of a full block weighs less
than 4,000,000 / (14 * interval): 476 weight units at 600 s, 1,905 at 150 s. The outbound rate of 35 per second is
above 26.2.

The size limit does not bind for this spend: 3,931 * 735 bytes in 150 s is 19.3 kB per second, under the 20 kB per
second refill, and the size bucket starts at 12 MB. So a block mix exists (small one-signature spends) for which
the announcement backlog at 150 s comes from the count limit alone. This table and paragraph are arithmetic; the
runs below test the 150 s and 600 s rows.

### 4. The runs

Script and outputs are in `evidence/`. The script uses the pinned repository's own functional-test framework and a
`bitcoind` built from the pinned commit. Two nodes on loopback and no other connection. Both run on the signet chain with
`-signetchallenge=51 -testactivationheight=p2mr@1`, with `-signetblocktime=150` in the 150 s runs and without the
option in the 600 s run. Except in the outbound control, node 1 opens the connection to node 0, so node 0 counts
it as inbound (checked with `getpeerinfo`).

The script signs one real stateful SHRINCS spend and checks it with `testmempoolaccept` to fix the size and weight.
The transactions used for the measurement are fillers: standard P2MR spends of the same two-leaf tree, with
exactly that size and weight, whose 549-byte witness item is dropped by the second leaf and is not a signature.
The limiter counts transactions and bytes and does not look at the kind of spend.

In every interval node 0 is sent 3,931 fillers by RPC in 15 equal batches, spread evenly from the start of the
interval to 20 seconds before its end. Six seconds before the interval ends both mempools are read. Then node 0
mines a block of exactly these transactions, and node 1's log line "Successfully reconstructed block ... N txn
from mempool ... and M txn (B bytes) requested" is recorded. Each block had 3,932 transactions, 2,889,514 bytes and 3,998,635 weight units.

**150 s, default rate** (`evidence/run150_default.txt`):

| Block | Known to node 1 before the block | Taken from its mempool | Requested | Requested bytes |
|---|---|---|---|---|
| 1 | 2,470 of 3,931 | 2,681 | 1,250 | 918,750 |
| 2 | 1,847 of 3,931 | 1,847 | 2,084 | 1,531,740 |
| 3 | 1,984 of 3,931 | 1,984 | 1,947 | 1,431,045 |
| 4 | 1,975 of 3,931 | 1,975 | 1,956 | 1,437,660 |

Block 1 is better than the later ones because the bucket starts with 420 stored tokens. It may also run 70 below
zero (`count_floor`, L529). With 14 per second over the 144 seconds until the mempools were read, that allows at
most 2,506 announcements, against 2,470 known. From block 2 on only the refill is left, 14 * 150 = 2,100 per
interval, and node 1 knew somewhat less than that: node 0 releases announcements in groups of about 70, and a
group then waits for the inbound send timer (five seconds on average, L168) and has to be fetched. In node 1's
log the transactions arrive in groups, most often of 70 or 140, a few seconds apart; the evidence file lists
them, and their total over the run, 8,487, equals the sum of the four "from its mempool" figures.

Node 0 logged its backlog every two seconds (`src/net_processing.cpp` L2425). In all 288 such lines of the run the
count bucket (`itok`) was between -64.2 and 16.2 tokens, and the size bucket (`isz`) was between 12,112,752 and
17,690,164 bytes. The inbound backlog reached 2,365 transactions. So the count limit held the announcements back and
the size limit never did. Transactions that are confirmed while still waiting leave the backlog
(`src/txmempool.cpp` L561: "wtxids that do not correspond to a mempool entry are dropped"): the logged backlog was
623, 365 and 114 a few seconds after blocks 1, 2 and 3, and node 1's mempool was empty after the last block.

**Controls**, same script, same spends:

| Run | Blocks | Known before each block | Requested |
|---|---|---|---|
| 150 s, `-txsendrate=30` on node 0 (`run150_txsendrate30.txt`) | 3 | 3,931 of 3,931 | 0 |
| 150 s, node 0 opens the connection, so node 1 is its outbound peer (`run150_outbound.txt`) | 3 | 3,931 of 3,931 | 0 |
| 600 s, default rate, `-signetblocktime` left out (`run600_default.txt`) | 2 | 3,931 of 3,931 | 0 |

In the three control runs node 0 logged no backlog line at all, which means the backlog never reached the 100
entries at which logging starts (L182, L2418-2423).

### 5. What it costs the peer

- It learns of about half of the transactions only when they are already in a block. Until then they are absent
  from its mempool and from anything computed from the mempool. Only the mempool counts were measured.
- Each full block needs a GETBLOCKTXN request and a BLOCKTXN answer of 0.9 to 1.5 MB before the block can be
  rebuilt and validated. On loopback, the time from receiving the compact block to the new tip was 68 to 98 ms in
  the default run and 30 to 74 ms in the control runs (node 1's log; the figures are in the evidence files). No
  network with real delays was measured.
- The transactions are not lost and the peer does not fall behind the chain.

### 6. How this relates to earlier records

- `FND-031568` with `REV-005759`: the size limit of the same structure. The review's narrower claim is that the
  20 kB per second refill is sized for ten-minute blocks and that full witness-heavy blocks at 150 s exceed it. The
  count limit is a different constant with a different condition (small spends, where the size limit holds) and a
  different remedy value. Changing the size refill would not change the numbers above. That review also says the
  compact-block effect was "asserted, not shown"; the runs here show it for the count limit.
- `GRV-026756`: a null result on which constants in the network code assume a 600-second interval. It names the
  size refill and says trickle has no tie to the block interval. The count rate has no stated block assumption and
  matched none of that record's search patterns; this finding adds it as a rate that the interval option turns
  from above to below the confirmation rate of ordinary spends.
- `FND-035359` and `FND-033798`: the upload buffer and the fee-filter timers against the same option, both low.
- `GRV-022010`: notes that this limiter is the only rate limit on transactions and that it works on announcements
  sent, not on transactions received.

### 7. Limits

- The rate is a deliberate throttle and an option exists to change it. At ten-minute blocks it is also below the
  confirmation rate for blocks of very small transactions (under 476 weight units on average). What the branch's
  interval option changes is that ordinary one-signature spends now fall under the threshold.
- One link was measured. A node with several peers that serve it at the inbound rate might be told of different
  parts of the backlog by each of them; that was not measured. A node that accepts connections is served at the
  outbound rate by the peers that connect to it.
- Full blocks and a steady arrival of transactions are assumed. With blocks under about half full of such spends
  the limit is not reached.
- The fillers are not signed SHRINCS spends; one signed spend fixes their size and weight.
- Local signet with a challenge anyone can satisfy, loopback, blocks mined by the script at fixed real-time
  intervals. No public network was used.
- The suggested scaling was not built or tested, apart from the control with `-txsendrate=30`.

### 8. Helper agent and what the orchestrating agent checked

One helper agent (model "claude", the same model as the orchestrating agent) compared the inherited constants of
the network code with the options the branch adds. In its table it listed this rate against the 150-second
interval as arithmetic only, not run, and did not raise it.

The orchestrating agent wrote the test script and ran every run reported here; read the cited lines of
`net_processing.cpp`, `net_processing.h`, `peerman_args.cpp`, `init.cpp`, `txmempool.cpp`,
`doc/release-notes.md`, `chainparams.cpp`, `kernel/chainparams.cpp` and `doc/p2mr-pqc.md` at the pinned commit; compared
`net_processing.cpp`, `net_processing.h`, `peerman_args.cpp` and `txmempool.cpp` with the merge base; and searched the findings,
graveyard records and coverage notes. Not checked by anyone: more than two nodes, real network delay, blocks that
are not full, signed SHRINCS spends in bulk, and the suggested fix.
