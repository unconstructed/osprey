# ml-vol-foundation: pre-registration (can a pretrained time-series model forecast BTC and ETH volatility?)

**Status: PRE-REGISTRATION, a plan only.** Written 2026-11-30 by `ml-researcher` at the owner's question, before any
code, forecast or result exists. Nothing was run, trained or downloaded for it, and no validate or test bar was read
(only text files were read: AGENTS.md, TESTING.md, research-methods.md, `lab/models/`, the demo report and the
vol-steady and protect-gains plans). It is committed before the code that runs it. Everything marked "owner" in
section 15 needs an answer before the build starts.

> **SCOUTING ONLY** for stage 2. Stage 1 is a forecasting test. Stage 2 uses the lab's reference engine
> (`lab/runner/portfolio.py` through `lab/runner/trend.py`'s executor), not NautilusTrader, with the placeholder costs
> of `config/costs.yaml`. A pass at stage 2 can only earn "worth a Nautilus build" (hard rule 3).

## In plain words

**The question.** Chronos-2 and TimesFM 2.5 are neural models pretrained on huge piles of time series. Without any
training on our data ("zero-shot"), can they predict how wild BTC and ETH will be over the next 5 and 20 days better
than the simple things we already have? And if they can, does sizing a strategy with that forecast make more money
after costs?

**Why doubt it.** Our own demo (synthetic data) found the trained model barely beat a plain moving-average estimate
(EWMA): a tie at 5 days, a 16% better score at 20 days. Sizing a dip buyer by the model's forecast then did *worse*
than not sizing (Sharpe -0.15 vs 0.32; AGENTS.md). Studies of pretrained models on markets find them useful as cheap
starting points, not as profit sources (research-methods.md). So the default belief is NO EDGE.

**The two stages.**
1. **Forecast quality** (train window only, then one validate look): does a pretrained model beat EWMA, a
   regression-style (HAR) model, a GARCH model and our LightGBM model on the same purged test rows?
2. **Strategy** (only if stage 1 passes): does a volatility-targeted wallet using that forecast beat the same wallet
   using EWMA, and beat holding the same average amount of crypto, after costs?

## 1. Hypotheses

- **H1 (stage 1):** a pretrained model's volatility forecast, with a two-number recalibration fitted on training rows
  only, beats the best baseline by at least 3% in QLIKE (section 5), by more than chance, in both assets and across
  years. **H0:** it does not.
- **H2 (stage 2):** a wallet whose crypto share is set by that forecast has a better Sharpe after costs than the same
  wallet set by EWMA, and than holding the same average share. **H0:** it does not.
- **Also reported, not tested for pass or fail:** the raw zero-shot forecast with no recalibration (the literal
  zero-shot question). It will probably lose on bias alone; the report says by how much and why.
- **The mechanism's prediction, stated first:** on synthetic data with real volatility clustering (GARCH) the
  recalibrated forecast should beat the long-run average easily (positive control); on shuffled data with no
  clustering it should not beat EWMA (negative control, section 6).

## 2. Prior looks (disclosure)

| # | What was seen | By | What it could inform here |
|---|---|---|---|
| P1 | The synthetic demo (2026-11-19): anchored LightGBM vs EWMA, naive and long-run at 5 and 20 days; vol-sized dip buy worse than plain | everyone | The horizons (5 and 20), the anchor, the expectation that 5 days is a tie |
| P2 | vol-steady run 0 (2026-11-24, NO EDGE) and the earlier Steady studies on the Kraken train window: realised-volatility scaling gave no edge | the lead, the owner | That volatility scaling itself may be worth nothing; stage 2's design |
| P3 | General knowledge: daily crypto volatility clusters, so EWMA and GARCH forecast it well | everyone | The prior that gains over EWMA are small |
| P4 | No forecast or score of any pretrained model on this data has been seen by anyone | n/a | Nothing |

The train window is not fresh (several studies ran on it), but no study here scored volatility forecasts on real bars.

## 3. Data and windows

- **Source:** the Kraken daily BTC and ETH panel (`lab.data.panel.load_panel`, snapshot `1746a21b75683e76`, bars and
  panel hashes as recorded for the other studies; the run checks the hashes and the row count before anything else,
  stop rule 2). Binance daily (same snapshot) is a robustness check (C6).
- **Stage 1:** closes up to **2023-01-01 00:00 UTC** only. Every frame must have `index.max() <= 2023-01-01`;
  a later bar stops the run (stop rule 3).
- **Validate** (2023-01-01 .. 2024-06-30): **one look for stage 1** (section 5, V1) and **one look for stage 2**
  (section 7). The two looks are disclosed together: the second is not independent of the first, because stage 1's
  look decides whether stage 2 exists.
- **Test window:** never read by anything here. Foundation models may have been pretrained on data that include our
  train window (section 14, weakness 1); the only clean data are after their training cutoffs, which lie in or after
  the test window. That is a question for the owner (Q5), not something this plan can fix.
- **Common test rows (the identical-rows rule):** every forecaster is scored on rows with index >= **540** of the
  train panel (about late June 2018; the exact close is recorded in the start record), the first row whose 512-value
  input is complete for both horizons. Models that train may use earlier rows for *training*, never for scoring.
  This drops January-June 2018 from the scored rows; disclosed.
- **Files only cross the lab/VPS boundary.** The lab writes `inputs.parquet` (the input series, closes <= 2023-01-01,
  SHA-256 recorded). A separate script on the VPS reads it and writes `forecasts.parquet`. The VPS never sees a bar
  after the cut, and the lab environment never needs torch (section 10).

## 4. Targets, forecasters and settings (exact)

**Target.** `y_vol_h` of `lab.models.labels.forward_vol(bars, h)`: the per-bar standard deviation (ddof 1) of the
next h daily log returns, h in {5, 20}, per asset. Annualise (x sqrt(365)) only where an annual number is needed
(stage 2).

**The input series of the pretrained models.** For each asset and horizon, v_h(t) = `naive_vol(bars, window=h)` at
close t (the trailing h-day volatility, a daily series that overlaps itself), as log v_h. Identity, pinned by a test:
`y_vol_h(t) = v_h(t + h)` bit for bit, so the h-step-ahead forecast of the series v_h *is* the forecast of the target,
and the input at t holds closes <= t only. The pretrained model forecasts step h of log v_h from the last 512 (or
128) values. No covariates, no BTC+ETH joint input (one series per call; keeps the trial count small).

**Pretrained models** (frozen weights; no fine-tuning, ever):

| Id | Model | Notes |
|---|---|---|
| FM-C | Chronos-2 (`amazon/chronos-2`) | quantile output; use the 0.5 quantile of log v_h |
| FM-T | TimesFM 2.5 (200M, PyTorch) | quantile output; use the 0.5 quantile of log v_h |

Context length C in {128, 512}; horizons {5, 20}. Everything else is the package's default (nothing tuned). Exact
package versions, the weights' revision and file SHA-256 are written into the start record (section 10).

**The three uses of a pretrained forecast f (log-scale median -> volatility = exp):**
- **V0 raw (zero-shot):** forecast = exp(median). No fitting. Reported, never a pass criterion.
- **V1 recalibrated:** fit log y = a + b log f on training rows by OLS (2 numbers), forecast =
  exp(a + b log f + resid_var / 2), the same log-normal fix as `AnchoredVolModel`. Trained on training rows only,
  purged as in section 5. **This is the confirmatory variant**, at C = 512 (section 5).
- **V2 stacked (description):** `AnchoredVolModel` (EWMA-anchored LightGBM, defaults of `train.make_model`) with one
  extra feature, log(f / ewma_vol_20). C = 512.

**Baselines** (all point in time, all scored on the same rows; none is tuned):

| Id | Forecaster |
|---|---|
| B1 naive | `naive_vol(bars, window=h)` |
| B2 long-run | `long_run_vol(bars)` |
| B3 EWMA | `ewma_vol_20` feature (= `baselines.ewma_vol`) |
| B4 LightGBM | `AnchoredVolModel` on the 15 features, seed 0, `train.make_model` defaults (unchanged) |
| B5 HAR | OLS of log y_h on log naive_vol(5), log vol_20, log vol_60, with the same log-normal fix; no new dependency |
| B6 GARCH(1,1) | parameters estimated with `statsforecast` on returns up to each refit date (expanding, min 365 returns, refit every 90 days), then the variance recursion run forward in lab code to close t and h-step-averaged; if `statsforecast` cannot expose the parameters, the lab fits by Gaussian MLE with scipy and B6 is labelled so |

**Best baseline** at each horizon = the baseline with the lowest mean QLIKE in section 5's CPCV on train (so the bar
is the strongest rival, chosen from the baselines only, never from the pretrained models). The AGENTS.md list also
names a rolling average (B1/B2) and `statsforecast` models (B6); a zero-shot pretrained model is the subject.

**Pooling.** BTC and ETH rows share date splits. B4, V1 and V2 train on both assets' training rows together (the
features are per-bar and scale-free). Scores are reported pooled and per asset.

## 5. Stage 1: evaluation and decision rules (fixed now)

**CPCV:** `lab.validation.splits.cpcv`, n_groups 6, n_test_groups 2 (15 splits), purge = embargo = h, on the train
window only. Zero-shot forecasts and B1-B3, B5 (past-only) and B6 (walk-forward) need no fitting but are scored on the
same test rows; B4, V1 and V2 fit on each split's train rows. A thin wrapper around the lab's pieces
(`lab/models/foundation.py`) restricts scoring to rows >= 540; `cpcv_evaluate` itself is not edited.

**Metrics** (`train.vol_metrics`): QLIKE (the primary: it punishes under-forecasting risk), `rmse_log`, `corr_log`;
plus rank IC (Spearman of forecast and truth, from `train.regression_metrics`) as a description.

**Confirmatory tests: exactly 4**, each V1 at C = 512 against the best baseline of that horizon:
(FM-C, h5), (FM-C, h20), (FM-T, h5), (FM-T, h20). A test passes only if **all** of:
- **C1** the mean over the 15 splits of pooled QLIKE is lower than the best baseline's by **>= 3%** (relative), and
  mean `rmse_log` is also lower;
- **C2** it beats the best baseline in **>= 11 of 15** splits;
- **C3** Holm-adjusted p < 0.05 over the 4 tests: one-sided stationary block bootstrap (mean block 40 days, 10,000
  resamples, seed 20261130) of the mean daily QLIKE difference, the daily loss pooled over assets and over the rows
  each date is scored (each row's loss taken from the splits that test it, averaged);
- **C4** the pooled loss difference is negative in **>= 4 of the 5 calendar years** 2018 (from row 540) .. 2022, and
  with 2020 removed the improvement is still >= 1.5%;
- **C5** BTC alone and ETH alone each improve by >= 1.5% (same sign, both).
- **C6 (description, can raise a flag but not decide):** the same test on Binance daily.

**Stage 1 verdict:**
- **EDGE (forecast):** at least one confirmatory test passes C1-C5, and the controls of section 6 pass.
- **INCONCLUSIVE:** a test passes C1 and C2 but fails C3-C5, or a control fails.
- **NO EDGE:** otherwise. This is the expected outcome.

**V1 (the validate look)**, earned only by EDGE (forecast): the passing configuration(s), frozen with their
calibration refit on all train rows, forecast 2023-01-02 .. 2024-06-24 (the closes whose h-day labels end by
2024-06-30; no later bar read). It must beat the same best baseline in pooled QLIKE (> 0%) with one-sided bootstrap
p < 0.05 (no multiplicity: frozen), in both assets. Fails: stage 2 is not run and the verdict is NO EDGE.

## 6. Controls (before any real bar; they decide whether the harness may be trusted)

Synthetic panels from `lab.data.synthetic` (no real bar). Each runs the full stage 1 pipeline (Chronos-2 and TimesFM,
V1, C = 512, h = 20, one asset) with a single test (no Holm).
- **Negative control:** 20 `shuffled_market` panels of 2190 days (seeds 0-19; shuffling destroys clustering).
  **3 or more of 20 pass C1-C5** for either model: stop rule 6 (triage, then the owner decides in writing).
- **Positive control:** 20 GARCH(1,1) panels (alpha 0.08, beta 0.90, Student-t(5), as vol-steady's M21 panels,
  seeds 10000-10019). V1 must beat B2 (long-run) in QLIKE on **>= 18 of 20** panels, else the pipeline is broken
  (stop rule 6). Beating EWMA here is a description, not a requirement.
- **Parity of the wrapper:** on one synthetic panel, B3's score through the wrapper equals `cpcv_evaluate`'s B3 score
  on the same rows to 1e-12 (it must, for rows >= the first aligned row; section 12).

## 7. Stage 2: the forecast as a vol-targeting input (own gates, fixed now)

**Run only if stage 1's verdict is EDGE (forecast) and its validate look V1 passes**, and only with the passing h = 20
configuration(s) (h = 5 alone does not run stage 2; the plan would need an amendment). The demo's sizing by forecast
volatility did not help, and vol-steady found no edge in realised-volatility scaling (P2); so this stage has its own
gates, an expected NO EDGE, and no inheritance from stage 1.

**The rule (the vol-steady rule with the volatility estimate replaced).** Hold BTC and ETH half and half, crypto share
s, the rest USDC. At each Monday close c, the forecast annualised is sigma_f(c) = f_20(c) x sqrt(365) (the average of
the two assets' forecasts); m = min(1, tau / sigma_f); q = floor(4m + 1e-9)/4; target (s q/2, s q/2). Orders fill at
the next open, as in `lab/runner/trend.py`'s executor (`in_force`, `run_states`), with `config/costs.yaml` costs.
Steady limits as read from `config/risk_levels.yaml` (every target passes `check_targets`, h = 0.02; the stage 2 run
refuses to start if the limits as read differ from 0.20 cash and 0.60 coin).

**Grid, no search:** s in {0.30, 0.40, 0.50, 0.60} x tau in {0.40, 0.60, 0.80, 1.00} = 16 cells, all fixed here, all
run for every forecast source. (s is the app's setting; tau is not user-facing and takes these four values.)

**Sources of sigma_f:** (R) trailing 20-day realised volatility (vol-steady's measure at L = 20), (E) EWMA B3,
(L) LightGBM B4, (F) each passing pretrained V1 forecast. Forecasts for L and F come from the production-style
`walk_forward_predict` schedule (min_train 730, retrain every 90 days, purged by 20): no model scored on data it
trained on. Stage 2 span: the first Monday at or after row 730 (about January 2019) .. 2022-12-31; the 730-row
minimum is the production schedule's and is why stage 2 starts later than stage 1.

**Comparators (every cell):** (X) hold the matched constant share: (s_bar/2, s_bar/2) with s_bar the strategy's own mean
share in force, bought at the start and left to drift (`portfolio.rebalance`, band 1.0), which is the question "does
timing beat simply holding less crypto?"; (H) buy-and-hold BTC; (M) 50/50 BTC/USDC monthly rebalance.

**Gates** (all on the equal-weight average of the 16 cells' daily returns unless a count is stated; Sharpe after
costs, annualised as `lab.validation.stats`):
- **S1 beats EWMA-sizing:** Sharpe(F) - Sharpe(E) >= **+0.10**, positive in >= 12 of 16 cells, one-sided paired
  stationary block bootstrap (block 20, 10,000, seed 20261201) p < 0.05.
- **S2 beats matched holding (X):** in >= 12 of 16 cells F has a higher Sharpe and a shallower max drawdown than X.
- **S3 costs doubled:** S1's Sharpe difference stays >= +0.05 with every cost doubled (`Costs.stressed(2.0)`).
- **S4 benchmarks:** F's Sharpe exceeds (H)'s and (M)'s over the stage 2 span (the AGENTS.md benchmark gate).
- **S5 years:** S1's Sharpe difference is positive with any one of the calendar years 2019-2022 removed.
- **S6 luck:** the Deflated Sharpe Ratio of F's average-cell return series, with the strict trial count of
  section 8, is >= 0.95 (`lab.validation.stats`; the effective count is reported next to it).
- **Verdict:** EDGE if S1-S6 all hold, then **one validate look** (2023-01-02 .. 2024-06-24 fills) with the frozen
  rule and calibrations: S1-S3 must hold again on the 16 cells (no search, nothing refit but the 90-day schedule).
  CANDIDATE (fails S6 only) and any other failure: INCONCLUSIVE or NO EDGE as in section 5's order. EDGE here means
  only "worth a Nautilus build"; the AGENTS.md gates (walk-forward Sharpe >= 1.0, PBO, plateau, Monte Carlo,
  regimes, the test window) are unchanged and come later, with the settings-range rules.

## 8. Trial counting (for the Deflated Sharpe and for honesty)

Every forecaster-horizon variant scored counts, whether or not it is confirmatory:

| Group | Count |
|---|---|
| B1-B6 x {5, 20} | 12 |
| V0 raw: 2 models x 2 contexts x 2 horizons | 8 |
| V1 recalibrated: 2 x 2 x 2 | 8 |
| V2 stacked: 2 models x 2 horizons (C = 512) | 4 |
| **Stage 1 total** | **32** |
| Stage 2: 16 cells x (R, E, L, + each passing F, at most 2) | at most 80 |
| **Strict total (DSR input)** | **at most 112** |

Controls and the Binance check are not selection and do not count; they are logged. Any variant added later (another
context, quantile, model, calibration) counts and needs a dated amendment before it is run. Amendments: at most 2.
No seed search: LightGBM seed 0, bootstrap seeds above, nothing else is drawn.

## 9. Compute and cost (estimates; Amendment A1 measures them before run 0)

| Item | Estimate |
|---|---|
| Pretrained forecasts, stage 1 | 8 configs x 2 assets x ~1650 rows = **~26k** series forecasts |
| Controls (40 panels x 2 models x ~1650 rows, one asset) | **~132k** |
| Validate looks | ~9k (stage 1), none new in stage 2 (the table is reused) |
| GPU time | **0.1-0.5 GPU-hours** if the VPS GPU does 100-500 forecasts/s at context 512 in fp32; **up to ~2.5 h** at 20/s. **Budget cap: 3 GPU-hours** |
| CPU (CPCV for B4/V1/V2, GARCH, bootstraps, stage 2 engine, controls) | ~20 CPU-minutes expected; **guard 60 CPU-minutes** |
| Money | $0 extra if the VPS is already paid for; at an hourly rental, at most 3 hours at its rate. **The owner states the rate and approves the cap (Q4); nothing is rented without that** |
| Tokens | **None.** These are not language models: no LLM API call, no token cost. (Each forward pass reads a 128- or 512-value series.) |

Stop rule 7 is the projection guard: A1 times a batch on the VPS and projects the run; above either cap the run does
not start and the owner is asked.

## 10. Dependencies, weights, licences, pinning, determinism

- **Isolation (recommended).** `torch`, `chronos-forecasting` and `timesfm` live only in a **separate environment on
  the VPS** (its own `requirements.txt` with exact versions in this folder), not in `pyproject.toml` or `uv.lock`
  (Python 3.13 support of these packages is unverified; an old interpreter there does not touch the lab). The lab
  environment gains at most **`statsforecast`** (for B6). Both need the owner's approval (hard rule 10; Q2).
- **Weights.** The lab may send network traffic only to the sources listed in `lab/data/`; a model hub is not one.
  **No weights are downloaded by this plan or by lab code.** The recommended route (Q1): the owner downloads each
  model once, on the VPS, from its official model page at a fixed revision, and places it in a git-ignored
  `data/models/<id>/`; the script then runs with the hub switched off (`HF_HUB_OFFLINE=1`) and refuses to start
  unless the weight files' SHA-256 equal the values recorded in the start record.
- **Licences.** To the best of this plan's knowledge both model cards state Apache-2.0; **the plan cannot check
  that offline.** The start record stores each model card's licence text hash at download, and the owner confirms
  that the licence allows use inside a commercial product's research and (later) paper accounts before stage 2.
- **Versions pinned in the start record:** model repo and revision, weight SHA-256, package versions, Python, torch,
  CUDA and driver versions, GPU model, and the lab commit and config hash.
- **Determinism.** fp32 only (no bf16/fp16, TF32 off); `torch.manual_seed(0)`; deterministic algorithms on
  (`CUBLAS_WORKSPACE_CONFIG=:4096:8`); no sampling (quantile outputs only); series in time order, fixed batch size 32.
  **A rerun of the whole forecast job on the same machine must give a byte-identical `forecasts.parquet`** (stop rule
  5). A 200-row sample is also run on CPU: GPU and CPU agree to relative 1e-3 or the difference is reported before
  any score is read. Lab code reads the table; inference inside Nautilus is never torch (stage 2's strategy loads a
  hashed table, as `reference.dip_buy` takes a forecast column). Serving a model in production is out of scope and
  would need its own plan and an owner ruling (Q3).
- **Training of lab models:** MLflow logging of each variant and the table's hash, as AGENTS.md requires (MLflow is
  already a dependency); LightGBM seed 0; `n_jobs=1`.

## 11. Protocol, stop rules and amendments

**Order of work:** (1) owner answers (section 15); (2) commit this plan; (3) build the code and tests, full tier with
100% branch coverage, deep profile and ruff passing; (4) A0: the controls of section 6 on synthetic data; (5) A1:
time the pretrained forecasts on the VPS and project the run; (6) run 0 (stage 1 on train) and RESULTS.md; (7) if EDGE
(forecast): one validate look; (8) if it passes: stage 2 on train, then its one validate look; one audit by
`backtest-auditor` at the end.

**Stop rules:**
1. No number counts unless the full test tier passed on the commit the run uses, with a clean tree.
2. The bars hash, a panel hash, a row count or the weights' SHA-256 differs from the record: stop.
3. A bar after 2023-01-01 00:00 UTC in stage 1 (or after the validate cut in a look): stop; nothing from that run is used.
4. A failed run is logged with its error and the rest goes on; a pool with a failed run makes the decisions it feeds MISSING.
5. A consistency stop (the table's input hash differs from the lab's recomputation; the forecast rerun is not
   byte-identical; GPU and CPU differ beyond 1e-3; a forecast at close t changes when later bars change) is a bug:
   stop, triage, fix with a regression test and a dated amendment, rerun. The old logs stay.
6. A control fails (section 6): stop; the owner decides in writing.
7. Projection guard: above 3 GPU-hours or 60 CPU-minutes the run does not start.
8. No threshold, test, gate or `config/` file changes after any result. A change before run 0 is a dated amendment.
9. At most 2 amendment runs; a crashed run is rerun as an amendment, never resumed.
10. The test window is never opened. The config hash covers this plan, the scripts, `lab/models/foundation.py`,
    `lab/models/train.py`, `lab/validation/*.py`, and the pinned values.

## 12. Code to build and its tests (TESTING.md section 7)

New code: `lab/models/foundation.py` (input series and export, forecast-table reader, V1 calibration, B5, B6
recursion, the wrapper around `cpcv`, the decision rules, the bootstraps, the stage 2 rule) and, outside `lab/`,
`research/ml-vol-foundation/forecast.py` (VPS script, torch), `run.py`, `run_validate.py`. No existing `lab/` file or
test is edited. Tests (synthetic data and a **stub forecaster** only: CI has no weights and no GPU; a test that needs
real weights is skipped unless an environment variable names them, and runs on the VPS):
- **Tamper the future:** change every bar from a cut on; every input series value, forecast-table row (through the
  stub), calibration, B5, B6 and walk-forward forecast before the cut is identical. Touch the present: changing
  close t moves the input at t. The calibration's training rows never include a label not fully known (purge,
  hypothesis, as `test_train_props.py`).
- **Known answers by hand:** v_h(t + h) = `y_vol_h(t)` bit for bit (the identity of section 4); the OLS
  recalibration; the log-normal fix; the GARCH recursion; QLIKE; the Holm adjustment; the stationary bootstrap
  against a hand resampler; relative improvement at exactly 3.0% (passes) and one ulp below (fails); 11 of 15
  splits (passes) and 10 (fails); 4 of 5 years; Holm p at 0.05 exactly; the 1.5% leave-2020-out and per-asset bounds.
- **Oracle:** a stub whose forecast equals the truth scores QLIKE 0 and passes C1-C5; a constant-bias stub fails
  after recalibration only by its noise.
- **Identical rows:** every forecaster is scored on the same test rows (rows >= 540, whatever its own warm-up).
- **Parity:** the wrapper's B3 and B4 scores equal `cpcv_evaluate`'s on the same rows to 1e-12; the table reader
  refuses a row after the cut, a duplicate, a missing or extra row, a hash mismatch and a wrong model id; the input
  export's SHA-256 is stable.
- **Determinism and crash recovery:** the forecast script resumes after a kill without changing any earlier row; a
  rerun on the stub is byte-identical.
- **Calibration under the null:** the shuffled controls' false-positive rate within a binomial band (slow, marked
  as the lab's other calibration tests are).
- **Stage 2:** with sigma_f = vol-steady's trailing measure, the rule equals `volsteady.vol_backtest` bit for bit; with
  tau above every sigma_f it is the always-in path from activation; accounting against `test_trend.vector_book`
  to 1e-12 at 1x and 2x; tamper-the-future on targets, orders and fills; orders hash the same at 1x, 2x and five
  wallet sizes; every S1-S6 threshold at its boundary; every reported number recomputed from its inputs.
- **Hand breaks** (a scratch copy; each deliberate break must fail a test) in the manner of #56-#74: shift the input one
  row, take the 0.9 quantile, skip the purge, fit the calibration on test rows, drop a threshold's equality, pool
  years wrongly, take the best baseline over the pretrained models, and so on; the number and result go in the bug log.

## 13. What counts as NO EDGE, and what is reported either way

- **NO EDGE (forecast):** no confirmatory test passes C1-C5. The report still lists every variant: V0, V1, V2,
  baselines, QLIKE / `rmse_log` / `corr_log` / rank IC per split, per asset, per year, and **where each pretrained
  model loses** (the demo's lesson: 5 days is probably a tie).
- **NO EDGE (strategy):** stage 1 passes but a stage 2 gate fails. Then the forecast may still be offered as a
  description, not a strategy input.
- **A pass anywhere is not an approval.** It earns a Nautilus build, a settings-range pre-registration with
  `risk-officer`, the full AGENTS.md gates, the audit, the test window run once, and 4 weeks on paper accounts.
- If NO EDGE at stage 1, the plan stops there, the cost is the forecast job, and no strategy trial is added.

## 14. Known weaknesses

1. **Pretraining contamination.** The pretrained models may have seen BTC and ETH prices up to their cutoffs, perhaps
   including 2018-2022. That can make zero-shot look better than it will live. It cannot be removed on train or
   validate. A pass is therefore a candidate until a clean period (paper trading, or the test window if the owner ever
   chooses so) confirms it. A fail is unaffected.
2. **Weak baselines risk:** a baseline untuned beyond defaults is a fair, not a hard, rival; LightGBM's defaults were set
   on synthetic data. We compare to the best of six, which is demanding.
3. **Rows from January-June 2018 are not scored** (the 512-value context).
4. **Overlapping labels and series:** v_h and y_vol_h overlap; the purge, embargo and block bootstrap handle the
   overlap but the 15 CPCV splits are not independent.
5. **Two assets that move together** give fewer independent observations than the row count suggests.
6. **Stage 2 cannot use vol-steady's shift test** (timing shifted against random weeks); it relies on the matched hold
   (X), EWMA sizing (E) and the bootstrap. Weaker than vol-steady's luck controls; disclosed.
7. **A model that needs a GPU may not be deployable** in the app at all; passing here would raise a serving question
   (Q3), not answer it.
8. **No clean Binance-only or hourly test;** daily only.

## 15. Questions for the owner (recommendation first)

1. **Weight downloads.** The lab may only contact the sources in `lab/data/`; a model hub is not listed.
   *Recommend:* you download Chronos-2 and TimesFM 2.5 yourself, once, on the VPS, at a fixed revision, check their
   SHA-256 and licence text, and put them in `data/models/`; the lab runs offline. *Alternative (not recommended):*
   add the hub to the allowed sources. May the plan proceed on the recommended route?
2. **Dependencies (hard rule 10).** *Recommend:* approve `torch`, `chronos-forecasting` and `timesfm` in a separate VPS
   environment only (not `pyproject.toml`), and `statsforecast` in the lab environment (CPU, small). If you decline
   `statsforecast`, B6 is fitted with scipy and the plan says so. OK?
3. **"No LLM in the trade path."** These are time-series transformers, not language models. *Recommend:* allow them as
   an offline forecaster that writes a hashed table, which a backtest reads. Whether a GPU model may ever run in
   production is a later decision with its own plan. Do you agree with that reading?
4. **VPS and money.** *Recommend:* a cap of 3 GPU-hours and 60 CPU-minutes, with a measurement run first (A1). What GPU,
   what hourly rate (or $0 if owned)? Nothing is rented without your word.
5. **Contamination.** *Recommend:* treat any pass as a candidate only and confirm forward on paper accounts, not by
   opening the test window. Or do you want the test window used once for this, knowing it is then burned for the
   strategy? (Recommend: no.)
6. **Defaults you may change before run 0:** the 3% QLIKE margin, 11 of 15 splits, +0.10 Sharpe, 12 of 16 cells, DSR
   0.95. *Recommend:* keep them. After the first result they are frozen (stop rule 8).
7. **Validate looks:** two (stage 1 forecast quality; stage 2 strategy), disclosed together. *Recommend:* accept; stage 2
   runs only after a clean stage 1.

## 16. Looks at the data

| # | What | Window | Result |
|---|---|---|---|
| none | Nothing real has been read for this study. | n/a | n/a |
