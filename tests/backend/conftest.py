import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from helpers import fake_for, settings  # noqa: E402
from dbxauto.runs import RunManager  # noqa: E402


@pytest.fixture
def env(tmp_path):
    s = settings(tmp_path)
    fake = fake_for(s)
    return s, fake, RunManager(s, fake)


@pytest.fixture
def mgr(env):
    return env[2]
