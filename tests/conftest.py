from pathlib import Path

import pytest

from prism17.data_generator import GeneratorConfig, generate
from prism17.schemas import load_inputs


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("synthetic")
    generate(GeneratorConfig(year=2026, seed=17, out=out))
    return out


@pytest.fixture
def inputs(data_dir):
    # fresh copy per test so tests can corrupt it freely
    return load_inputs(data_dir)
