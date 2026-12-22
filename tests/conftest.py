import pytest

from src.config import ROOT
from src.data import load_tables


@pytest.fixture(scope="session")
def bundle():
    assert (ROOT / "data" / "processed" / "manifest.json").exists(), "请先运行 python scripts/prepare_data.py"
    return load_tables()


@pytest.fixture(scope="session")
def tables(bundle):
    return bundle[0]
