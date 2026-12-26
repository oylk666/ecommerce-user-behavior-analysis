import json

import pandas as pd
import pytest

from ecom.config import DEMO_CSV, DEMO_TRUTH, RANDOM_CSV
from ecom.ingest import load_events
from ecom.pipeline import analyze


@pytest.fixture(scope="session")
def truth():
    return json.loads(DEMO_TRUTH.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def demo():
    """Clean events and quality report of the simulated demo data."""
    return load_events(DEMO_CSV)


@pytest.fixture(scope="session")
def demo_result(demo):
    return analyze(*demo)


@pytest.fixture(scope="session")
def noise_result():
    """The original sample: uniform random numbers, so there is nothing to find."""
    return analyze(*load_events(RANDOM_CSV))


@pytest.fixture
def write_csv(tmp_path):
    """Save rows as a CSV and return its path."""

    def save(
        rows, columns=("user_id", "item_id", "category_id", "behavior_type", "timestamp"), name="events.csv", **options
    ):
        path = tmp_path / name
        pd.DataFrame(rows, columns=list(columns)).to_csv(path, index=False, **options)
        return path

    return save
