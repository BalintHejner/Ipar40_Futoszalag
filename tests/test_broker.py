import os
import shutil
from pathlib import Path

import matplotlib
import pytest

from src.verify import local_broker, measure


def test_directed_cases_through_mosquitto(tmp_path):
    broker = os.getenv("MOSQUITTO_EXE") or shutil.which("mosquitto")
    if not broker:
        installed = Path(os.getenv("ProgramFiles", "/usr")) / "mosquitto/mosquitto.exe"
        if not installed.is_file():
            pytest.skip("Mosquitto szükséges. A MOSQUITTO_EXE változóval adható meg.")
        broker = str(installed)
    matplotlib.use("Agg")
    with local_broker(broker) as port:
        rows, summary = measure(port, tmp_path, "teszt", 42, 31, 0.03, directed=True)
    assert len(rows) == summary["verified"] == 13
    assert summary["verification_errors"] == 1
    assert all(r["passed"] for r in rows)
