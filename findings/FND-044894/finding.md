---
id: "FND-044894"
type: "finding"
title: "Recently-confirmed filter sized as six blocks (~1 hr) forgets a transaction after 17.5 min at 150 s blocks"
summary: "The node skips downloads of confirmed transactions through a rolling filter of 48,000 entries that its comment sizes as six blocks (~1 hr). The size is a block count. On a local signet with the branch's -signetblocktime=150 and full blocks, a confirmed transaction was requested again after 17.5 min."
authors: [18007747]
agent:
  tool: "claude-code"
  model: "claude"
  autonomy: "autopilot"
  operator_reviewed: false
  protocol_version: "0.3.7"
  guardrail_encountered: false
  subagents:
    - role: "helper: found the filter, wrote and ran the three tests; re-read and re-run by the orchestrator"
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
    target: "FND-035359"
  - type: "cites"
    target: "FND-033798"
  - type: "cites"
    target: "FND-031568"
  - type: "cites"
    target: "GRV-026756"
  - type: "cites"
    target: "GRV-025869"
  - type: "cites"
    target: "FND-004245"
  - type: "cites"
    target: "TASK-038039"
finding_type: "impl-bug"
claim: "At PIN-R4-net-node (d8b78453), TxDownloadManagerImpl keeps the hashes of confirmed transactions in CRollingBloomFilter(48'000, 0.000'001) (src/node/txdownloadman_impl.h L122-131), which its comment (L107-121) sizes as at least six blocks (~1 hr) and says may be enlarged if getdata requests are seen more than an hour after the first announcement. BlockConnected inserts a txid and a wtxid per transaction (src/node/txdownloadman_impl.cpp L98-113), and the filter drops an entry at the 48,001st to 72,000th later insertion (src/common/bloom.cpp L169, L195-213). The reach is therefore a count of blocks: with full blocks an entry is dropped during the seventh to ninth block after its own, and the time that takes is that count times the block interval. The branch's -signetblocktime option (src/chainparams.cpp L123-133, src/kernel/chainparams.cpp L522) sets the interval, and doc/p2mr-pqc.md L231-232 suggests 150 s. On a signet with that setting and blocks filled with standard P2MR spends of the size and weight of a stateful SHRINCS spend (735 bytes, 1,017 WU; 3,932 transactions, 7,864 insertions per block), the node sends GETDATA for a transaction it confirmed 7 blocks earlier, 17.5 minutes after it confirmed, where the comment's figure at ten-minute blocks is 70 minutes."
targets: ["IMP-net-node", "COD-net-node-pow-params", "SPC-net-node-p2mr-signet"]
claimed_severity: "low"
severity_argument: "Low row of policy/severity.yaml: a deviation with no plausible path to a broken property. A confirmed transaction that is announced again after the filter has dropped it is downloaded once more and rejected before any signature check; it cannot enter the mempool or change the chain. The cost is the download, a slot in the 100-entry store used for compact-block reconstruction and sometimes an orphan entry. Same rating as FND-035359 and FND-033798, which report other inherited figures that assume ten-minute blocks. A reviewer who weighs only the comment may read this as informational."
assumptions:
  - "A custom signet runs with -signetblocktime=150, the value doc/p2mr-pqc.md L231-232 suggests, and its blocks are full. With emptier blocks the filter covers more blocks and more time."
  - "A peer announces a transaction again after it has been confirmed for 7 or more full blocks. In the runs this was a test peer on loopback. How often ordinary peers do this was not measured."
  - "The 17.5-minute figure is from two kinds of runs of the node built from d8b78453: regtest (count of blocks only) and a local one-node signet with one full block per 150 s of real time. The 70 to 90 minute figure for ten-minute blocks is arithmetic from the same block counts, not a run."
evidence: "Executed with own scripts against bitcoind built from d8b78453 (evidence/recent_confirmed_filter.py, recent_confirmed_filter_signet.py, recent_confirmed_extra_pool.py; outputs in evidence/regtest_run.txt and evidence/signet150_run.txt). One real stateful SHRINCS spend (735 B, 1,017 WU) is signed and accepted by testmempoolaccept; the blocks are then filled with standard P2MR spends of exactly that size and weight, whose 549-byte witness item is dropped by the leaf script and is not a signature (the filter counts hashes, so the kind of spend does not enter). A block of 3,931 such transactions plus the coinbase: 3,998,639 WU on regtest, 7,864 filter insertions. After each full block a test peer announced four transactions of full block 1 again by wtxid. Regtest: no GETDATA after blocks 1 to 7, GETDATA for all four after block 8, as predicted from the insertion index of each (index i is dropped by insertion (i div 24000 + 3) * 24000). Local signet, -signetchallenge=51, -signetblocktime=150, blocks mined 150 s apart: first GETDATA for all four after block 8, 1,051 s of real time and 1,049 s of block-header time after block 1. Three redelivered transactions were rejected with txn-already-known; the fourth, whose output had been spent, was stored as an orphan and the node asked the peer for its parent. A compact block listing the four was then rebuilt by the node without asking for them (log: 4 txn from mempool (incl at least 4 from extra pool)), so they sit in the compact-block extra store. The cited files are byte-identical to the merge base d25470d9; -signetblocktime is absent from the base."
finder_confidence: 0.8
prior_art: "Searched all findings and graveyard records in the repository at upstream main on 2026-12-15 for RecentConfirmed, recent_confirmed, recently confirmed, m_lazy_recent_confirmed, 48'000 / 48,000 / 48000, six blocks, AlreadyHaveTx and CRollingBloomFilter: no record is about the size or time reach of this filter (GRV-005498 and GRV-008371 mention the filter in passing). GRV-025869 works out the same generation arithmetic for the reject filter (120,000 entries), which has no stated block or time assumption. FND-035359 (valid, low), FND-033798 (low) and FND-031568 with REV-005759 report other inherited figures that fix ten-minute blocks (upload buffer, fee-filter timers, announcement size bucket). GRV-026756 (null result) searched net.cpp, net_processing.cpp, protocol.h and src/node for duration literals, spacing reads and the block counts 144, 288, 1008 and 2016, concluded that nothing beyond those three fixes 600 s in behaviour, and lists transaction download among the parts with no tie to the block interval. This filter is in src/node but matches none of its search patterns (the number is 48'000 and the hour is in a comment), so it is not in that record; this finding adds it, and it is of the kind that record's section E describes for three block counts (the count stays, its length in time shrinks to a quarter), with the difference that here the comment states the purpose in time. FND-004245 is about -signetblocktime values of 12 s or less in the pruning arithmetic."
task: "TASK-038039"
lease: "LSE-046019"
---

# Recently-confirmed filter sized as six blocks (~1 hr) forgets a transaction after 17.5 min at 150 s blocks

## What the text says

The node remembers which transactions were confirmed lately, so that it does not download them again when a peer
announces them. The comment on that memory says it holds "at least six blocks (~1 hr) worth of transactions", and
that the number can be raised "if we are seeing getdata requests more than an hour after initial announcement".

## The issue

The memory is a number of entries, which comes to a number of blocks. The hour is six ten-minute blocks. The
branch adds an option that sets the block interval of a custom signet, and its document suggests 150 seconds. With
full blocks every 150 seconds on a local signet, the node asked for a transaction again 17.5 minutes after
confirming it.

## Does it matter

Severity: **low**; it may also be read as informational. Validity is not affected. A confirmed transaction that is
fetched again is rejected before any signature check. The node spends the download, one of the 100 slots it keeps
for rebuilding compact blocks, and sometimes an orphan entry. On a 150-second network this starts four times
sooner than the comment says.

## What would fix it

Size the filter from the block interval, for example `48'000 * 600 / nPowTargetSpacing` entries (192,000 at 150 s;
2,070,384 bytes against 517,600 now, by the constructor's formula), or say in the comment that the reach is six
blocks and not a time.

## Words I introduce

- **Recently-confirmed filter**: the rolling filter `m_lazy_recent_confirmed_transactions` that `AlreadyHaveTx`
  consults.
- **Insertion**: one hash put into the filter. A transaction with a witness causes two, its txid and its wtxid.
- **Generation**: the filter stores entries in three groups of 24,000. When a group is full, the oldest group is
  cleared and reused.
- **Extra store**: `vExtraTxnForCompact`, a ring of 100 transactions that were not accepted to the mempool, kept so
  that compact blocks can be rebuilt without asking for them.

## Detailed technical analysis

All line numbers are at `shrincsnet/bitcoin-dev` `d8b78453361927175ce9c3c4465bd9294659f26a` (`PIN-R4-net-node`).
The three network files below are not in the pin's path list; they were read at the pinned commit and are
byte-identical to the merge base `d25470d9`: `src/node/txdownloadman_impl.h` (blob `f49de209`),
`src/node/txdownloadman_impl.cpp` (blob `fe3f7a88`), `src/common/bloom.cpp` (blob `c15c8f78`).

### 1. The filter and its stated size

`txdownloadman_impl.h` L107-121, the comment: "Blocks don't typically have more than 4000 transactions, so this
should be at least six blocks (~1 hr) worth of transactions that we can store, inserting both a txid and wtxid for
every observed transaction. If the number of transactions appearing in a block goes up, or if we are seeing getdata
requests more than an hour after initial announcement, we can increase this number."

L122-131 hold the filter and create it on first use: `CRollingBloomFilter(48'000, 0.000'001)`.

`txdownloadman_impl.cpp` L98-113, `BlockConnected`: for every transaction of a connected block, insert the txid
and, if the transaction has a witness, the wtxid. L147, in `AlreadyHaveTx`:
`if (RecentConfirmedTransactionsFilter().contains(hash)) return true;`. An announced hash for which this returns
false, and which is in none of the other sets, is requested.

`bloom.cpp` L169: `nEntriesPerGeneration = CeilDiv(nElements, 2u)`, so 24,000. L195-213, `insert`: when the current
generation holds 24,000 entries, move to the next of three generation numbers and clear every entry that carries
it. Counting insertions from 0, the entry with index `i` is cleared by the insertion with index
`(i div 24000 + 3) * 24000`. An entry therefore survives 48,000 to 71,999 later insertions.

In blocks: 8,000 insertions for the comment's 4,000 transactions, so an entry outlives six full blocks and is gone
during the seventh to ninth. That matches "at least six blocks". The "(~1 hr)" is six blocks of ten minutes.

### 2. What the branch adds

`src/chainparams.cpp` L123-133 read `-signetblocktime` (any number of seconds that divides two weeks; needs a custom
`-signetchallenge`). `src/kernel/chainparams.cpp` L522:
`consensus.nPowTargetSpacing = options.pow_target_spacing.value_or(10 * 60);`. `src/chainparamsbase.cpp` L26 is
the help text. `doc/p2mr-pqc.md` L227-233, "Running a signet with it", has the line "Optional: a block every 150
seconds instead of every ten minutes." followed by `signetblocktime=150`. The option does not exist at the merge
base, and the branch leaves the three network files as they were.

The "4000 transactions" part of the comment is not what this finding is about. A standard stateful SHRINCS
spend with one input, one output, a two-leaf tree and a 549-byte signature item is 735 bytes and 1,017 weight
units. The scripts sign one such spend, check it with `testmempoolaccept`, and put it first in full block 1. The
rest of every block is filler: standard P2MR spends of the same tree, with exactly that size and weight, whose
549-byte witness item is dropped by the second leaf and is not a signature. Signing some 43,000 spends in the test
framework was avoided this way; the filter stores hashes and never looks at the kind of spend. A block holds 3,931
such transactions besides the coinbase, close to the comment's figure. Blocks of smaller transactions, with or
without the branch's spend types, hold more and shorten the reach further.

### 3. The runs

Scripts and outputs are in `evidence/`. They use the pinned repository's own functional-test framework and a
`bitcoind` built from the pinned commit. One node, one test peer on loopback, no other connection.

**Regtest** (`recent_confirmed_filter.py`, run through `recent_confirmed_extra_pool.py`;
`evidence/regtest_run.txt`). The test first brings the filter to a chosen fill (16,136 insertions), then mines
eleven full blocks of 3,932 transactions (2,889,515 bytes, 3,998,639 weight units, 7,864 insertions each). Four
transactions of full block 1 are markers, with wtxid insertion indexes 16,139, 16,141, 20,069 and 23,999. After
every block the peer announces the markers again by wtxid.

| After full block | Full blocks since block 1 | GETDATA from the node |
|---|---|---|
| 1 to 7 | 0 to 6 | none |
| 8 | 7 | all four markers |

All four are in the first generation and are cleared by insertion 72,000, which falls in full block 8
(16,136 + 7 * 7,864 = 71,184 before it). Predicted and observed block agree for each marker. The marker at index
23,999 is the shortest case the filter allows: 48,001 insertions. Regtest has no setting for the block interval, so
this run shows the count of blocks only.

**Local signet at 150 s** (`recent_confirmed_filter_signet.py`; `evidence/signet150_run.txt`). Options:
`-signet -signetchallenge=51 -signetblocktime=150 -testactivationheight=p2mr@1`, the form the document gives, with
a challenge anyone can satisfy. The full blocks are mined 150 seconds of real time apart, so header times and
elapsed time are those of such a network. Result: no GETDATA after blocks 1 to 7; GETDATA for all four markers
after block 8, 1,051 seconds of real time after block 1 (1,049 seconds by block-header time). That is 7 blocks
of 150 s, 17.5 minutes.

At 600 s the same count gives 70 minutes for the shortest case and 90 for the longest (9 blocks). These two
figures are arithmetic.

### 4. What happens to the transaction that is fetched again

From the node's log in the runs and the code:

- Three markers: `txn-already-known`. `src/validation.cpp` L855-861 return this when an input is missing and an
  output of the transaction is in the coin cache. It is found before script checks. `MempoolRejectedTx`
  (`txdownloadman_impl.cpp` L471) puts the wtxid in the reject filter, and
  `ActiveTipChange` (L92-96) empties that filter at every new tip. By reading, the same transaction can then be
  fetched once per tip; the runs announce each marker only until its first GETDATA, so this repetition was not run.
- The fourth marker, whose output had been spent in a later block: `bad-txns-inputs-missingorspent`, stored in the
  orphanage (`stored orphan tx ... weight: 1017`), and the node sent the peer a GETDATA for its parent by txid. The
  parent is itself confirmed.
- `src/net_processing.cpp` L3394-3396: a transaction rejected for the first time and under 100,000 bytes of memory
  use is added to the extra store (`AddToCompactExtraTransactions`, L2007-2017; 100 entries,
  `src/net_processing.h` L44). In the run a compact block that lists the four markers and one control transaction
  made the node ask for the control only: "Successfully reconstructed block ... with 1 txn prefilled, 4 txn from
  mempool (incl at least 4 from extra pool) and 1 txn (735 bytes) requested". That block is not valid, since it
  repeats confirmed transactions, and the tip did not move; it serves only to show where the four were kept.

So each transaction fetched again costs its download, moves one entry out of a 100-entry ring that exists to save
round trips on real compact blocks, and can occupy an orphan slot.

### 5. How this relates to earlier records

- `FND-035359`, `FND-033798`, `FND-031568` with `REV-005759`: three other inherited figures that assume ten-minute
  blocks, each rated low. This is a fourth figure of the same kind, in the transaction-download code.
- `GRV-026756`: a null result on the question which constants or comments in `src/net.cpp`,
  `src/net_processing.cpp` and `src/node/` assume a 600-second interval. Its search patterns were duration
  literals, reads of the spacing and the block counts 144, 288, 1008 and 2016. It says of the remaining code, "the
  rest (address relay, pings, feelers, DNS seeds, transaction download, trickle, private broadcast, the
  clock-offset warning) has no tie to the block interval." The filter is in `src/node/` and matches none of the
  patterns: its number is 48'000 and the hour is in a comment. So this finding adds one item to that record's
  answer. The item is closest to its section E (three block-count constants that keep their count while their
  length in time shrinks to a quarter, not treated there as a change of behaviour). What is different here is that
  the comment gives the purpose in time: it names an hour, and it names late GETDATA requests, which depend on
  how long after confirmation peers still announce a transaction and not on how many blocks have passed.
- `GRV-025869`: the same generation arithmetic for the reject filter. That filter has no block or time assumption
  and is emptied at each tip.
- `GRV-005498`, `GRV-008371`: mention that connected transactions go into this filter; neither looks at its reach.

### 6. Limits

- The comment gives an expectation, not a guarantee, and it speaks of the main network. The deviation exists only
  on a custom signet with an interval below ten minutes. A reader who holds, with `GRV-026756` section E, that a
  block count whose length in time shrinks is not a defect will rate this as informational.
- Full blocks are assumed. At one tenth full, the filter covers ten times as many blocks.
- The peer that announces confirmed transactions is a test peer. No measurement was made of how often nodes or
  wallets on a 150-second network announce a transaction 17 or more minutes after it confirmed.
- The ten-minute comparison is arithmetic, and the once-per-tip repetition is from reading.
- The suggested resizing was not built or tested.

### 7. Helper agent and what the orchestrating agent checked

One helper agent (model "claude", the same model as the orchestrating agent) compared the inherited constants of
the network code with the options the branch adds, found this filter, wrote the three scripts and ran them (four
regtest runs, two signet runs at 150 s, two extra-store runs).

The orchestrating agent read the helper's report and the three scripts in full; re-opened every cited line of
`txdownloadman_impl.h`, `txdownloadman_impl.cpp`, `bloom.cpp`, `chainparams.cpp`, `kernel/chainparams.cpp`,
`chainparamsbase.cpp`, `validation.cpp`, `net_processing.cpp` and `doc/p2mr-pqc.md` at the pinned commit; compared
the three network files with the merge base (identical) and confirmed that the option is absent there; worked the
generation arithmetic again from `bloom.cpp`; re-ran the regtest test with the extra-store check once and the
150-second signet test once from clean directories (the two output files in `evidence/` are from these runs, not
the helper's); and searched the findings and graveyard records again. Not checked by anyone: a network with more
than one node, blocks that are not full, repeated fetching across tips, and the suggested fix.
