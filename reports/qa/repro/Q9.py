# QA finding Q9 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q9.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Repro: a trial left RUNNING by a killed search worker is counted by the walk-forward (DSR raw count) but never
reaches MLflow, however often the finished study is logged.

    uv run python reports/qa/repro/Q9.py [--kill]

Default: deterministic, a trial asked and never told (what a SIGTERM'd worker leaves in the journal; Optuna's journal
storage has no heartbeat here). --kill: the real thing, a study's process group terminated mid-run (tests.qa.stress_bench).
"""

import sys
import tempfile
from pathlib import Path

import optuna
from mlflow.tracking import MlflowClient

from lab.runner.reference import dip_buy
from lab.search.study import SearchConfig, _storage, load_trials, run_study
from lab.tracking import mlflow_log as ml
from tests.qa import scenarios as S
from tests.qa import stress_bench as B

tmp = Path(tempfile.mkdtemp(prefix="qa_mlflow_"))
store = f"sqlite:///{tmp / 'mlflow.db'}"
bars = S.bars("calm", seed=3, n=900)
if "--kill" in sys.argv:
    B.kill_case(tmp, "case", 1, True, kill_after=3, n_trials=4)  # leaves study "k" in tmp/case, resumed and finished
    name, folder = "k", tmp / "case"
else:
    name, folder = "z", tmp
    cfg = SearchConfig(n_trials=4, n_workers=1, seed=7)
    run_study(name, dip_buy, B.SEARCH_SPECS, bars, folder, cfg)
    optuna.load_study(study_name=name, storage=_storage(folder / name / "study.journal")).ask()  # the killed worker
    run_study(name, dip_buy, B.SEARCH_SPECS, bars, folder, cfg)  # resumed; the study is finished, no worker alive

trials = load_trials(name, folder)
print("journal trials (walkforward's total_trials counts these):", len(trials), trials["state"].value_counts().to_dict())
for i in (1, 2):
    counts = ml.log_study(name, folder, store)
    print(f"log_study call {i}:", counts)
client = MlflowClient(store)
exp = client.get_experiment_by_name(name)
runs = client.search_runs([exp.experiment_id], max_results=1000)
logged = sorted(int(r.data.tags["osprey.trial"]) for r in runs if r.data.tags["osprey.kind"] == "trial")
missing = sorted(set(trials["number"]) - set(logged))
print("expected: every journal trial has an MLflow run ->", len(trials))
print("actual:   MLflow trial runs ->", len(logged), "; never logged:", missing)
