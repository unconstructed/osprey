# guard-mix-stocks (study S3)

Does S2's drop guard pass the stock gates on a 60% stock / 40% T-bill mix, against a plain 60/40?

- Plan: [PLAN.md](PLAN.md), FROZEN 2026-12-15 (owner: "Yes to all four", M1).
- Data: 1976 on, snapshot `d5c95c2ed84803df`.
- Validate-window looks used: 0. Test window: not opened.

## Status

- Run 0 (2026-12-15, commit `8f5de94`): **NOT A CANDIDATE**, failed G6 (strict DSR 0.941) and PBO (0.30); every
  other gate held. [RESULTS.md](RESULTS.md). Validate look not earned; 2015-2019 unread.
