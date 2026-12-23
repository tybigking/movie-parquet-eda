import pytest

from src.config import ROOT
from src.data import load_tables
from src.services import load_rating_model, load_recommendation_index


@pytest.fixture(scope="session")
def bundle():
    assert (ROOT / "data" / "processed" / "manifest.json").exists(), "请先运行 python scripts/build_all.py"
    return load_tables()


@pytest.fixture(scope="session")
def tables(bundle):
    return bundle[0]


@pytest.fixture(scope="session")
def model(bundle):
    return load_rating_model(bundle[1])


@pytest.fixture(scope="session")
def index(bundle):
    return load_recommendation_index(bundle[1])
