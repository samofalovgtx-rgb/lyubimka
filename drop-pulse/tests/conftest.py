import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drop_pulse.config import load_site, site_from_dict  # noqa: E402


@pytest.fixture
def root() -> Path:
    return ROOT


@pytest.fixture
def example_cfg():
    return load_site(ROOT / "sites" / "example.yaml")


@pytest.fixture
def make_cfg():
    return site_from_dict
