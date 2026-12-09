from pathlib import Path

import pytest

from sentinel.repository import Repository, connect


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    r = Repository(connect(tmp_path / "s.db", 25 * 1024 * 1024))
    yield r
    r.conn.close()
