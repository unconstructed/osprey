# TESTING.md — Strategy Lab

How we test the lab, what's already done, and the exact work left. The coding agent
runs everything in this file. The person who wrote it did not run the final steps; the
agent is the one who executes, verifies and reports numbers.

**Why this matters.** The search, validation and model code decides which strategies
get real money. A bug here doesn't crash; it produces a confident wrong answer (a lucky
strategy that looks skilled, a backtest that quietly uses tomorrow's price). Tests are
how we know the numbers in an audit report mean what they say.

---

## 1. Rules for the agent

1. **Triage every failure before touching anything.** Decide: is the *code* wrong or is
   the *test* wrong? Write the answer in the bug log (section 4) either way.
2. **Never weaken a test to make it pass** (looser tolerance, narrower input range,
   deleting an assertion) without a written reason in the bug log. "It was flaky" is
   not a reason; find out why.
3. **A failing example becomes a permanent regression test.** When hypothesis finds a
   case, add it with `@example(...)` above the `@given` so it runs every time.
4. **Don't change validation thresholds** (`lab/search/report.py: gates`) or anything in
   `config/` to make tests pass. Those belong to the owner.
5. **Keep `filterwarnings = ["error::RuntimeWarning:lab.*"]`** in `pyproject.toml`. A
   divide-by-zero inside `lab/` is a bug, not noise.
6. **Seeds everywhere.** Any test using randomness passes a fixed seed. Searches in tests
   use `n_workers=1` (parallel Optuna is not bit-reproducible).
7. **Report with numbers** at the end (section 9 has the format).

---

## 2. Setup

```bash
uv sync                      # installs the dev group too: pytest, pytest-cov, pytest-xdist, hypothesis, mutmut, ruff
uv run python -c "import hypothesis, xdist, pytest_cov, mutmut; print('ok')"
```

Add these to `.gitignore` if missing: `.hypothesis/`, `mutants/`, `.coverage`, `htmlcov/`.

### Profiles and markers

| Setting | Meaning |
|---|---|
| `HYPOTHESIS_PROFILE=fast` (default) | 40 random cases per property. Every normal run. |
| `HYPOTHESIS_PROFILE=deep` | 500 cases per property. Before merging any change to `lab/`. |
| `@pytest.mark.slow` | Statistical calibration (thousands of simulated strategies). Skip with `-m "not slow"`. |

Profiles are registered in `tests/conftest.py`, which also provides the shared fixtures
`market` (synthetic 1500-day BTC + ETH, seed 21), `btc`, `features`, and the helper
`make_bars(close_path)` for hand-built price scenarios.

### Test tiers

| Tier | When | Command | Time (4 cores) |
|---|---|---|---|
| Quick | Every change | `uv run pytest -m "not slow" -n auto` | ~1.5 min on 2026-11-19; not re-timed since (the suite has tripled) |
| Full | Before merging | `uv run pytest -n auto --cov --cov-branch` | ~45 min at `-n 4` (2600 s on 2026-12-14) |
| Deep | Before merging changes to `lab/` | `HYPOTHESIS_PROFILE=deep uv run pytest -m "not slow" -n auto` | ~18 min at `-n 4` (1059 s on 2026-12-14) |
| Mutation | Before each audit, and nightly once CI exists | `uv run mutmut run` (section 6) | ~10 min per area |

---

## 3. What exists today

Last recorded full tier: 3676 passed, 100% branch coverage of `lab/` (11361 statements, 3350 branches), ruff
clean, dashboard 86 passed, on `7a3d520` (2026-12-20, factor-blend-stocks' build; its run 0 ran on that commit,
`research/factor-blend-stocks/RESULTS.md`); at the merge of PR 9, the deep profile on the test files of its new
`lab/` code (`test_blend.py`, `test_factors_data.py`, `test_factor_blend_run.py`) 46 passed. Earlier runs, and the full text of the shortened rows below, are in
[docs/testing-history.md](docs/testing-history.md). `tests/test_dashboard.py` checks the results dashboard, not
`lab/`, and runs on its own. Tests per file in brackets.

| File | What it proves |
|---|---|
| `contract/test_backtest_contract.py` (503) | **The backtest contract, for every runner** (9 reference and 9 Nautilus entries, one per reference rule, plus 4 multi-asset entries on a one-asset mix panel): no look-ahead (every field from the cut on tampered except the fill open), exact per-bar accounting with overnight gaps, only fills trade and every fill pays, the fill log at the open, cost scaling and flat-rate costs, trade log equals the portfolio at zero cost, bounds, determinism, bad params and bars raise, `validate_result` rejects 19 kinds of bad output |
| `test_nautilus.py` (32) | Nautilus runner and DEX fee model: parity with the reference to 1e-9 (drawn paths, synthetic market, catalog), the fee model by hand, documented differences (`MIN_LEG`, 12 decimals), refusals, a 2-worker search |
| `test_nautilus_portfolio.py` (31) | Multi-asset Nautilus runner (`lab/runner/nautilus_portfolio.py`, milestone 3): parity with `portfolio.py` to 1e-9 (drawn panels for `rebalance` and `random_rebalance` at 3 cost models; synthetic market at 1x and 2x; `hold_mix`; `trend_backtest` with and without the stop), tamper-the-future, accounting against `unit_book`, the documented differences of #87 by hand, full sells of either coin to exactly 0, refusals, a 2-worker search |
| `test_two_coin_frozen.py` (17) | **The two-coin engines' outputs, frozen before the any-assets change** (milestone 3 part C, `scripts/freeze_two_coin.py`, `tests/fixtures/two_coin_frozen.json`): 16 runs (reference and Nautilus; `rebalance` A/B/C and `random_rebalance`; moving, flat-ETH and crash panels; zero, file, doubled and heavy-gas costs) equal bit for bit to the stored floats, every column, attr and fill |
| `test_portfolio_mix.py` (40) | **The reference engine for any assets** (`portfolio.rebalance_mix`, `random_mix`, `scheduled_mix`; `make_mix_panel`, `validate_mix_panel`, `panel_assets`): panel refusals with pinned messages; strict params; a 3-asset fill by hand with `StockCosts` (spread both ways, the sales fee on sales only, no gas); identities with `rebalance`, `random_rebalance` and `reference.constant_mix` bit for bit; accounting against `test_portfolio.unit_book` for any assets; tamper-the-future; reordering the assets and splitting one asset into two change nothing; close-only bars fill at the next close |
| `test_stock_costs.py` (17) | `lab/costs/stocks.py` (`StockCosts`): `config/costs_stocks.yaml` as read, the rate by asset and side, the default spread, stress, zero, refusals |
| `test_nautilus_mix.py` (14) | **The Nautilus runner for any assets**: parity with `portfolio.py` to 1e-9 on 1-15 drawn assets with `StockCosts` and `Costs` at 1x and 2x; a busy 15-asset run; tamper-the-future; accounting; `StockFeeModel` by hand and its refusals; the intended-side tag (#90 b); currency codes per run; the engine clock for panels before 1970 by hand and a panel crossing 1970 equal to the same bars dated from 2000 (#91) |
| `test_tracking.py` (7) | MLflow logging of search studies: one run per finished trial with params, metrics and context tags; idempotent; CLI |
| `test_swap_costs.py` (88) | The read-only swap-cost probe `lab/data/swap_costs.py`: allow-listed endpoints only, the key never logged, no network in tests |
| `test_reference_rules.py` (104) | **Reference rules on hand-built paths:** `scheduled` (fills only on a change, holds coin units, reproduces `dip_buy` bit for bit), dip-buy entries at the next open, stop and hold exits (holds up to 25 bars), no re-entry on the exit bar, vol-target sizing by hand and from a model forecast column (NaN/inf fallback, no look-ahead), drawn-parameter identities, trade log equals the portfolio with costs on, buy-and-hold, constant-mix and random-entry benchmarks |
| `test_costs.py` (83) | The DEX cost model from `config/costs.yaml`: slippage by hand and at the table points, growth with trade size, gas per fill, stress, YAML loading; costs change returns by exactly the cost paid; a cost the portfolio can't pay raises |
| `test_stats_props.py` (53), `test_stats_exact.py` (151) | Sharpe, PSR, expected max Sharpe, DSR, effective trials, PBO: scale invariance with no absolute floor (5.2A), bit-exact power-of-two scaling, every 5.3 known answer, the reachable PSR variance guard, the PBO tie rule and column-order independence, PBO against an independent CSCV, bounds, error messages pinned |
| `test_splits_props.py` (11), `test_splits_exact.py` (55) | Walk-forward and CPCV: match a brute-force version, no train/test overlap, purge and embargo gaps are exact, every row tested the right number of times, folds written out by hand (5.3), CPCV paths use each group's j-th appearance and cover every row once, bad arguments raise |
| `test_montecarlo_props.py` (28), `test_montecarlo_exact.py` (70) | Max drawdown known answers and bounds; shuffle, bootstrap and stationary block bootstrap: values, ranges, restart share, determinism, default lengths; no trades means no drawdown; degraded execution never helps, draws costs per period and averages `extra_cost_bps`; `percentiles` |
| `test_calibration.py` (12, slow) | On pure noise: PSR false-positive rate ≈ 5% (normal and fat-tailed); expected max Sharpe matches simulation; picking the best of 100 noise strategies fools PSR > 80% of the time but DSR < 8%; DSR power on a real edge; PBO ≈ 0.5 under the null and low with a real edge; block bootstrap keeps volatility clusters |
| `test_features_leakage.py` (54) | **Look-ahead:** changing any future bar never changes a past feature; every feature reacts to the present bar (5.2B fixed) and reads exactly its window; price and volume scale invariance (bit-exact for powers of two); hand-computed values for all 15 features and on hand-built paths (flat, growth, drawdown, zigzag, volume spike, zero volume); live `FeatureBuffer` equals backtest features bit for bit on every bar, takes Nautilus `Price` objects, rejects bad and out-of-order bars; cross-sectional ranks; feature ranges; the `volume_z_20` bound |
| `test_labels_props.py` (49) | Every label equals a hand computation over exactly its future window and is NaN without a full future; label names never appear as features; rewriting a label's window never changes the features; baselines use only the past, equal hand computations and equal the features they mirror |
| `test_train_props.py` (14) | Metric known answers (QLIKE punishes under-forecasting risk more); constant forecasters handled; CPCV scores every forecaster on identical rows (an oracle scores perfectly); walk-forward forecasts can't see labels that aren't fully known yet (the horizon purge) or future features; reproducible |
| `test_models.py` (5) | End to end on the synthetic market: features have no look-ahead, forward-vol label by hand, the model beats naive volatility, walk-forward forecasts ignore later labels, artifact round trip |
| `test_artifacts.py` (7) | Model files round-trip; a tampered model file is refused; `ModelPredictor` matches the raw model for all three model kinds and ignores column order; **the saved vol model is the model that was validated** (#17); the predictor takes the live buffer's dict and rejects a missing feature |
| `test_search.py` (3), `test_search_props.py` (20) | Parameter units; objective formula and the too-few-trades penalty; failing trials logged while the search continues; resume; orphan files from crashed workers ignored; reproducibility; stable region prefers plateaus over spikes and breaks ties by the trial's own score; **walk-forward decisions can't see their own test block** (every logged trial of the fold compared); report and gates (missing numbers fail, never pass, DSR with too few trials included) |
| `test_loaders.py` (78) | Kraken and Binance loaders: seconds, ms and µs (also mixed in one file), headers, duplicates keep the last row, bad rows dropped and counted, short and over-wide lines, bar close-time index, real Binance rows (2017 in ms and 2025 in µs, as CSV and .zip); resampling keeps complete buckets only |
| `test_synthetic.py` (20) | Generator: valid bars for any length, seed and number of assets; determinism; volatility clustering; realistic volatility and BTC/ETH correlation; the shuffled luck control keeps bar shapes and destroys clustering |
| `test_config.py` (6) | `splits()` reads the fixed windows as UTC with `latest` open-ended; daily and hourly close-time bars fall in the right window, with no gap or overlap (#19) |
| `test_futures.py` (18) | Binance futures files (positioning data): funding, metrics and 5-minute kline zips parsed by hand-built examples (headers, quotes, `""` and `0E-8`, short lines, other symbols, rows outside the file's period, exact vs conflicting duplicates); the frozen-feed rule marks a value only from the moment it has been unchanged for an hour, never earlier (causal: tampering later rows never changes earlier cleaned rows); funding and metrics checks by hand; the timing check finds each day's timestamp convention, flags data that reach past the 5-minute lag, and calls a day inconclusive without a clear winner |
| `test_external.py` (23) | **Point in time for positioning:** a value known at or after a bar's close never appears in its row (hypothesis tamper-the-future: rewrite, drop and add every later value, incl. one known exactly at the close); the newest value known before the close does (touch the present); funding last/1-day/7-day means and metrics last values by hand, with the exact `known_at < close` boundary and the age limits to the microsecond; the store round trip, a store file changed after the build is refused, a store with test-window values is refused, and `load_positioning` refuses any `end` after the last validate close |
| `test_positioning_build.py` (18) | Download (fake data.binance.vision): every zip checked against its `.CHECKSUM`, nothing after the last validate day requested (the July 2024 files exist on the fake server and are never asked for), a missing day listed and never filled, the start check stops when history begins earlier than recorded; the build stores the tables with `known_at`, drops the row known only at the cut, records the timing runs and per-window coverage, keeps the bars-only content hash, stops on missing files, on look-ahead in the metrics timing and on a table round-trip mismatch; reports, and a second snapshot the same day never overwrites the first one's report (#33) |
| `test_dips.py` (82) | **The dip-timing study** (`lab/models/dips.py`): events by hand and by brute force, tamper-the-future for events, rows and targets, every feature and label by hand, ladders and stops, classifiers against sklearn, the event purge and embargo, the month block bootstrap, Holm, and the test-window guard; eight hand-made leaks each fail |
| `test_portfolio.py` (158) | **The multi-asset rebalancer** (`lab/runner/portfolio.py`, scouting): the pinned panel format and its 31 refusals; strict params; tamper-the-future; per-bar accounting and the per-leg fill log against an independent unit book to 1e-12; a fill the book cannot pay refused on the book's own bar (#49); only fills trade; cost scaling; trade returns chain; one coin equals `reference.constant_mix` bit for bit; `random_rebalance` seeded and price-blind; `risk_limits` from the real `config/risk_levels.yaml` (Steady 0.35, the hold-mix cap 2 and its choices); `headroom`; `lab/search` runs unchanged on a two-asset panel |
| `test_panel.py` (60) | **The BTC + ETH panel** (`lab/data/panel.py`): the pinned format; the test-window guard (requests and returned bars; the cut follows `config_dir`); train and validate closes only; the inner join by hand and by brute force, nothing filled; point in time (a shorter load is the longer one cut) |
| `test_steady.py` (66) | **rebalance-steady adapter and harness** (`lab/runner/steady.py`, scouting; its PLAN.md sections 4-14): the box keeps headroom from the limits as read; the mapping equals `rebalance`; tamper-the-future; the panel hash by hand; H120 reproduces `walk_forward_optimize` bit for bit; B1-B5, G5 steps, G8 labels, E1 and E2 by hand at their boundaries; the report's DSR and PBO bit for bit (#43, #45) |
| `test_steady_scripts.py` (73) | **rebalance-steady study scripts** (`study.py`, `run_train.py`, `freeze.py`, `run_validate.py`): synthetic `--fast` dry runs in `tmp_path`; start guards; the start record and RUNLOG line before any bar; every trial counted; consistency stops; stop rule 10's risk-levels exception; the freeze and the single look; pinned folders and dry runs never in the repo (#46, #48); every reported number recomputed from its inputs (#47) |
| `test_holdmix.py` (159) | **The hold-this-mix tool and hold-mix-cap's decision rules** (`lab/runner/holdmix.py`, scouting): `wait_days` exact; the relative strict band, the wait in calendar days, the first buy, resets and limit fixes on hand-built paths; identity with `portfolio.rebalance` bit for bit; decisions independent of costs and wallet size; accounting against `unit_book`; tamper-the-future; path and money metrics by hand and by brute force (#54); the windows and mixes; rules A-E at every boundary; the boom-year addendum (A5) (#50, #52, #53) |
| `test_holdmix_run.py` (67) | **hold-mix-cap study script** (`research/hold-mix-cap/run.py`): pinned counts and grid; start guards; the start record and RUNLOG line before any bar; data and consistency stops; every run logged (failed runs keep their error); every block kept in the run folder on a stop or crash (#53); every reported number recomputed by independent code; the boom-year check; workers 1 and 2 byte-identical (#51-#53) |
| `test_trend.py` (107, 2 slow) | **trend-steady rule, executor, stop variant and luck controls** (`lab/runner/trend.py`, scouting): the rebuilt train grid; SMA by `math.fsum`; tamper-the-future on states, targets, orders, fills and stops; switches and the stop at exact boundaries; identities with `portfolio.rebalance` and `walk_forward_optimize`; accounting against a vector book; live/batch parity (`TrendStream`); shifts, placebos and the oracle; every threshold at its boundary; all 86 measurement points; slow: E1's false-positive rate on random walks (#56, #58) |
| `test_trend_scripts.py` (96) | **trend-steady study scripts** (`study.py`, `run_train.py`, `freeze.py`, `run_validate.py`, `controls.py` (A0), `throughput.py` (A1)): pinned values; start guards incl. the branch, feasibility, projection and A1/A0-before-run-0 guards; data and consistency stops; every run counted; every reported number recomputed with `lab.runner.trend`; stop rule 18 over a chain of runs; the freeze and the single look (E9); A0 and A1 (#57-#60) |
| `test_protect.py` (55) | **protect-gains brake, its tool copy and rules D1-D6** (`lab/runner/protect.py`, scouting): pinned values; the chain-linked index; lines A and B, rebound, wait and trend buy-backs at exact boundaries; the 'counts' and 'separate' readings; the tool copy equals `hold_mix`; the re-running against an independent one-pass engine; tamper-the-future; every check fires; the measures and rules D1-D6 by hand (#61, #63) |
| `test_protect_run.py` (57) | **protect-gains study script** (`research/protect-gains/run.py`): pinned counts and hashes; start guards; the start record and RUNLOG line before any bar; data and consistency stops; failed runs logged; every reported number recomputed by an independent statement of D1-D6; stage 2 runs the reading in force (#62, #63) |
| `test_protect_validate.py` (39) | **protect-gains V1, the single validate look** (`run_validate.py`): the windows; the test-window guard on requests and returned bars; the train part's panel hash; one look only (RUNLOG, folder and tracked record); V-a to V-c and the verdict at their boundaries; tamper-the-future; every reported number recomputed (#64) |
| `test_volsteady.py` (44, 2 slow) | **vol-steady rule and its encoding in trend-steady's executor** (`lab/runner/volsteady.py`, scouting): sigma and q by hand at their boundaries; activation and the share held between checks; tamper-the-future; live/batch parity (`VolStream`); identities with `trend.run_states`; R_0, P, plateau and verdict; slow: E1's false-positive rate (#65) |
| `test_volsteady_scripts.py` (94) | **vol-steady study scripts**: `test_trend_scripts.py` adapted to the volatility rule (no stop variant): pinned values, guards, the A1/A0 records read in section 15, stops, every reported number recomputed with `volsteady` and `trend`, freeze, look, A0 and A1 (#66, #68) |
| `test_downvol.py` (46, 2 slow) | **downvol-steady measure and E1's q-only shift** (`lab/runner/downvol.py`, scouting): sigma_down by hand; tamper-the-future; live/batch parity; with vol-steady's measure put back every function equals vol-steady's bit for bit; the q-only shift by hand; slow: E1's false-positive rate (#69) |
| `test_downvol_scripts.py` (96) | **downvol-steady study scripts**: vol-steady's adapted, E1 on the q-only shifts (M1) and E1-whole as a description, strict count + 2,400; no test reads today's committed PLAN.md; every reported number recomputed (#70, #73) |
| `test_dipbuy.py` (66) | **buy-the-dip ladder, its twins and rules D1-D3** (`lab/runner/dipbuy.py`, scouting): K, pieces and lines by hand; H by close time; the trigger, crossings, re-arm, caps and the limit fix exact to one ulp; dca, lump and hold twins; identities with `portfolio.rebalance`; every run against an independent engine; tamper-the-future; behind a brake; every check fires; measures and rules by hand (#71, #74, #92) |
| `test_dipbuy_run.py` (60) | **buy-the-dip study script** (`research/buy-the-dip/run.py`): pinned counts and hashes; start guards; data and consistency stops; the 1x/2x event check; failed runs logged; every reported number recomputed by an independent statement of section 9, per check and pool (#72, #74) |
| `test_keeprisk.py` (60) | **keep-risk-steady tool, yardsticks, measures, luck control and rules D1-D3** (`lab/runner/keeprisk.py`, scouting): the signal and q at their edges; the switch-on decision; live/batch parity; the executor's band and drift orders; identities with `trend.run_states`, `portfolio.rebalance` and `volsteady`; accounting; tamper-the-future; measures, RISK-X, Holm and E1 by hand; rules on hand-made tables (#75, #77) |
| `test_keeprisk_run.py` (44) | **keep-risk-steady study script and A0** (`run.py`, `controls.py`): pinned counts; start guards incl. stop rules 8 and 9 (the A0 record's pinned phrase `A0 alarms: none`, alarms need an owner decision on file); data and consistency stops; every reported number recomputed by an independent statement, D2's boom checks and D3 per family; A0's panels and alarms (#76-#78) |
| `test_momentum.py` (93) | **momentum-bold engine** (`lab/runner/momentum.py`, scouting): exclusions, universe, ranking and the BTC SMA filter by hand; the null's count, cash share and swaps; delisting; accounting against an independent book; identities with `portfolio._simulate`; tamper-the-future; `stitch` equals `walk_forward_optimize`; costs and Bold's budget; every gate at its boundary (#80) |
| `test_momentum_run.py` (15) | **momentum-bold run script**: a decided `--fast` dry run with every number recomputed; start guards; the start record before any bar; stop rules 2, 3, 5 and 8; the config hash (#80, #82) |
| `test_stock_data.py` (22) | **The stock data step** (`lab/data/stocks.py`; fake server, no network): allow-listed French and FRED hosts; retries; parsing and quality checks by hand; close times at 16:00 New York; nothing from the test window stored and loaders refuse it; snapshot ids; nothing before 1976 |
| `test_trendswitch.py` (15) | **Stock trend switch** (`lab/runner/trendswitch.py`, S1): params, check closes, the moving average, states, orders and drift by hand; tamper-the-future; NautilusTrader runs the same decision to 1e-9 at 1x and 2x; window measures by hand |
| `test_trendswitch_run.py` (11) | **S1 study script**: 14 folds; trial count and verdict; G1-G6 recomputed; guards; a bar past the train window stops; S on NautilusTrader equals the stored series; the validate dry run |
| `test_dropguard.py` (9) | **The stock drop guard** (`lab/runner/dropguard.py`, study S2): params refused with pinned messages; a fall of exactly X from the high sells and one far ulp less does not; the buy-back only at a month end above the band (and none below it), H restarting there; f = 0.5 keeps half; the value chained from the reported weights by hand, and equal to the book at zero cost; month-end drift; close-only bars required; **tamper-the-future** (hypothesis); **NautilusTrader runs the same decision** to 1e-9 with the same orders and reasons at 1x and 2x (hypothesis); the stock cost file as the default |
| `test_drop_guard_run.py` (11) | **The S2 study script** (`research/drop-guard-stocks/run.py`, S1's adapted; synthetic dry runs in `tmp_path`, the catalog loader replaced by one that fails the test): the plan's 5 folds 1993-2014 searching from 1976; the trial count and the verdict from the gate flags; G2-G4 recomputed from the stored series; G1 missing fails; G6's p from the draws; B2' and the best years by hand; the guards; a bar after the train window stops; S on NautilusTrader equals the series and the reference to 1e-9; the validate look refused unless CANDIDATE, then run once |
| `test_guard_mix_run.py` (14) | **The S3 study script** (`research/guard-mix-stocks/run.py`, S2's with the mix fixed at 60% stocks; synthetic dry runs in `tmp_path`, the catalog loader replaced by one that fails the test): the trial count with S2's 3,247 included (and that number read from S2's `summary.json`); the verdict from the gate flags, regimes reported and never in it; B1 the plain 60/40 recomputed; the rule never above 60% stocks; G4 at Balanced's 30% only, by hand; G1-G3 and G6's p recomputed; B2' starting at 0.6; the guards; S on NautilusTrader equal to the series and the reference; the validate look's checks (a)-(c) and its verdict recomputed. `test_dropguard.py` adds `drop_guard_60` equal to `drop_guard` at 0.6 and on Nautilus to 1e-9 |
| `test_guard_mix_exam.py` (15) | **Stock final exam** (`lab/data/stock_exam.py`, `research/guard-mix-exam/run.py`): the data gate reads past the cut only from the snapshot's raw file and equals the catalog; THETA pinned; the looks' order, once each; a stop spends a look; NautilusTrader equals the reference; every look number recomputed |
| `test_stock_mixes.py` (28) | **Plain stock mixes** (`lab/data/stock_mixes.py`, `lab/runner/plainmix.py`, `research/stock-mixes/run.py`): the bond price and daily return by hand; the data gate; orders and the 5-point band by hand; tamper-the-future; NautilusTrader equals the reference at 1x and 2x; the 66-mix grid and the level choice; every chosen number recomputed on Nautilus; international stocks (US holidays folded, the 70/30 split) |
| `test_bold_data.py` (30) | **momentum-bold daily bars** (`lab/data/bold.py`; fake S3 and server): the listing allow-list and pagination; nothing after 2024-06 requested; checksums; close-time index and quote volume; dropped rows counted; snapshot recomputed; the test-window guard; the command line end to end (#79) |
| `test_blend.py` (16) | **The blend-steady rule** (`lab/runner/blend.py`, `research/blend-steady/run.py`; synthetic data only): the trend score by hand and strict, the momentum tilt, the basket's volatility, the targets on a rising path and inside the Steady limits (hypothesis), the funding variants and the crowd flags by hand; tamper-the-future and touch the present on the Monday decision; the 5-point band and a limit broken by drift alone fixed at the next close; NautilusTrader runs the same decisions; the rotation of the random-timing copies by hand; every gate and the verdict at its boundary; dry runs never write into the repo, and a synthetic dry run end to end |
| `test_factors_data.py` (9) | **The Kenneth French factor files** (`lab/data/factors.py`; a fake server only, no network): the value-weighted block read by hand, its pinned headers, missing codes (-99.99, -999) counted and never filled, bad rows dropped and counted, the block ending at the first undated line after a dated one (never reading the equal-weighted block); the market file's missing codes; the outer join by date and a repeated date refused; the build's stored range (1976 to the cut), hashes and snapshot id; the loaders refuse the test window; a changed file, other columns and a stored row in the test window refused; the report and the command line |
| `test_factor_blend_run.py` (21) | **The factor-blend-stocks study script** (`research/factor-blend-stocks/run.py`; synthetic tables only): sleeve costs by calendar day by hand; the spans and the developed start; stop rules 3 and 4 on the tables; CAGR, worst fall, the bootstrap p and the Monte Carlo by hand; every gate, criterion and the verdict at its boundary (a missing number fails); tamper-the-future on costs and runs; stop rule 5 (NautilusTrader against the reference); a dry run whose stored series equal the reference engine on returns computed in the test, with every gated and reported number recomputed; the start record; dry runs never in the repo and run 0 once; the real-run guards (exactly 60 CPU-minutes starts) and a real run end to end on stand-ins; a stop, a crash and a changed hashed file recorded; P1 and A1 as the plan writes them; the A1 projection |

---

## 4. Bug log

Bugs the tests found, all fixed in the code you have. Rows from #43 on are one-line summaries; each full entry
(triage, hand breaks, readings) is in [docs/testing-history.md](docs/testing-history.md), under the same number. Add
new rows in full here, and move them there once they are no longer current.

| # | Where | Bug | Fix |
|---|---|---|---|
| 1 | `stats.sharpe`, PBO | Sharpe of a near-constant series exploded to ~8e15 | Treat flat series as Sharpe 0 (`_is_flat`); **see 5.2, the tolerance itself is still wrong** |
| 2 | `stats.probabilistic_sharpe_ratio` | Returned NaN on all-zero returns | Flat series return 0 |
| 3 | `train.vol_metrics`, `regression_metrics` | A constant forecaster (the "flat" baseline) caused divide-by-zero warnings; empty input warned | `_corr` returns NaN for constant input; empty input returns NaN metrics |
| 4 | `reference.py` | Fractional positions were treated as rebalanced back to target **every day for free**, so daily P&L didn't match the trade log | Positions are held as coin units between trades; weights drift with price; turnover is target minus drifted weight; only trading bars pay costs |
| 5 | `reference.dip_buy` | An exit could re-enter on the same bar: the trade log charged two fees for a trade that never happened | No re-entry on the exit bar |
| 6 | `reference.constant_mix` | The 50/50 benchmark never paid to rebalance, which flattered it | Rebalances every bar and pays for it |
| 7 | `study.load_trial_returns` | A worker killed after writing its returns file but before Optuna recorded the trial left an orphan file that **counted as a trial in DSR and PBO** | Only trials Optuna marked COMPLETE are loaded |
| 8 | `stats._is_flat` (5.2A; starter) | The absolute floor `_ABS_SD_TOL = 1e-12` made Sharpe depend on units: `sharpe([1e-12, 0, 0]) = 0` but `sharpe(2r) = 0.577` | Osprey's relative flatness on unit-scaled data; 0.7319 for every scale 1e-300..1e300 (merge: osprey's stats.py kept) |
| 9 | `test_each_feature_reacts_to_the_present_bar` (5.2B; starter **test** bug) | Lowering only the close left high/low unchanged on a wide-range day, so `park_vol_20` correctly did not move (cut=362) | Osprey's test always widens the range; `@example(cut=362)` and `(cut=146)` kept. They were found on the starter's generator; on osprey's they are ordinary cuts |
| 10 | `stats` PBO, expected max Sharpe, PSR (starter) | PBO broke in-sample ties with `argmax` (PBO depended on column order); expected max Sharpe went negative for 1 < N ≤ 1.28 (DSR more lenient than PSR); the PSR `var_term` guard **does** fire in floating point and returned 0 above the benchmark; `column_sharpes` gave NaN plus warnings for < 2 rows; `effective_trials` raised `LinAlgError` on near-flat columns | Osprey's stats.py: ties score the worst OOS candidate, EMS floored at 0, guard handled and tested, < 2 rows give 0, flat columns dropped before the eigen-decomposition |
| 11 | `splits.walk_forward`, `montecarlo` (starter) | `step=-1` looped forever and `step=0` was silently replaced; `block_bootstrap_drawdowns([])` raised `IndexError`; `degrade_execution` drew an unbounded Exponential cost, so a period could lose more than 100% | Osprey's modules: every argument validated; empty input gives zero drawdowns; cost drawn from Uniform(0, 2) × bps, multiplicative, never below -100% |
| 12 | `reference.py` timing, hard rule 4 (starter) | A decision at close t filled at close t, the price the signal read; Nautilus fills at the next open | Osprey's reference fills at the open of t+1 (contract suite, `tests/contract/`) |
| 13 | `reference.py` accounting (starter) | With costs on, the trade log differed from the portfolio by up to 7.58e-4 per trip at 16 bps, 2.35e-3 at 50 bps (fees on the entry notional); buy-and-hold logged the gross price change; fees were paid from negative cash (coin worth 1.0016 of the portfolio at position 1.0) | Osprey's engine: trade log equals the portfolio with costs on, fees cut the coin units, spot only |
| 14 | `reference.py` inputs and costs (starter) | No bar or param validation (NaN close, reversed index, typo `stop_loss` all ran); gas as bps of a fixed $1000 notional times turnover; slippage clamped above the table; `Costs()` ignored `config/costs.yaml` | Osprey: strict validation; per-fill gas in USD, size-based slippage on the compounding portfolio, `Costs.from_yaml()` |
| 15 | `loaders.py` (starter) | Mixed ms/µs rows in one file put the ms rows in 1970; NaN prices, high < low, close > high and negative volume loaded silently; `resample` kept partial buckets; index was bar OPEN time (AGENTS.md says close time) | Osprey's loaders: per-value unit detection, bad ticks dropped and counted, complete buckets only, close-time index |
| 16 | `online.FeatureBuffer` (starter) | Crashed on Nautilus `Price`/`Quantity` (the AGENTS.md `on_bar` example); accepted out-of-order and invalid bars; live features matched batch only to rtol 1e-9 | Osprey's FeatureBuffer: `float()` inputs, validation, bit-exact parity on every bar |
| 17 | `artifact.train_final` + `online.ModelPredictor`, vol (starter) | **The deployed vol model was not the validated one**: CPCV and walk-forward scored the EWMA-anchored correction, but `train_final` fit log(vol) from scratch and the predictor returned `exp(pred)` (the variant that lost to EWMA). The starter test pinned `exp(model.predict)` | `train.AnchoredVolModel` used by `_fit_predict`, `train_final` and `ModelPredictor`; `test_saved_vol_model_is_the_model_that_was_validated`; the old assertion changed (it pinned the bug) |
| 18 | `loaders._read_fields` (osprey) | `on_bad_lines="skip"` took the first line's width: a first line without the trades field silently dropped every later full line, and over-wide lines vanished uncounted; pandas also shifts columns when the FIRST line is over-wide | Lines read whole and split per line: short lines padded, over-wide lines dropped and counted in `dropped_bad`; regression tests |
| 19 | `lab/config.splits` (osprey) | Documented selection `start <= ts < end + 1 day` is off by one bar under close-time labels (the last train day fell into validate) | `start < ts <= end + 1 day`, as `config.in_window`; `tests/test_config.py` |
| 20 | `search.stability.stable_region` (starter) | When k ≥ the number of trials every neighbourhood mean is the same number, and the pick came down to summation-order rounding (a last-bit stats change moved the chosen trial) | Neighbourhood scores sorted before averaging; ties go to the best own score; property test |
| 21 | merge integration (osprey runner + starter `lab/search`) | Osprey's runner keeps arrays and a fill frame in `attrs`; pandas copies them onto `res["ret"]`, so the starter's `study.py` `to_parquet` failed every trial and `walkforward`/demo `pd.concat` raised | The search layer strips `attrs` before saving or concatenating (runner-agnostic: the Nautilus runner needs it too) |
| 22 | `reference.dip_buy` (osprey) + demo units | Osprey's `dip_buy` silently ignored a `pred_vol` column, and osprey's vol forecasts are per bar while `vol_target` is annualised: the demo's vol-targeted variant would never have used the model | `vol_col` param (forecast at the signal close; NaN/inf fall back to realised vol; ≤ 0 means no entry); demo annualises the forecast; starter's sizing and model-column look-ahead tests ported |
| 23 | `search.report.overfitting_report` (starter) | With no study holding 2+ completed trials, the list of trial Sharpes was empty and DSR was computed with a trial-Sharpe variance of 0: not deflated at all, but reported as DSR | DSR is NaN, so its gate fails (missing numbers fail, never pass); asserted in `test_report_with_too_few_trials_has_no_pbo_and_fails_the_gate` |
| 24 | `features.py`, `labels.py`, `baselines.py` (starter) | Every volatility annualised with √365 whatever the bar size (off by √24 on the hourly bars of milestone 1; latent); flat prices gave NaN `efficiency_20` and `vol_ratio_5_60` after warm-up, flat or zero volume a NaN `volume_z_20`, a flat forward window a NaN regime label; `forward_realized_vol(h=1)` was silently all NaN; the EWMA baseline and the EWMA feature (the model's anchor) were two different estimators | Osprey's modules: per-bar units (annualise where an annual number such as `vol_target` is used), finite values on flat input, `h=1` rejected, the EWMA baseline equals the `ewma_vol_20` feature exactly |
| 25 | `synthetic.synthetic_market` (starter, minor) | No input validation: fewer than 2 days returned a 1-row frame that `validate_bars` rejects | Osprey's generator validates its inputs (`test_too_few_days_raise`) |
| 26 | `test_search_props.py::test_fold_decisions_cannot_see_their_test_block` (merge; **test** bug) | On osprey's runner (fills at the next open) the close-only tamper no longer moved the chosen parameters, so a walk-forward that searched on train + test block passed. The same break fails the test on the starter's code | The test also requires every logged trial of the fold's study (params, score, Sharpe, trade count) to be identical; that break and a 1-bar leak now fail it |
| 27 | `test_train_props.py::test_walk_forward_predictions_cannot_see_future_labels` (starter; **test** bug, also in `test_models.py::test_walk_forward_predict_never_uses_future_labels`) | Labels were corrupted by row (`>= cut`), not by when they become known, so a walk-forward with no horizon purge (`usable = train_pos < block_start`) or an off-by-one purge (`< block_start - horizon + 1`) passed every leak test | The test corrupts every label not fully known at `cut` (rows from `cut - horizon`); both breaks fail it. `test_models.py`'s copy is unchanged (4a.8) |
| 28 | `data/build.py` `--report-dir ''` (milestone 1) | Documented as "skip the report", but `Path('')` is the current directory, so a test run wrote a stray report into the repo root | Kept as a string and turned into a path only when non-empty; regression test runs `main` in an empty directory and asserts nothing is written |
| 29 | `data/loaders.load_binance_klines` (found by the real data) | Real Binance hourly files hold 55 rows per symbol that are not whole grid bars (11 cut short by maintenance, 43 shifted by 28m14.789s on 2018-02-09..11, 1 that closes before it opens on 2020-12-21); labelled open + actual length they put off-grid times into a 1-HOUR bar type | Grid mode `load_binance_klines(path, interval=...)`: on-grid opens labelled open + interval, off-grid bars dropped and counted, impossible lengths are bad rows; default mode unchanged |
| 30 | `data/sources.MultiPartHTTPReader` (milestone 1) | A range answer without an ETag was accepted even when the HEAD had one, so a Kraken part replaced mid-read could pass | Missing or different ETag raises `DownloadError`; members re-extracted under the strict check are byte-identical |
| 31 | `data/quality.cross_check` (milestone 1) | `pd.concat` on DatetimeIndex without `sort=True` warned that a future pandas would stop sorting the joined index | `sort=True` |
| 32 | `data/report.render_report` (milestone 1) | The report's `Command:` line left out `--tolerance`, so a build at another tolerance printed a command that rebuilds at 1% | Always prints `--tolerance` with the exact float; test parses the printed command and checks it reproduces the build options |
| 33 | `data/report.write_report` (positioning data) | Reports were named by date only, so a second snapshot built the same day (here: adding positioning data to `b08377c310126e3f`) would have overwritten the committed report of the first | `report_path`: a file whose first line names another snapshot is kept, and the new report gets `-<snapshot id>`; `test_a_second_snapshot_on_the_same_day_keeps_the_first_report` |
| 34 | `runner/portfolio._simulate` (rebalance-steady, new code) | With all-cash targets (w_btc = w_eth = 0) nothing fills, and building `trade_returns` crashed (`zip(..., strict=True)` over lists of different lengths) | No fill gives an empty `trade_returns` and `n_trades` 0; `test_edge_parameters_are_accepted` |
| 35 | `test_portfolio.py`, accounting against the unit book (**test** bug) | Leg USD sizes and units were compared at rtol 1e-12 of the leg itself, but a leg's size is abs(target − drifted) × V_open, so its round-off is a fraction of the book: a 0.39 USD leg (3.9e-5 of the book; `random_rebalance` w_btc 0.25, 2 rebalances, seed 253) differed by 2.1e-12 of itself, 8.2e-17 of the book | Leg USD, cost and units × price compared as fractions of that fill's V_open at atol 1e-12, the standard of the per-bar identities; `@example` |
| 36 | `test_portfolio.py::unit_book` (**test** bug) | The independent book decided on its own which legs trade. With an ETH target 1 ulp under 1 and an unconditional `random_rebalance` order on flat prices, the engine trades a 1.1e-12 USD leg (1.1e-16 of the book) and pays 0.10 USD gas for it (9.9e-6 of the book): a round-off judgement two computations cannot repeat bit for bit | `unit_book` takes the traded legs from the engine's fill log, and the test asserts every leg it did not trade is within 1e-12 of the book of its target; `@example`. Gas on a round-off leg is documented engine behaviour (as in `reference._simulate`), reachable only on flat prices or targets with no room to drift |
| 37 | `test_portfolio.py::test_flat_rate_cost_is_turnover_times_rate` (**test** bug; the audit's deep run) | Hypothesis drew a subnormal weight (w_eth = 2.225073858507e-311, k = 0.5): the bar-1 cost at 0.5× the rate is 2.2250738583e-314 against 0.5 × cost = 2.225073859e-314, one subnormal step (5e-324) apart, 2.2e-10 relative against rtol 1e-14. Below the smallest normal double (2.2e-308) a float has no relative precision. The case was saved in `.hypothesis/`, so the fast tier failed too | An absolute floor `np.finfo(float).tiny` (2.2e-308 of the book) next to the unchanged relative tolerances. **Reason (rule 2):** relative precision does not exist below it, and the floor only matters for costs under 2.2e-294 of the book (where rtol × cost < 2.2e-308), while the smallest real cost, one leg's gas, is 1e-5 of a 10,000 USD book. The input range is unchanged (subnormal weights are still drawn). Three `@example`s: the audit's case and two from the code review |
| 38 | `test_portfolio.py`, accounting test, side of each leg (**test** bug; code review, deep profile) | BTC target 1 ulp under 1 with flat ETH: the rebalance at bar 17 trades a BTC leg of 1.2e-12 USD (1.1e-16 of the book) that the engine logs as `buy` (from its drifted weight) and the unit book calls `sell` (from units): the side of a round-off leg is round-off | Sides compared on every leg larger than 1e-12 of the book; sizes, costs and weights still on every leg; `@example` |
| 39 | `tests/test_portfolio.py` (test gaps; code-review hand breaks) | Two deliberate breaks of `portfolio.py` passed every test: the target sum accepted up to 1 + 1e-9 (a cash target below 0), and a fill costing exactly 100% of the book accepted (`k > 1` for `k >= 1`). Three more died only on hypothesis-drawn cases: the band judged on weights drifted to the next open, check closes counted from the last order instead of close 0, and `LIMIT_TOL = 0` | `test_targets_above_one_by_round_off_are_refused`, `test_a_fill_costing_exactly_the_whole_book_raises`, and the hand-built `test_the_band_is_judged_at_the_close_not_at_the_next_open`, `test_check_closes_stay_on_the_grid_from_close_0_after_a_forced_order`, `test_targets_on_a_limit_up_to_round_off_are_accepted`. Each break now fails (the last three on their hand-built test alone). The code was right |
| 40 | `tests/test_panel.py` (test gaps; code-review hand breaks) | Two deliberate breaks of `load_panel` passed every test: the train and validate windows read from the default config instead of `config_dir` (only the cut was tested there), and `dropped`, `rows` and `missing` computed before the window filter (a bar outside the windows listed as dropped) | `test_the_windows_follow_config_dir`, `test_a_bar_outside_the_windows_is_not_listed_as_dropped`; each break now fails its test. The code was right |
| 41 | rebalance-steady plan and `lab/`: the Steady limits (risk-officer review) | The plan's adapter typed `min_cash` 0.20 and `max_coin` 0.60, and nothing in `lab/` read `config/risk_levels.yaml`: a change to the file would not have reached the study, and the drawdown budget (`TBD`) had no defined reading | `portfolio.risk_limits(level, config_dir)`: `min_cash_pct` and `max_coin_pct` as fractions, from the file's bytes with their SHA-256; the coin list must be exactly BTC, ETH and USDC; `max_drawdown_budget_pct` is a fraction only when it is a number in (0, 100], anything else is MISSING (`None`), so a gate that needs it fails. Tested with files in `tmp_path`. The adapter (not built yet) must pass these values, never literals |
| 42 | `portfolio.rebalance`: targets on a limit (risk-officer review) | Targets exactly on the Steady limits were accepted, and the plan's box reached them (s = 0.80, s·f = 0.60). The engine shares a fill's cost pro rata, so it holds exactly the targets after a fill; a live account books each fee out of its own swap, so the same fill would leave it past the limit and the rule would trade again at the next close | `headroom` param: targets must stay `headroom` inside every set limit (`ValueError` otherwise); breaches are still judged at the limits, so accepted targets run bit for bit as without it. `check_targets` applies the same check to a search box or a plateau step before any run. The headroom value (0.02 proposed) is the plan's to pin |
| 43 | `tests/test_steady.py` (test gaps) | Three hand breaks of `steady.py` passed every test (half-up rounding, regime bounds, E1 ties) | Boundary tests added; the code was right (full entry: history file) |
| 44 | rebalance-steady scripts | Failed trials carried no error text; three script breaks passed; two test bugs | `study.FailureLog`; tests added (full entry: history file) |
| 45 | `test_steady.py`, `test_steady_scripts.py` (test gaps) | E1/E2 threshold breaks and `overshoot` ignoring `max_coin` passed | Boundary tests; the code was right (full entry: history file) |
| 46 | rebalance-steady scripts (code bugs) | Dry runs could write into the real results folder; real runs accepted other folders; freeze and look guard gaps | `check_out_dir`, `check_real_paths`, triage, FROZEN.json checks (PLAN.md A5) (full entry: history file) |
| 47 | `test_steady_scripts.py` (test gaps) | Reported numbers were never recomputed from their inputs; 62 wiring breaks passed | Recompute tests; `study.gate_table` (full entry: history file) |
| 48 | `test_steady_scripts.py` (test bug) | Tests depended on the repo's recorded RUNLOG | `real_folders` stand-ins (full entry: history file) |
| 49 | `test_portfolio.py` (test bug) | A drawn ruined book reached the engine's documented refusal | `unit_book` refuses too; `run_checked` (full entry: history file) |
| 50 | `lab/runner/holdmix.py` and tests | Test bugs while building; one hand break passed | Tests fixed; the code was right (full entry: history file) |
| 51 | `research/hold-mix-cap/run.py` | A0 timing error escaped as a traceback; test bugs; a window break passed | Refusal added; tests (full entry: history file) |
| 52 | hold-mix-cap tests (test gaps) | Eleven hand breaks passed (fee span, min leg, ties, float `wait_days`, run.py stops) | 13 tests; the code was right (full entry: history file) |
| 53 | hold-mix-cap `run.py`, `holdmix.py` (code gaps) | Logged runs lost on a stop; boom-year check missing; rule D label; parity on metric errors; tz-naive guard | Blocks logged as they return; PLAN.md A5, A6; tests (full entry: history file) |
| 54 | `test_holdmix.py` (test bug) | A subnormal target broke the fee recovery check | The test accepts the fee check's refusal there (full entry: history file) |
| 55 | steady and hold-mix script tests (test bugs) | Tests depended on the real file's TBD budget | `edit_steady_entry`, `set_steady_budget` (full entry: history file) |
| 56 | `lab/runner/trend.py` and tests | `rolling_count` error type; missing H0 slice; test bugs; ten test gaps | Fixed; 113 of 114 hand breaks caught (full entry: history file) |
| 57 | trend-steady scripts | Four code bugs found by dry runs; the validate-check reading; decisions read inline | Fixed; decisions moved into pure rules; 78 of 82 breaks caught (full entry: history file) |
| 58 | trend-steady scripts (code review) | Stop rule 18 could be bypassed; no order-of-work guard; test gaps | `combine_reported`, `prior_amendments`; tests (full entry: history file) |
| 59 | `test_trend_scripts.py` (test bug) | Stand-in plans held duplicate A1/A0 rows | `without_prior_rows` (full entry: history file) |
| 60 | trend-steady `run_train.py` `episodes` | Whipsaw total double-counted shared orders | Each order counted once (full entry: history file) |
| 61 | `lab/runner/protect.py` and tests (protect-gains build) | Re-stop flag was a `numpy.bool_`, so every run reported 0 re-stops (D2 would have passed every mode); dead code; test bugs; thin hypothesis draws | `bool(...)`; boundary tests; wider draws and busy `@example`s (full entry: history file) |
| 62 | `research/protect-gains/run.py` and tests | Test bugs; `lab/validation/*.py` missing from the config hash; level tables lacked per-mix rows | Hash and tables fixed; decided dry run checked by an independent D1-D6 (full entry: history file) |
| 63 | protect-gains hand breaks | 30 of 34 breaks caught; four test gaps (D1's per-mix rule, the missed rebound's fill open, stage 2's reading, B's pinned gains) | Four tests added; the code was right (full entry: history file) |
| 64 | `research/protect-gains/run_validate.py` and tests (V1) | A test bug; one hand break (robustness label from the verdict alone) passed | Test fixed and a case added; 27 of 28 breaks caught, one equivalent (full entry: history file) |
| 65 | `lab/runner/volsteady.py` and tests | Design gap: trend's `stitched_schedule` takes one share per fold; test bugs; two test gaps | `volsteady.stitched_schedule` and vol-specific helpers; tests; 23 of 23 breaks caught (full entry: history file) |
| 66 | vol-steady scripts | Readings pinned where PLAN.md is loose; test bugs; an untested correlations path | `INTERPRETATIONS`; test added; 16 of 16 breaks caught (full entry: history file) |
| 67 | `tests/test_protect.py` (test gap) | 99.98% coverage: the tool copy's reset line reached only by lucky draws | `test_the_tool_copy_resets_as_hold_mix_does` (full entry: history file) |
| 68 | `test_volsteady_scripts.py` (test bug) | A test read today's committed PLAN.md and broke once A1/A0 were written | The case builds its own placeholder plan (full entry: history file) |
| 69 | `lab/runner/downvol.py` and tests | Design gap: vol-steady's functions call their own sigma; the q-only shift's z reading; test bugs | Measure as a parameter, `stitched_steps`; z moves with q; 19 of 19 breaks caught (full entry: history file) |
| 70 | downvol-steady scripts | Readings pinned; test bugs | `INTERPRETATIONS`; 19 of 19 breaks caught (full entry: history file) |
| 71 | `lab/runner/dipbuy.py` and tests | Design gap: the step needs the wallet's USD value (a shadow book checked bit for bit); readings pinned; test bugs; two test gaps | Shadow book, `READINGS_PINNED`; 30 of 30 breaks caught (full entry: history file) |
| 72 | `research/buy-the-dip/run.py` and tests | Reading: the 1x/2x check compares the ladder's events, not orders sent; lint; test bugs | `events_hash`; 9 of 9 breaks caught (full entry: history file) |
| 73 | downvol-steady tests (code review) | Seven breaks passed: M2's q-only descriptions never recomputed, `S.PLAN` unpinned, the branch guard's wiring, a masked folder guard | Tests added; lag percentiles recorded; 9 breaks caught (full entry: history file) |
| 74 | buy-the-dip tests (code review) | 18 breaks passed (knife, delta base, measures, G~ tie, the 2x pool, boom minimum, twins vs hold, tables, counts, Binance checks); a #55-class test bug; plan conflict on H's window (DR5, for the lead) | Tests added; no code change (full entry: history file) |
| 75 | `lab/runner/keeprisk.py` and tests | `ride_run` refused `band=math.inf`; x's double rounding (plan gap, pinned as the correctly rounded mean); readings pinned; test bugs | Fixed; `READINGS_PINNED`; 12 of 12 breaks caught (full entry: history file) |
| 76 | keep-risk-steady `run.py`, `controls.py` | A None label turned NaN in the spans; `decide()` assumed every family; readings pinned (stop rule 8, A0's resampling) | Fixed; 5 of 5 breaks caught (full entry: history file) |
| 77 | keep-risk-steady `prior_amendments`, `controls.py` and tests (code review and fix checkers) | An A0 record reporting an alarm passed stop rules 8 and 9; D2's boom checks, D3 and A0's NC set untested; many paraphrased alarms passed | The A0 item must hold `A0 alarms: none` or name an owner decision on file; only the A0 item is read; boom, D3 and NC recomputes; 42 breaks caught (full entry: history file) |
| 78 | keep-risk-steady `prior_amendments` (review of M2) | Any owner decision on file, even one answering no alarm, waved an alarm through | `NOT_ALARM_DECISIONS` refused in an A0 item (full entry: history file) |
| 79 | `lab/data/bold.py` and tests | `"1d"` deprecated in pandas 3; a test bug; the S3 listing needed its own allow-listed loop; quote volume not returned by the loader | `Timedelta(days=1)`; `bold.list_page`; quote volume matched from the kept rows (full entry: history file) |
| 80 | `lab/runner/momentum.py`, `research/momentum-bold/run.py` and tests | An empty fill log had object dtypes; the null redrew all coins (41.6 vs 17.5 turnover a year); run-script gaps; test bugs | Pinned dtypes; the null keeps the rule's count; 10 of 10 breaks caught (full entry: history file) |
| 81 | trend, vol and downvol script tests (test bugs) | Tests assumed `risk_levels.yaml` still had the hash the finished plans quote; the Bold budget changed it | Quoted bytes frozen as `tests/fixtures/risk_levels_2026-11-22.yaml` (full entry: history file) |
| 82 | `test_momentum_run.py` (test bug) | Asserted `results/momentum-bold/` absent; run 0 created it | Files compared before and after instead (full entry: history file) |
| 83 | `lab/runner/nautilus.py` (milestone 2; engine branch #61) | Negative cash on a full buy; round-off legs sent with gas; cost by subtraction; a knife-edge decision | `_affordable`; `MIN_LEG` = 1e-9 (documented difference from the reference); cost from the commission; weight at 12 decimals (full entry: history file) |
| 84 | `lab/runner/nautilus.py` (engine branch #62) | A full sell sized from a float rounded one step above the balance and was denied | Sells capped at the exact decimal balance (full entry: history file) |
| 85 | `tests/test_costs.py` (engine branch #63; intended change) | The test pinned placeholder costs; the owner approved measured ones | Pins the measured file; `Costs()` stays the fixed test model (full entry: history file) |
| 86 | four script/portfolio test files (engine branch #64; test bugs) | Tests told 2x from 1x by the pool fee, which is now 0 | Told by gas instead (full entry: history file) |
| 87 | `lab/runner/nautilus_portfolio.py`, `lab/costs/fees.py` (milestone 3; engine branch #65) | Idle-coin noise legs; a round-off target; negative cash from sell order and rounding; fill-less extra orders | Re-cut orders (`fees.RECUT_TAG`); sells by net proceeds, buys capped in fixed point; documented differences (full entry: history file) |
| 88 | `test_nautilus_portfolio.py` (engine branch #66; test gap) | A round-off cash target made a skipped `MIN_LEG` fill | Draws keep the cash target 0 or ≥ 0.001; the case pinned by hand (full entry: history file) |
| 89 | five test files (test bugs; milestone 3 part C baseline) | Tests still typed the old placeholder costs | Expected values from `Costs.from_yaml()`; 2x told by gas (full entry: history file) |
| 90 | `portfolio.py`, `nautilus_portfolio.py`, `fees.py` (milestone 3 part C) | `portfolio.py` imported stock code into finished crypto studies' closure; a leg rising less than its fee share went to Nautilus as a sale and paid the sale fee | Stock costs recognised by `per_asset`; each stock order carries its intended side (`fees.side_tag`) (full entry: history file) |
| 91 | `nautilus_portfolio.py`, `tests/contract/conftest.py` (part C step 4) | Panels before 1970 overflowed Nautilus's unsigned clock; the contract skipped mix fill logs | `engine_clock` shifts pre-1970 panels by whole days; mix fill logs passed in the contract (full entry: history file) |
| 92 | `test_dipbuy.py` (test bug) | A property assumed ladders never near a limit; costs moved a limit fix by a close | Orders compared up to the first limit fix; near misses within `NEAR_LIMIT` (full entry: history file) |
| 93 | `nautilus_portfolio.py` `_on_buys` (found by trend-switch-stocks run 0) | `Money(Decimal)` went through a float, so a full switch from a large balance overdrew the cash | `nautilus_portfolio.affordable` keeps the cash a Decimal (full entry: history file) |
| 94 | `lab/data/factors.py`, `research/factor-blend-stocks/run.py` and their tests (factor-blend-stocks, new code; failures while building, synthetic data and a fake server only, before any factor return was loaded) | Each failure was triaged before any change. (a) **Code gap in the new reader:** when every row of the value-weighted block failed to read, the block reader went on into the equal-weighted block and read its rows as value-weighted returns. (b) **Code gap:** the market file's missing codes (-99.99, -999) would have been read as returns of -99.99%. (c) **Design gap:** `make_mix_panel` refuses asset names with an underscore (VAL_LO). (d) **Test bugs**, each the test's own first expectation: exact float literals where the code divides (0.01 / 100.0 is not the literal 0.0001) or multiplies (0.0090 x 2.0 is not 0.018), and numpy's vector power, which can differ from Python's scalar `**` in the last bit; the test's patched loader and engine stubs | (a) The block ends at the first undated line after any dated line, whether that row read or not; `test_parse_portfolios_by_hand` builds the case. (b) `parse_market` masks them as missing and counts them. (c) The anti sleeves are named VAL-LO, MOM-LO and PRO-LO. (d) Fixed in the tests with the code's own arithmetic, on arrays where the code works on arrays; nothing loosened (rule 2). `factors.py` at 100% branch coverage from its own tests. No existing `lab/` file changed. Validate-window looks used: 0 |

Findings that are not bugs (keep them in mind):

- **DSR is strict.** With 50 trials, a genuinely good strategy (true annual Sharpe 2.5)
  passes DSR ≥ 0.95 only ~46% of the time with 2.7 years of daily data, and > 80% with
  5.5 years. Short histories will reject some real edges. That's the price of not
  approving luck.
- ~~**The PSR `var_term <= 0` guard can never fire.**~~ Wrong in floating point (bug #10):
  `r = [0.022996598285221187, 0.012996598285221187, 0.012996598285221187]` gives
  `var_term = -4.4e-16`. Mathematically `var_term ≥ 0` because kurtosis ≥ skew² + 1, but the
  rounded moments can break it. Osprey removed the pragma and tests the case.
- **`volume_z_20` saturates on big spikes** (design, not a leak). A z-score whose 20-bar window
  includes the present bar can't exceed 19/√20 = 4.2485, so every spike that dominates its window
  looks the same (the starter's tolerance-based present-bar test caught tripling a 5.9e6× spike
  moving it by 4e-11). Z-scoring log volume, as the starter did, only slows the saturation. Kept as
  is and pinned by `test_volume_z_is_bounded_by_its_window`; excluding the present bar from the
  window's mean and spread would remove the bound. Decision for `ml-researcher`.
- **A dip of exactly X% does not trigger in floating point unless the ratio is exact** (design of `close / peak - 1 <= -X`, shared by `reference._dip_signal` and `dips.dip_trigger`): `90 / 100 - 1 == -0.09999999999999998 > -0.1`. Boundary tests use exactly representable cases (50/100 at X = 50%). Real prices are never exactly on the boundary, so no study number depends on it.
- **`train.make_model` LightGBM cannot split on small event datasets** (finding for the models owner, not a bug): with `min_child_samples=200`, a training set under about 400 rows gives at most one split per tree, and on the dip study's ~450-500 day rows per CPCV split the T5 LightGBM model was close to constant (out-of-sample AUC 0.4965 ± 0.0135; its entries matched buying at once in 56 of 80 events on every path). The defaults were tuned for thousands of daily rows; event-level models need their own (pre-registered) settings.
- **Binance futures metrics changed their timestamp convention on 2024-04-26** (data, not a code bug).
  Until 2024-04-25 a row's `create_time` T is the END of its 5-minute period (its taker ratio equals the
  kline period [T-5, T), its open-interest value / open interest equals the price at T); from 2024-04-26 it
  is the START (period [T, T+5), price at T+5), for BTCUSDT and ETHUSDT alike. Reading `create_time` as
  "known at" would leak 5 minutes in the newer files. `known_at = create_time + 5 min` covers both, and the
  build re-checks every day against 5-minute futures klines and stops if any day's data reach further.
  Do not shorten `futures.METRICS_LAG` without rerunning that check.
- **B4's book never changes a number** (rebalance-steady; found in the review of part 2). B4 buys once, at the open
  of t0, outside the kept rows, and never trades in them, so its kept returns do not depend on the book it starts
  from: a dry run with B4 started from 10,000 USD instead of S's book gave a byte-identical `summary.json` results
  block, `evaluations.parquet` and `oos.parquet`. B4-span is book-free for the same reason, and B5's `every = 1` is
  irrelevant with band 1.0. Only B3's book matters (its rebalances fill inside the kept rows). A test of B4's book
  therefore does not protect E2; the recompute of B4's kept returns and of the paired bootstrap does (#47).

**Consequence of fixes 4–6:** every number from the old demo is stale. Rerun it (5.5). The merge changes
them again: fills at the next open, the `config/costs.yaml` cost model and osprey's generator (#12–#14, #22).

---

## 4a. Merge with the starter code (2026-11-19)

The owner's tested starter code (`unconstructed/strategy-lab`) was merged into this repo on 2026-11-19: for each
file the better-tested version was kept, and `lab/search`, `lab/models/train.py` and `artifact.py` came from the
starter. Bugs found: #8-#27. The full record (4a.1 which version was kept, 4a.2 tests kept and dropped, 4a.3 every
edit to starter code, 4a.4 where the merge departed from a comparer, 4a.6 the lost-guarantee check, 4a.7
verification) is in [docs/testing-history.md](docs/testing-history.md). Behaviour that changed by keeping osprey's
files: NaN returns raise in `sharpe`, PSR, `max_drawdown` and PBO (a backtest returning NaN is a failed, logged
trial); volatilities are per bar (annualise where they meet an annual number); loaders index bars by close time and
drop and count bad rows.

### 4a.5 The backtest contract

Kept: osprey's `lab/runner/interface.py`, pinned for every runner by `tests/contract/`.

| | Starter | Kept (osprey) |
|---|---|---|
| Rows | `bars.index[1:]` | exactly `bars.index`, with `ret[0] = 0` |
| Columns | `ret`, `position`, `turnover` | `ret`, `position`, `turnover`, `cost` |
| `attrs` | `trade_returns`; an open trade at the end is dropped | `trade_returns` (an open round trip marked to market) and `n_trades` (fills) |
| Execution | a decision at close t fills at close t | a decision at close t fills at the open of t+1 |
| `position` | weight held over the period | weight at the close of bar t, after the fill and the move through the bar |
| Accounting | additive: `ret = w·r − turnover·bps` | multiplicative, per bar. Fill: `1 + ret = (1 + w0·g)(1 − cost)(1 + w·h)`; no fill: `1 + ret = 1 + w0·r` (g: gap from the previous close to the open, h: open to close) |
| Trade log | equals the portfolio at zero cost only | equals the portfolio for every round trip, with costs on |
| Costs | flat bps; gas as bps of a fixed 1000 USD notional × turnover; slippage clamped above the table | `config/costs.yaml`: pool + aggregator + slippage on the actual USD trade size + gas in USD per fill; fees cut the coin units (no negative cash); a cost the portfolio can't pay raises |
| Inputs | not checked | `validate_bars` and strict params |

Why: hard rule 4 says fills happen no earlier than bar t+1, and the starter filled at the price the signal read.
NautilusTrader's bar execution fills at the next bar's open, so the milestone-2 parity test can be exact. A
trade log equal to the portfolio with costs on keeps the Monte Carlo trade shuffle and bootstrap honest, since
they read that log. The starter's search code only needs `BacktestFn`, `res["ret"]` and `attrs["trade_returns"]`,
and runs unchanged apart from stripping `attrs` (#21). Note that the minimum-trades count in the objective can be
one higher than before, because an open round trip now counts. `lab/runner/nautilus.py` (milestone 2) must pass
this suite; adding it is one entry in `RUNNERS`.

### 4a.8 Still open after the merge

- 5.4 (mutation testing beyond `lab/validation/`) and 5.5 (the full demo rerun) are still open.
- `volume_z_20` saturation: a decision for `ml-researcher` (section 4, findings that are not bugs).
- `artifact.save_model` doesn't check that `features` match the columns the model was fit on, or that `kind`
  matches the model type. Worth a check and a test (models owner).
- `test_models.py::test_walk_forward_predict_never_uses_future_labels`: check it pins the horizon purge as
  `test_train_props.py` does since #27; tighten it the same way or drop it.
- Live/backtest parity with Nautilus: `float(Price)` differs in the last bit from parsing the same decimal string for
  4223 of 20000 random 2-decimal prices, so the batch path must convert prices the same way as the live path.
- Done since the merge: AGENTS.md's `on_bar` example now annualises the per-bar forecast, and its starter-module
  table describes the contract of 4a.5.

---

## 5. Open work, in order

Done items keep their heading; their full text is in [docs/testing-history.md](docs/testing-history.md).

### 5.1 Verify the refactor that was in progress

**Done** (merge): `stationary_bootstrap_indices`, `column_sharpes` and `cscv_splits` are tested directly; full and deep tiers pass.

### 5.2 Fix the two failures found by the deep profile

**Done** (merge): A is bug #8 (relative flatness, scale invariant), B is bug #9 (a test bug); both `@example`s kept.

### 5.3 Close the mutation-testing gaps in `lab/validation/`

**Done** (merge): every known answer is pinned in `test_stats_exact.py`, `test_splits_exact.py` and `test_montecarlo_exact.py`; `lab/validation/` mutation score 100% of non-equivalent mutants, equivalents listed in `tests/MUTATION_NOTES.md` (4a.7 in the history file).

### 5.4 Extend mutation testing to the rest of `lab/`

**Merge status: not started.** The test files named below changed in the merge (section 4a.2):
`test_backtester_props.py` became `tests/contract/`, `test_reference_rules.py` and `test_costs.py`; the
artifact part of `test_artifacts_loaders.py` is `test_artifacts.py` and the loader part `test_loaders.py`.
`[tool.mutmut]` is set up for `lab/validation/`; section 6 says how to switch areas.

Do one area at a time. For each, set `tests_dir` to the matching test files, run, kill
real survivors with new tests, and document equivalents.

| Area | Test files |
|---|---|
| `lab/runner/reference.py` | `test_backtester_props.py`, `test_search.py` |
| `lab/search/` | `test_search_props.py`, `test_search.py` |
| `lab/models/` | `test_features_leakage.py`, `test_labels_props.py`, `test_train_props.py`, `test_artifacts_loaders.py`, `test_models.py` |
| `lab/data/loaders.py` | `test_artifacts_loaders.py` |

Targets: ≥ 90% for `lab/validation/` and `lab/runner/`; ≥ 80% for `lab/search/`,
`lab/models/` and `lab/data/`.

### 5.5 Rerun the demo and update the docs

**Merge status: in progress.** `scripts/demo.py` runs end to end on the merged code (small budget,
scratch directory, section 4a.7). The full rerun, the committed report and the AGENTS.md figures
are still to do. Expect new numbers: the generator, the fill timing and the cost model changed in the merge.

```bash
uv run python scripts/demo.py --trials 150 --workers 4
```
Fixes 4–6 change every backtest number (fractional positions now drift and only pay when
they trade; the 50/50 benchmark pays to rebalance). Then:
- Commit the new report the demo writes to `reports/demo/<date>.md` (the old one was deleted because its numbers were wrong).
- Update the figures in AGENTS.md → "What the demo taught us" (worst drawdown 69% → 19%,
  Sharpe 0.39 → 0.96, the 80% / 27% model win rates). Change the wording if a lesson no
  longer holds.

### 5.6 Turn the backtester tests into a contract every runner must pass

**Done** (osprey): `tests/contract/` runs every guarantee against every runner entry, Nautilus included; rule specifics are in `test_reference_rules.py` (4a.5).

### 5.7 Raise the coverage floor

**Done:** `fail_under = 100`; branch coverage of `lab/` is 100%. `# pragma: no cover` only with a comment proving the line cannot run.

---

## 6. Mutation testing notes (mutmut 3.8)

Config lives in `pyproject.toml` under `[tool.mutmut]`. Things learned the hard way:
- `also_copy` must name a **directory** (`["tests"]`). A single file such as
  `tests/conftest.py` crashes because `mutants/tests/` doesn't exist yet.
- With this layout mutmut mutated all of `lab/` even though `paths_to_mutate` names only
  `lab/validation/`. Mutants marked "no tests" belong to modules outside the selected test
  files. Ignore them, or run one area at a time (check `uv run mutmut run --help` for
  name filters).
- Run with the fast profile: `HYPOTHESIS_PROFILE=fast uv run mutmut run --max-children 4`.
- `uv run mutmut results` lists survivors; `uv run mutmut show <name>` shows the diff.
- Delete `mutants/` between configuration changes.
- `only_mutate` (a list of files) keeps mutmut 3.8.1 to the area under test; the merged config sets it
  for `lab/validation/`. Change it together with `paths_to_mutate` and `tests_dir` per area (5.4).
- mutmut wraps functions in trampolines, so a changed default argument is invisible to
  `inspect.signature`: pin defaults by value (call with and without the argument), as
  `test_default_arguments_are_used_not_just_declared` does.

---

## 7. Patterns for new tests

Use these when you add a strategy, feature, model or runner.

| Pattern | How | Example |
|---|---|---|
| **Tamper the future** | Change data from bar `cut` onward; everything decided before `cut` must be identical | `test_no_feature_changes_when_the_future_changes`, `test_no_look_ahead` |
| **Touch the present** | Change only bar `t`; every feature at `t` must react (catches stale-by-one bugs) | `test_each_feature_reacts_to_the_present_bar` |
| **Hand-built paths** | `make_bars([...])` with a price path where the right answer is obvious | `test_stop_loss_exits_at_the_stop_bar` |
| **Known answers** | Compute the expected value by hand in the test, independently of the code | `test_known_feature_values` |
| **Identities** | Relations that must hold exactly | `ret = position × r − turnover × cost` |
| **Live/backtest parity** | Feed bars one at a time to the live object; compare with the batch result on every bar | `test_live_buffer_equals_backtest_for_every_bar` |
| **Calibration under the null** | Simulate many skill-less cases; the false-positive rate must match the advertised rate within a binomial band | `test_psr_false_positive_rate_is_about_5pct` |
| **Oracle** | A forecaster that equals the truth must score perfectly | `test_cpcv_rows_and_identical_test_sets` |
| **Crash recovery** | Simulate the leftovers of a killed process | `test_leftovers_from_a_crashed_run_are_ignored` |
| **Real prices are discrete** | Draw prices with the few decimals real quotes have, with flat bars and exact returns to an earlier price. Continuous synthetic prices never repeat, and an exact repeat is where round-off decisions live | #83: on the Kraken hourly bar closing 2020-04-09 19:00 UTC a 50/50 rebalance filled at an open of 7299.4, exactly the previous fill's open 30 bars earlier, so the reference traded a 3.3e-16 leg and paid gas for it; no synthetic draw reaches that. About 1 hourly close in 3,500 equals the close 30 hours earlier |
| **Real-data parity** | Run a new or changed engine against the reference on real catalog bars, train window only (Kraken and Binance, BTC and ETH, daily and hourly, costs at 1x and 2x); every disagreement becomes a hand-built regression test | `scripts/nautilus_parity_real.py` |
| **Stand-ins for recorded state** | A test that copies `config/`, a PLAN.md or a RUNLOG sets every value it depends on by key, inside the named entry, and never depends on what the repo has recorded so far (budgets, amendments, runs) | `edit_steady_entry` and `set_steady_budget` (#55), `real_folders` (#48), `without_prior_rows` (#59) |

Optuna objectives in tests must be module-level functions, and searches in tests use
`n_workers=1`.

---

## 8. Definition of done (this testing work)

- [x] Full, deep and slow tiers pass
  - Merge (2026-11-19): full 1003 passed (12 slow), deep 991 passed; `tests/test_dashboard.py` runs on its own (4a.7).
- [x] Bug log updated, including 5.2A and 5.2B
  - Merge: #8 and #9; #8–#27 were found in the merge.
- [ ] Mutation targets met for every area in 5.4; `tests/MUTATION_NOTES.md` lists every accepted survivor with a reason
  - Merge: `lab/validation/` done (100% of non-equivalent mutants, 35 equivalents listed). Runner, search, models and data not started.
- [x] Branch coverage 100% with `fail_under = 100`
  - Merge: 1390 statements, 402 branches, 0 missed.
- [ ] Demo rerun; the report and AGENTS.md figures updated
  - Merge: the demo runs on the merged code (small budget, scratch directory). The full rerun is 5.5.
- [x] Contract suite split out and parametrized over runners
  - Merge: osprey's `tests/contract/`, 8 runner entries (4a.5).
- [x] `uv run ruff check` clean
  - Merge: `.venv/bin/ruff check` passes.

## 9. Report back

Post this to the owner when done:

```
Tests: <n> total (<n> slow) — all passing (fast, full, deep)
Coverage: <x>% branch
Mutation score: validation <x>%, runner <x>%, search <x>%, models <x>%, data <x>%
Bugs found this round: <list, one line each: where, what, fix>
Demo after fixes: <headline numbers vs. before>
Anything you had to decide that the owner should know: <list>
```
