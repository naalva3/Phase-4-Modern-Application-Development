from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine

from app.db.database import Base
from app.db.models import AlertRow, DeviceRow


@pytest.fixture
def sqlite_engine(tmp_path: Path) -> Iterator[Engine]:
	engine = create_engine(
		URL.create("sqlite", database=str(tmp_path / "test.sqlite")),
		connect_args={"check_same_thread": False},
	)
	try:
		Base.metadata.create_all(bind=engine, tables=[DeviceRow.__table__, AlertRow.__table__])
		yield engine
	finally:
		engine.dispose()
