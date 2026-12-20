# How to work in the Strategy Lab

A task-by-task guide for the owner and the agent team. [AGENTS.md](AGENTS.md) and [TESTING.md](TESTING.md) are the source of truth: this file says where to look and which command to run, and does not repeat their rules. If this file and those two disagree, they win; fix this file.

## Contents

1. [Set up your machine](#set-up-your-machine)
2. [Run the tests](#run-the-tests)
3. [Run the demo](#run-the-demo)
4. [Build the data catalog](#build-the-data-catalog)
5. [Run a backtest](#run-a-backtest)
6. [Search parameters](#search-parameters)
7. [Audit a strategy](#audit-a-strategy)
8. [Add a strategy or a study](#add-a-strategy-or-a-study)
9. [Add a prediction model](#add-a-prediction-model)
10. [Paper and export](#paper-and-export)
11. [Dashboard](#dashboard)
12. [Ask the owner first](#ask-the-owner-first)
13. [Troubleshooting](#troubleshooting)

Read [AGENTS.md](AGENTS.md) first, then [TESTING.md](TESTING.md) (section 5 is the open work order), then the section here for the task at hand. The role files are in `.claude/agents/`; who owns what is AGENTS.md "Desk roles".

## Set up your machine

macOS or Linux, git, about 50 GB free disk, [uv](https://docs.astral.sh/uv/) and Python 3.13 (NautilusTrader v2 needs 3.13 or 3.14).

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
uv python install 3.13
git clone https://github.com/unconstructed/osprey.git && cd osprey
uv sync                                                    # every dependency in pyproject.toml, dev tools included; uv.lock is committed
uv run python -c "import nautilus_trader as nt; print(nt.__version__)"   # must start with "2."
```

Keep a read-only NautilusTrader clone for the v2 API (the published tutorials use v1). Never build or install from it:

```bash
mkdir -p ~/code && cd ~/code
git clone https://github.com/nautechsystems/nautilus_trader.git && cd nautilus_trader
git fetch --tags && git checkout v2.0.0rc9   # must match the version pinned in pyproject.toml
```

Look in `python/examples/` (runnable v2 examples), `docs/` (concepts) and `RELEASES.md` (read before every upgrade).

Optional packages (`ray[tune]`, `vectorbt`, a validation-statistics library, `statsforecast`, Chronos-2, TimesFM) are listed in AGENTS.md setup step 2: ask the owner before adding any. `.gitignore` keeps `/data/`, `/results/`, `/mlruns/` and keys (`.env*`) out of git; the leading slash keeps `lab/data/` tracked.

## Run the tests

Tiers, times, profiles and markers: [TESTING.md section 2](TESTING.md#2-setup). Rules for agents (triage first, never weaken a test, `@example` regressions, seeds, `n_workers=1`): [section 1](TESTING.md#1-rules-for-the-agent). Patterns for new tests: [section 7](TESTING.md#7-patterns-for-new-tests).

```bash
uv run pytest -m "not slow" -n auto                          # quick: every change
uv run pytest -n auto --cov --cov-branch                     # full: before merging (about 45 min at -n 4)
HYPOTHESIS_PROFILE=deep uv run pytest -m "not slow" -n auto  # deep: before merging changes to lab/
```

To feed the dashboard, run the full tier with two report flags ([Test health](#test-health-junit-and-coverage)).

Open testing work is [TESTING.md section 5](TESTING.md#5-open-work-in-order): 5.4 (mutation testing beyond `lab/validation/`) and 5.5 (the demo rerun); the rest is done. When an item is finished, set it to `done` under `open_work` in `dashboard/status.json`, and tick its box in [TESTING.md section 8](TESTING.md#8-definition-of-done-this-testing-work).

**Mutation testing**, one area at a time ([TESTING.md 5.4 and section 6](TESTING.md#6-mutation-testing-notes-mutmut-38)):

```bash
HYPOTHESIS_PROFILE=fast uv run mutmut run --max-children 4
uv run mutmut results            # lists survivors
uv run mutmut show <name>        # shows one mutant's diff
```

Delete `mutants/` between configuration changes. Kill real survivors with tests; list each accepted equivalent in `tests/MUTATION_NOTES.md` with a reason. Save each area's numbers for the dashboard ([Mutation results per area](#mutation-results-per-area)). Report back in the format of [TESTING.md section 9](TESTING.md#9-report-back).

## Run the demo

```bash
uv run python scripts/demo.py --trials 150 --workers 4
```

The pipeline end to end on synthetic data with the reference backtester. **Demo numbers are never strategy results.** The full rerun is open item [TESTING.md 5.5](TESTING.md#55-rerun-the-demo-and-update-the-docs): commit the report it writes to `reports/demo/<date>.md`, update AGENTS.md "What the demo taught us", set 5.5 to `done` in `dashboard/status.json` and rebuild the dashboard. Parallel searches aren't bit-reproducible, so numbers won't match exactly; re-running logged parameters is exact.

## Build the data catalog

Owner: `data-engineer`. Built (milestone 1). Sources and the pipeline: AGENTS.md "Data".

```bash
uv run python -m lab.data.build --sources kraken,binance   # download, check, write the catalog and SNAPSHOT.json
```

`data/` is git-ignored, so each machine builds its own catalog. Other data steps: `lab/data/bold.py` (momentum-bold bars), `stocks.py` and `stock_mixes.py` (French and FRED stock data), `swap_costs.py` (read-only 0x cost probe); each module's docstring has its command. Commit data quality reports to `reports/data/` (the dashboard reads `reports/data/*.md`).

### SNAPSHOT.json and the dashboard

The dashboard reads `data/catalog/SNAPSHOT.json` leniently and shows these keys when present:

| Key | Meaning |
|---|---|
| `snapshot_id` (or `id`) | The ID every backtest records |
| `created` | When the snapshot was written |
| `sources` | The sources, as a list or an object |
| `series` | A list of `{instrument, source, bar, start, end, rows, gaps}` |

With any other shape, the dashboard lists the file's top-level keys and shows a warning.

## Run a backtest

The contract (`lab/runner/interface.py`): [TESTING.md 4a.5](TESTING.md#4a5-the-backtest-contract). The engines and what each is for: AGENTS.md "Starter code" and "Built since the starter code". In short: `lab/runner/nautilus.py` (one asset) and `lab/runner/nautilus_portfolio.py` (any assets, `npf.run(portfolio.rebalance_mix, params, panel, costs)` on a panel from `portfolio.make_mix_panel`) give every result that counts; `reference.py` and `portfolio.py` are for tests and scouting only. Costs are always on (AGENTS.md "Costs").

```bash
uv run python scripts/nautilus_throughput.py                 # trials per hour per core; time this before any big sweep
uv run python scripts/nautilus_parity_real.py --interval 1h  # Nautilus vs reference on real train bars
uv run python scripts/nautilus_portfolio_parity_real.py      # the same for the multi-asset runner
```

A `run_one` command line is planned (AGENTS.md "Commands"), not built; studies run through their own `research/<study>/run.py`.

## Search parameters

How the search works, splits and trial logging: AGENTS.md "Running many simulations" and "Splits". Each study logs every trial to `results/<study>/` (git-ignored; the dashboard lists each folder except `results/tests/`). Copy a finished study into MLflow and browse it from the repo root:

```bash
uv run python -m lab.tracking.mlflow_log results <study>
uv run mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db   # plain `mlflow ui` opens an empty store
```

Run important searches twice with different seeds; a large difference flags a fragile strategy. Multi-machine sweeps (`ray[tune]`) need the owner's OK.

## Audit a strategy

Owner: `backtest-auditor`. The gates, settings ranges and test-window rule: AGENTS.md "Validation gates". An audit counts only if the full test tier passed on that commit (hard rule 11).

1. On train + validate: walk-forward, CPCV, DSR with every trial counted, PBO, the plateau, Monte Carlo drawdowns, costs doubled, the benchmarks.
2. Only after everything else passes, open the test window, once; it is then burned for that strategy.
3. Write `reports/<name>/<YYYY-MM-DD>.md` and its JSON sidecar `reports/<name>/<YYYY-MM-DD>.json` ([audit JSON schema](#audit-json-schema)). The dashboard reads only the JSON. **Missing numbers fail, never pass.**

Gate keys in the audit JSON: `wf_oos_sharpe`, `wf_oos_sharpe_2x_costs`, `dsr`, `pbo`, `plateau_retention`, `mc_p95_max_drawdown`, `beats_benchmarks`, `regime_max_profit_share`, `final_test`. A `lab.validation.audit` command line is planned, not built.

## Add a strategy or a study

Owner: `quant-researcher` (or `ml-researcher` for model-using strategies), with `risk-officer` for the allowed ranges. Rules: AGENTS.md hard rules, "Strategies to build first" (keep free parameters ≤ 4, benchmarks), "Self-directed tool studies" and "Settings ranges". Ideas waiting their turn: `research/BACKLOG.md`.

- **A study** lives in `research/<name>/`: `PLAN.md` pre-registered before any result, then `run.py`, `RESULTS.md` and the auditor's `AUDIT.md`. Its rule goes in `lab/runner/<name>.py` with tests (TESTING.md section 7, including tamper-the-future, and a NautilusTrader twin tested to 1e-9 for anything that counts). Copy the shape of a finished one, such as `research/stock-mixes/`.
- **A strategy** lives in `strategies/<name>/` (`strategy.py`, `params.yaml`, `README.md`, which logs every look at the validate window). Its decision logic is one plain-Python function a thin Nautilus strategy calls (AGENTS.md "What's left to build" item 6). None exists yet; the dashboard shows a strategy as Built once `strategy.py` exists.

Handoff: researcher and `risk-officer` pre-register → `backtest-auditor` → `risk-officer` → paper model accounts → owner → export.

## Add a prediction model

Owner: `ml-researcher`. What is built in `lab/models/`, the lessons from the demo and the `on_bar` example: AGENTS.md "Starter code" and "Prediction models". In short: pick a target more predictable than price direction, compute features and labels point in time, use purged CPCV, beat naive baselines, judge by strategy profit after costs on NautilusTrader, never retrain inside a backtest window. MLflow model versions are not built yet. New forecasting packages need the owner's OK.

## Paper and export

No crypto strategy has passed an audit yet. The steps (AGENTS.md "Ready for production"): PASS on every gate, at least 4 weeks on paper model accounts at the default and the riskiest allowed combination, the owner's approval, then `risk-officer` writes `exports/<name>/config.yaml` (never a key in it). `exports/stock-mixes/` holds the plain stock mixes the app offers (a self-directed tool study, not a gated strategy).

Record paper status in `dashboard/status.json`, then rebuild the dashboard:

```json
"strategies": {
  "rebalance-steady": {"paper": {"status": "in_progress", "started": "YYYY-MM-DD", "note": ""}}
}
```

## Dashboard

`dashboard/index.html` is one self-contained HTML page. `scripts/build_dashboard.py` builds it from files in this repo. [dashboard/README.md](dashboard/README.md) describes each section of the page.

### View it

Open [dashboard/index.html](dashboard/index.html) in a browser. It works from `file://` with no network: no CDN, no web fonts. GitHub shows the file's source, not the page. The header shows when the page was built (UTC) and from which git commit and branch.

### Rebuild it

From the repo root:

```bash
python3 scripts/build_dashboard.py                 # read repo root (cwd), write dashboard/index.html
uv run python scripts/build_dashboard.py           # same, inside the project env
python3 scripts/build_dashboard.py --root PATH     # read another checkout
python3 scripts/build_dashboard.py --out PATH      # write elsewhere (default: <root>/dashboard/index.html)
python3 scripts/build_dashboard.py --json PATH     # also write the collected data as JSON
python3 scripts/build_dashboard.py --sample --out /tmp/sample.html   # synthetic preview, SAMPLE banner, never writes into the repo by default
```

The builder uses the Python standard library only, so plain `python3` works without the project environment. It needs no third-party package; YAML files are only listed by path, never parsed. It prints a one-line summary of what it found and where it wrote. A missing, empty or broken input never stops it; the problem shows up in the page's Warnings section.

Rebuild and commit `index.html` when its inputs change: a status edit, a new audit, a new report. Test health, the data snapshot and search runs come from git-ignored files on your machine. A committed page shows whatever was on the builder's machine when it was built.

### Inputs

All inputs are optional. A missing one shows an empty state with a one-line hint on how to fill it.

| Dashboard section | Reads | In git | Made by | Status |
|---|---|---|---|---|
| Milestones, gates, launch strategies | `AGENTS.md`: the `## Milestones`, `## Validation gates` and `## Strategies to build first` tables | Yes | The owner | built |
| Definition of done, bug-log count, open work | `TESTING.md`: section 8 checkboxes, the section 4 bug table, the `### 5.N` headings | Yes | Tick boxes and add bug rows as work gets done | built |
| Hand-kept status | `dashboard/status.json` | Yes | The team, by hand ([format](#dashboardstatusjson)) | built |
| Test run | `results/tests/junit.xml` | No | [Full tier with JUnit report](#test-health-junit-and-coverage) | built |
| Coverage | `results/tests/coverage.json` | No | [Full tier with JSON coverage report](#test-health-junit-and-coverage) | built |
| Mutation score | `results/tests/mutation/<area>.json` | No | [Copied from mutmut per area](#mutation-results-per-area) | built |
| Data snapshot | `data/catalog/SNAPSHOT.json` | No | `lab.data.build` ([format](#snapshotjson-and-the-dashboard)) | built |
| Data quality reports | `reports/data/*.md` | Yes | `data-engineer` | built |
| Search runs | Each folder in `results/` except `results/tests/`: Parquet file count, Optuna journal (`*.log`, `*.journal`, `journal*`), last modified | No | `lab/search/study.py` and each study's `run.py` | built |
| Audits | `reports/<strategy>/<YYYY-MM-DD>.json` | Yes | `backtest-auditor` ([schema](#audit-json-schema)) | none yet |
| Exports | `exports/<name>/config.yaml`: path and last-modified only, never parsed | Yes | `risk-officer` | `exports/stock-mixes/` |
| Strategy folders | `strategies/<name>/`: whether `strategy.py`, `params.yaml`, `README.md` exist | Yes | `quant-researcher` | none yet |
| Git commit and branch | `git rev-parse`; "unknown" if that fails | - | git | built |
| Reports | Every `reports/**/*.md`, newest first | Yes | The demo, `data-engineer`, `backtest-auditor`, milestone and director reviews | built |

`reports/demo/` and `reports/data/` are not strategies.

### Test health: JUnit and coverage

Run the full tier with two report flags, then rebuild. From the repo root:

```bash
uv run pytest -n auto --cov --cov-branch --cov-report=term --cov-report=json:results/tests/coverage.json --junitxml=results/tests/junit.xml
python3 scripts/build_dashboard.py
```

That is the full tier from TESTING.md (`uv run pytest -n auto --cov --cov-branch`) plus:

| Flag | Writes | The dashboard shows |
|---|---|---|
| `--junitxml=results/tests/junit.xml` | pytest's JUnit XML report | Total, passed, failed, errors, skipped, time, timestamp |
| `--cov-report=json:results/tests/coverage.json` | coverage.py's JSON report | `totals.percent_covered`, and the lowest-covered files from `files.*.summary.percent_covered` |
| `--cov-report=term` | Nothing | Keeps the coverage table in your terminal; any `--cov-report` flag replaces the default one |

pytest and pytest-cov create `results/tests/` if it is missing. Both files are git-ignored. Use the full tier, not the quick tier, so the counts include the slow tests. A result only counts if the full tier passed on that commit.

The same two inputs from separate runs, if you prefer:

```bash
uv run pytest -n auto --junitxml=results/tests/junit.xml
uv run pytest -n auto --cov --cov-branch --cov-report=json:results/tests/coverage.json
```

### Mutation results per area

The dashboard reads one file per area, `results/tests/mutation/<area>.json`. It is mutmut's own stats file, copied after each area's run.

| `<area>` | Code mutated | Test files (TESTING.md 5.4) | Target |
|---|---|---|---|
| `validation` | `lab/validation/` | Not listed in 5.4; see [5.3](TESTING.md#53-close-the-mutation-testing-gaps-in-labvalidation) | ≥ 90% |
| `runner` | `lab/runner/reference.py` | `test_backtester_props.py`, `test_search.py` | ≥ 90% |
| `search` | `lab/search/` | `test_search_props.py`, `test_search.py` | ≥ 80% |
| `models` | `lab/models/` | `test_features_leakage.py`, `test_labels_props.py`, `test_train_props.py`, `test_artifacts_loaders.py`, `test_models.py` | ≥ 80% |
| `data` | `lab/data/loaders.py` | `test_artifacts_loaders.py` | ≥ 80% |

For each area, from the repo root:

```bash
rm -rf mutants/                                   # delete between configuration changes
# set [tool.mutmut] in pyproject.toml for this area (TESTING.md 5.4 and section 6)
HYPOTHESIS_PROFILE=fast uv run mutmut run --max-children 4
uv run mutmut results                             # kill real survivors or document them, then run again
uv run mutmut export-cicd-stats                   # writes mutants/mutmut-cicd-stats.json
mkdir -p results/tests/mutation
cp mutants/mutmut-cicd-stats.json results/tests/mutation/validation.json   # use this area's name
python3 scripts/build_dashboard.py
```

Copy the file right after the area's final run. The next area's `rm -rf mutants/` deletes it.

The dashboard reads the keys mutmut 3.8 writes: `killed`, `survived`, `timeout`, `suspicious`, `no_tests`, `skipped`, `total`, `segfault` and `check_was_interrupted_by_user`. It shows `segfault` when it is not 0, and warns that the counts are partial when `check_was_interrupted_by_user` is not 0. It computes:

```
score = (killed + timeout) / (killed + timeout + survived)
```

TESTING.md's baseline for `lab/validation/` is consistent with this formula: 492 killed, 3 timed out, 123 survived → 495/618 = 80%. `no_tests` mutants are not in the score. That matters because mutmut mutates all of `lab/` even when the config names one area (TESTING.md section 6). mutmut's own percentage (its `badge` command) divides by every mutant except skipped ones, so it can come out lower.

Optional: add `"equivalent": <n>` by hand to the copied file. `<n>` is the number of that area's survivors listed in `tests/MUTATION_NOTES.md`. The dashboard then also shows:

```
score_excluding_equivalent = (killed + timeout) / (killed + timeout + survived - equivalent)
```

The 5.3 target, "≥ 90% of non-equivalent mutants killed", is this second number.

### dashboard/status.json

The only file of hand-typed status. Edit it, rebuild, and commit both.

```json
{
  "updated": "YYYY-MM-DD",
  "note": "free text shown at the top",
  "milestones": {"0": {"status": "not_started", "note": "Starter code not yet copied into this repo"}},
  "open_work": {"5.1": "not_started"},
  "strategies": {"rebalance-steady": {"paper": {"status": "not_started", "started": null, "note": ""}}}
}
```

| Key | Holds |
|---|---|
| `updated` | Date of the last edit |
| `note` | Free text shown at the top of the page |
| `milestones."0"` to `milestones."5"` | `status` and `note` for each milestone |
| `open_work."5.1"` to `open_work."5.7"` | Status of each TESTING.md section 5 item |
| `strategies.<name>.paper` | The paper model account: `status`, `started` (a date or `null`), `note` |

Status values: `not_started`, `in_progress`, `done`, `blocked`. Any other value is shown as typed, with a warning. Mark a milestone `done` only when its "Done when" in AGENTS.md is met.

### Audit JSON schema

Schema `osprey.audit/1`. One file per audit, written by the audit step next to its report: `reports/<strategy>/<YYYY-MM-DD>.json` beside `reports/<strategy>/<YYYY-MM-DD>.md`. The newest date per strategy is the latest audit. Older files are its history; the dashboard shows their count and verdict trail.

The shape, with `null` where the audit fills in a number. Thresholds shown are AGENTS.md's defaults, except `regime_max_profit_share`, which AGENTS.md states only in words; confirm its number, and `<` versus `<=`, with the owner. Write the thresholds you actually used.

```json
{
  "schema": "osprey.audit/1",
  "strategy": "dip-buy-balanced",
  "date": "YYYY-MM-DD",
  "risk_level": "balanced",
  "verdict": "INCOMPLETE",
  "git_commit": "<short commit hash>",
  "data_snapshot": "<snapshot id>",
  "seed": null,
  "n_trials": null,
  "effective_trials": null,
  "window": {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD"},
  "test_window_opened": false,
  "gates": {
    "wf_oos_sharpe":           {"value": null, "threshold": 1.0,  "op": ">=", "pass": null},
    "wf_oos_sharpe_2x_costs":  {"value": null, "threshold": 0.5,  "op": ">",  "pass": null},
    "dsr":                     {"value": null, "threshold": 0.95, "op": ">=", "pass": null},
    "pbo":                     {"value": null, "threshold": 0.25, "op": "<=", "pass": null},
    "plateau_retention":       {"value": null, "threshold": 0.70, "op": ">=", "pass": null},
    "mc_p95_max_drawdown":     {"value": null, "threshold": null, "op": "<=", "pass": null, "note": "risk budget TBD"},
    "beats_benchmarks":        {"value": null, "pass": null},
    "regime_max_profit_share": {"value": null, "threshold": 0.5,  "op": "<",  "pass": null},
    "final_test":              {"value": null, "pass": null, "note": "run once at sign-off"}
  },
  "metrics": {"wf_oos_sharpe": null, "cagr": null, "max_drawdown": null, "n_trades": null, "walk_forward_efficiency": null},
  "benchmarks": {
    "buy_hold_btc":    {"sharpe": null, "max_drawdown": null},
    "rebalance_50_50": {"sharpe": null, "max_drawdown": null},
    "random_entry":    {"sharpe_median": null, "sharpe_p95": null}
  },
  "equity": {"dates": [], "series": {"strategy": [], "buy_hold_btc": [], "rebalance_50_50": []}},
  "report_md": "reports/dip-buy-balanced/YYYY-MM-DD.md"
}
```

| Field | Type | Meaning |
|---|---|---|
| `schema` | string | Always `osprey.audit/1`. Any other value: the file is skipped with a warning |
| `strategy` | string | The strategy's folder name |
| `date` | string | Audit date, `YYYY-MM-DD`; matches the file name |
| `risk_level` | string | `steady`, `balanced` or `bold` |
| `verdict` | string | `PASS`, `FAIL` or `INCOMPLETE`, as the auditor judged it |
| `git_commit` | string | The commit the audit ran on |
| `data_snapshot` | string | The snapshot ID from `SNAPSHOT.json` |
| `seed` | integer | The seed used |
| `n_trials` | integer | Every trial run for this strategy, failures included |
| `effective_trials` | number | The effective trial count used for DSR |
| `window` | object | `start` and `end` dates of the data the audit used |
| `test_window_opened` | boolean | `true` once the final test window has been run. It is burned after that |
| `gates` | object | The nine gates below. Each has `value`, `pass` (`true`, `false` or `null`) and an optional `note`. Gates with a numeric threshold also have `threshold` and `op` (`>=`, `>`, `<=` or `<`). `beats_benchmarks` has a `true` or `false` value |
| `metrics` | object | `wf_oos_sharpe`, `cagr`, `max_drawdown`, `n_trades`, `walk_forward_efficiency` |
| `benchmarks` | object | `buy_hold_btc` and `rebalance_50_50` with `sharpe` and `max_drawdown`; `random_entry` with `sharpe_median` and `sharpe_p95` |
| `equity` | object | `dates`, and one series per name (`strategy`, `buy_hold_btc`, `rebalance_50_50`), each as long as `dates`. The chart normalises each series to 1 at the start |
| `report_md` | string | Repo-relative path of the Markdown report |

The nine gate keys, in AGENTS.md table order, with the label the dashboard shows:

| Key | Dashboard label | Default (AGENTS.md) |
|---|---|---|
| `wf_oos_sharpe` | Walk-forward OOS Sharpe after costs | ≥ 1.0 |
| `wf_oos_sharpe_2x_costs` | Same, costs doubled | > 0.5 |
| `dsr` | Deflated Sharpe Ratio | ≥ 0.95 |
| `pbo` | Probability of Backtest Overfitting | ≤ 0.25 |
| `plateau_retention` | Parameter plateau (+/-20% keeps Sharpe) | ≥ 0.70 (keeps ≥ 70% of the Sharpe) |
| `mc_p95_max_drawdown` | Monte Carlo p95 max drawdown | ≤ the risk level's budget (TBD) |
| `beats_benchmarks` | Beats benchmarks | Better risk-adjusted return than buy-and-hold BTC and 50/50 rebalance over the walk-forward |
| `regime_max_profit_share` | No single regime makes most of the profit | No single regime produces most of the profit. AGENTS.md gives no number; this schema encodes it as a share of total profit, threshold 0.5 |
| `final_test` | Final test window (run once) | Sharpe within a reasonable distance of walk-forward; no new failure modes |

**The dashboard does not re-judge values against thresholds.** It shows the thresholds in the file, because those are what the auditor used, and the owner may change them. It derives each strategy's state from the gates' `pass` flags only:

| Gate `pass` flags in the latest audit | State shown |
|---|---|
| Any gate is `false` | FAIL |
| All nine are `true` | READY FOR PAPER |
| The other eight are `true`; only `final_test` is pending | AWAITING FINAL TEST |
| Anything else: some `null` or missing | INCOMPLETE |
| The newest dated file can't be used (invalid JSON, unknown `schema`, not an object) | UNREADABLE |

A missing gate key counts as not passed: missing numbers fail, never pass. If `verdict` says `PASS` but the derived state is not READY FOR PAPER, the page shows an integrity warning. Write `verdict` to match the flags: `PASS` for READY FOR PAPER, `FAIL` for FAIL, `INCOMPLETE` for the other two states. Other mismatches get an ordinary warning. A gate marked `pass: true` with no finite `value` or `threshold` behind it (every gate except `beats_benchmarks` and `final_test`) also gets an integrity warning; its flag still decides the state.

Invalid JSON, an unknown `schema` or a file that is not a JSON object: the file can't be used, and the page still renders. It keeps its date in the history as UNREADABLE. If it is the newest file for the strategy, the strategy shows UNREADABLE with an integrity warning: an older audit is never promoted to latest in its place.

### Strategy lifecycle

The dashboard lists every strategy it finds in the AGENTS.md launch table, `strategies/*`, `reports/<strategy>/*.json` and `exports/*`, and shows how far each has got:

| Stage | Reached when |
|---|---|
| Planned | Listed, nothing built yet |
| Built | `strategies/<name>/strategy.py` exists |
| Audited | At least one audit JSON exists |
| Ready for paper | The latest audit's state is READY FOR PAPER |
| Paper | `status.json` paper status is `in_progress` or `done` |
| Exported | `exports/<name>/config.yaml` exists |

Approval for production is the owner's decision. The dashboard only reports state.

### Preview with sample data

```bash
python3 scripts/build_dashboard.py --sample --out /tmp/sample.html
```

`--sample` fills the page with synthetic data made at run time and puts a "SAMPLE DATA - not real results" banner on it. Without `--out`, it writes `osprey-dashboard-sample.html` to the system temp folder and prints the path. The synthetic tree is made in a temp folder and deleted after the build. `--sample` refuses (exit code 2) an `--out` inside a git checkout, this one or any other. **Never commit a sample page.**

### What the dashboard never does

- Contact the network. The page loads nothing from outside.
- Re-judge gate values. It shows the auditor's numbers and derives state from `pass` flags.
- Approve anything. Production approval is the owner's.
- Read secrets. Export configs are listed by path and time, never parsed.
- Write sample data into a git checkout. `--sample` refuses an `--out` inside one.
- Stop on bad input. Each problem becomes an entry in the page's Warnings.
- Run tests, searches or backtests. It reads files, and asks git for the commit and branch.
- Need a dependency. Standard library only.

No number on the page is typed by hand, except what is in `dashboard/status.json` (and an optional `equivalent` count in a mutation file).

## Ask the owner first

Hard rule 10 and "Token cost: warn first" in AGENTS.md: ask before adding a dependency; changing `config/splits.yaml`, `costs.yaml` or `risk_levels.yaml` (and their stock twins); or anything that costs money (cloud machines, paid data, a large token spend). Also the owner's alone: validation thresholds (`lab/search/report.py: gates`), approving a strategy for production, and loosening a risk limit or widening an approved range.

## Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| `nt.__version__` starts with `1.` | A plain `nautilus_trader` install resolves to the old 1.x line | `uv sync` from the repo root; `pyproject.toml` pins `nautilus_trader==2.0.0rc9` |
| Tutorial code doesn't match the API | The published tutorials use the old v1 API | Read `python/examples/` and the type stubs in the reference clone at `v2.0.0rc9` |
| mutmut crashes when `also_copy` names `tests/conftest.py` | `also_copy` must name a directory | `also_copy = ["tests"]` |
| Many mutants marked "no tests" | mutmut mutates all of `lab/` even when `paths_to_mutate` names one area | Set `only_mutate` with `paths_to_mutate` and `tests_dir` per area (TESTING.md section 6) |
| Mutation results look stale after a config change | The old `mutants/` folder is still there | Delete `mutants/` |
| mutmut warns that `paths_to_mutate` or `tests_dir` is deprecated | mutmut 3.8 renamed them | Harmless; the old names still work |
| A rerun of a search gives different numbers | Parallel Optuna isn't bit-reproducible | Re-run logged parameters (exact); run important searches twice with different seeds |
| A test fails on a `RuntimeWarning` from `lab/` | By design: `filterwarnings = ["error::RuntimeWarning:lab.*"]` | Fix the divide-by-zero in `lab/`; keep the filter |
| An Optuna search inside a test fails or isn't reproducible | Tests need module-level objectives and one worker | Module-level objective; `n_workers=1` |
| `mlflow ui` shows nothing | It opened the default store | `uv run mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db` from the repo root |
| A dashboard section is empty | Its input file is missing | Follow the hint on the page, or see [Inputs](#inputs) |
| The dashboard shows an integrity warning | An audit's `verdict` is `PASS` but its gate flags don't make READY FOR PAPER | Fix the audit, then its JSON. Never edit flags to match the verdict |
