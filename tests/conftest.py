"""Shared fixtures for the AET test suite."""

from collections.abc import Callable, Iterator
from pathlib import Path

import ezdxf
import pytest

from aet.core.logging import reset_logging
from aet.services.persistence import Repositories, detach_audit_sink
from aet.services.sqlite import open_repositories


@pytest.fixture(autouse=True)
def isolated_logging(tmp_path_factory, monkeypatch):
    """Keep log sinks out of the repository and reset global logging state.

    ``configure_logging`` and ``attach_audit_sink`` mutate process-wide
    loggers, so without this a test that configures logging would write into
    the repository's own ``logs/`` and leak handlers into later tests.
    """
    monkeypatch.setenv("AET_LOG_DIR", str(tmp_path_factory.mktemp("logs")))
    yield
    detach_audit_sink()
    reset_logging()


@pytest.fixture
def dxf_file(tmp_path: Path) -> Path:
    """A minimal valid DXF file containing one line entity."""
    path = tmp_path / "drawing.dxf"
    document = ezdxf.new("R2010")
    document.modelspace().add_line((0, 0), (1, 1))
    document.saveas(path)
    return path


@pytest.fixture
def open_store() -> Iterator[Callable[[Path], Repositories]]:
    """Open SQLite stores by path, closing every one when the test ends."""
    opened: list[Repositories] = []

    def _open(database: Path) -> Repositories:
        repositories = open_repositories(database)
        opened.append(repositories)
        return repositories

    yield _open
    for repositories in opened:
        repositories.close()
