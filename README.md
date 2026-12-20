# Osprey - Strategy Lab

This is where our trading strategies are built, simulated at scale, validated against overfitting and luck, and approved. Approved strategies are exported as pinned configs. They run in production as NautilusTrader strategy nodes on paper "model accounts". Nothing in this repo ever places a real order.

[AGENTS.md](AGENTS.md) calls this repo the Strategy Lab (`strategy-lab`). This checkout is named `osprey`. The readers are the owner and the agent team (the role files in `.claude/agents/`).

## Status

> [!IMPORTANT]
> - **Milestones** (AGENTS.md): 1 (data) and 2 (costs, the Nautilus runner) are done. 0 stays open for TESTING.md 5.4 (mutation testing beyond `lab/validation/`) and 5.5 (the full demo rerun). 3 is in progress: the multi-asset Nautilus runner is built, for any assets with stock costs since 2026-12-14 ([report](reports/milestone3/2026-12-14-any-assets.md)); the three launch strategies are not. 4 and 5 are not started.
> - **No strategy is approved.** Crypto studies in `research/` (scouting, mostly on the reference engine): dip-timing, rebalance-steady, trend-steady, vol-steady, downvol-steady and blend-steady (trend, a BTC/ETH tilt and risk sizing blended) found NO EDGE; momentum-bold was NOT A CANDIDATE; hold-mix-cap, protect-gains, buy-the-dip and keep-risk-steady suggested (or declined to suggest) starting values for customer tools.
> - **Stocks** (on NautilusTrader): trend-switch-stocks (S1), drop-guard-stocks (S2) and guard-mix-stocks (S3) were NOT A CANDIDATE, and S3's final exam failed its first look; factor-blend-stocks (value, momentum and profitability funds in equal thirds) passed every US check for 1993-2014 but failed the same check abroad, so NO EDGE; the plain stock mixes for the five levels are sized (`research/stock-mixes/RESULTS.md`) and the app launched with them (2026-12-16). Research continues from [research/BACKLOG.md](research/BACKLOG.md).
> - Live status: [dashboard/index.html](dashboard/index.html) (open it in a browser from your clone).

## How it works

```mermaid
flowchart TD
    A["Historical data: Kraken, Binance, Coinbase"] --> B["Nautilus data catalog + SNAPSHOT.json"]
    B --> C["Strategies in strategies/"]
    C --> D["Nautilus backtests, costs always on"]
    D --> E["Parameter search: Optuna, walk-forward objective"]
    E --> F["Validation: CPCV, DSR, PBO, Monte Carlo"]
    F --> G["Audit gates (backtest-auditor)"]
    G --> H["Final test window, run once"]
    H --> I["Paper model account, at least 4 weeks"]
    I --> J{"Owner approves?"}
    J -->|yes| K["Export: exports/name/config.yaml (risk-officer)"]
```

- `data-engineer` builds the data catalog and measures costs.
- `quant-researcher` and `ml-researcher` build strategies and prediction models.
- `backtest-auditor` runs the validation gates and opens the test window once per strategy.
- `risk-officer` sets drawdown budgets and writes the export.
- Paper model accounts run in the production app, not in this repo.
- **The owner approves production. No agent approves its own work.**

## Quick start

Machine setup (uv, Python 3.13, the NautilusTrader reference clone) is in [HOWTO: Set up your machine](HOWTO.md#set-up-your-machine).

```bash
uv sync                                                    # install everything in pyproject.toml
uv run python -c "import nautilus_trader as nt; print(nt.__version__)"   # must start with "2."
uv run pytest -m "not slow" -n auto                        # quick tier (every change)
uv run pytest -n auto --cov --cov-branch                   # full tier with coverage (before merging)
uv run python scripts/demo.py --trials 150 --workers 4     # end-to-end demo on synthetic data
python3 scripts/build_dashboard.py                         # rebuild dashboard/index.html
```

Then **start with [TESTING.md section 5](TESTING.md#5-open-work-in-order). It is the first work order.** Finish it before building anything new.

## Where to find what

Module by module, what is built: [AGENTS.md: Starter code](AGENTS.md#starter-code-already-built-and-tested) and "Built since the starter code". Milestones, repo layout and the hard rules are in [AGENTS.md](AGENTS.md); they are not repeated here. In short: no trading, no secrets, NautilusTrader for every result that counts, no look-ahead, fixed splits, costs always on, every trial logged, spot only, ask the owner before anything that costs money or changes `config/`.

## Documentation

| Document | Read it for |
|---|---|
| [HOWTO.md](HOWTO.md) | How to do each task, and whether it can be done yet |
| [AGENTS.md](AGENTS.md) | The owner's instructions: pipeline, data, costs, splits, risk levels, gates, roles, milestones, commands |
| [TESTING.md](TESTING.md) | Testing standard, bug log, open test work (the first work order), definition of done |
| [dashboard/README.md](dashboard/README.md) | What the dashboard shows and how to rebuild it |
| [research-methods.md](research-methods.md) | Why the pipeline looks the way it does: mass simulation, validation, prediction models |
| [docs/app/README.md](docs/app/README.md) | The Osprey app plan: features, product, technical, business, repositories |
| [docs/stocks/phase-0.md](docs/stocks/phase-0.md) | The stock research rules the owner approved (2026-12-12) |
| [docs/testing-history.md](docs/testing-history.md) | Text moved out of TESTING.md, verbatim (full bug entries, old runs) |

## Dashboard

`dashboard/index.html` is one self-contained page built from files in this repo. It shows milestones, each strategy's lifecycle and audit gates, test health, the data snapshot, local search runs and reports. It works offline. Status that no file records yet (milestones, paper accounts, open test work) comes from `dashboard/status.json`, which the team edits by hand. Rebuild it after any change:

```bash
python3 scripts/build_dashboard.py
```

Inputs, the commands that produce them and the audit JSON format are in [HOWTO: Dashboard](HOWTO.md#dashboard).
