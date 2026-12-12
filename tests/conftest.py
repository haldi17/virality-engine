from __future__ import annotations

import pytest

from ve.core.config import resolve
from ve.core.store import Store


@pytest.fixture
def cfg():
    return resolve()


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "ve.sqlite")
