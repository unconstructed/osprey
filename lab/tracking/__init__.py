"""Experiment tracking: MLflow logging of search studies.

MLflow's usage telemetry is switched off here, before any module of this package imports ``mlflow``: the lab sends no
network traffic except to the data sources listed in ``lab/data/`` (AGENTS.md), and MLflow would otherwise send usage
records to its telemetry server from a researcher's terminal (owner, 2026-12-07; ``reports/qa/FINDINGS.md`` Q3;
TESTING.md #90). MLflow reads ``MLFLOW_DISABLE_TELEMETRY`` when it is imported and again before every record, so the
switch also holds if ``mlflow`` was imported before this package. It is set, not defaulted: a shell that sets it to
``false`` does not turn telemetry back on from inside the lab.
"""

import os

os.environ["MLFLOW_DISABLE_TELEMETRY"] = "true"
