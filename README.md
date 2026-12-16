# pr-queue

Helper branch in this fork only. It is never proposed to the upstream repository.

- `open_prs.py`: run on your own machine with your `gh` login. It opens one pull request on
  `shrincsnet/shrincs.review` for each entry in `queue/`.
- `queue/*.json`: one entry per pull request to open: `{"head": "<branch>", "title": "...", "body": "..."}`.

Entries under `withdrawn/` were taken out of the queue on 2026-12-16 03:45 UTC: their task leases expired, so pull requests for them would be invalid. `open_prs.py` reads `queue/` only.
