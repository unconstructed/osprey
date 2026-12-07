# QA finding Q3 (round 1, 2026-12-07, base commit 31ac579); see reports/qa/FINDINGS.md.
# Run from the repo root: uv run python reports/qa/repro/Q3.py
# Ids inside the text below may be the feature report's working ids, not the FINDINGS.md id.
"""Repro: logging a study to MLflow (lab.tracking.mlflow_log, AGENTS.md rule 4) makes HTTPS requests to MLflow's
telemetry servers (config.mlflow-telemetry.io, then usage events), a host outside lab/data/'s allow-list.

    uv run python reports/qa/repro/Q3.py

No traffic leaves the machine: every `requests` call is recorded and refused here before it connects.
"""

import tempfile
import time
from pathlib import Path

import requests

seen = []


def refuse(self, method, url, *args, **kwargs):
    seen.append((method, url))
    raise requests.ConnectionError(f"qa: refused {url}")


requests.sessions.Session.request = refuse  # requests.get/post go through Session.request

from lab.runner.reference import dip_buy  # noqa: E402
from lab.search.study import SearchConfig, run_study  # noqa: E402
from lab.tracking import mlflow_log as ml  # noqa: E402
from tests.qa import scenarios as S  # noqa: E402
from tests.qa import stress_bench as B  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="qa_tel_"))
run_study("t", dip_buy, B.SEARCH_SPECS, S.bars("calm", seed=3, n=400), tmp, SearchConfig(n_trials=2, n_workers=1, seed=1))
ml.log_study("t", tmp, f"sqlite:///{tmp / 'mlflow.db'}")
time.sleep(3)  # the telemetry client fetches its config and sends in background threads
import mlflow.telemetry.utils as tu  # noqa: E402

print("telemetry disabled:", tu.is_telemetry_disabled())
print("expected: no request to any host (local sqlite store only)")
print("actual:  ", sorted({u.split('/')[2] for _, u in seen}), f"({len(seen)} requests)")
