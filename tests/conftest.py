import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def root():
    return ROOT


@pytest.fixture(scope="session")
def claims():
    return json.loads((ROOT / "results" / "claims.json").read_text())


@pytest.fixture(scope="session")
def stations():
    from ratinggap.weather import load_all

    return load_all()
