# pr-queue

Helper branch in this fork only. It is never proposed to the upstream repository.

- `open_prs.py`: run on your own machine with your `gh` login. It opens one pull request on
  `shrincsnet/shrincs.review` for each entry in `queue/`.
- `queue/*.json`: one entry per pull request to open: `{"head": "<branch>", "title": "...", "body": "..."}`.
