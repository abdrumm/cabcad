"""Tests never read or write the real saved jobs (jobs/saved): an open job there would stamp its
name and client onto every form."""
import pytest


@pytest.fixture(autouse=True)
def _private_jobs_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CABCAD_JOBS_DIR", str(tmp_path / "_saved_jobs"))


@pytest.fixture
def cabinet_pages(monkeypatch):
    """Per-cabinet pages are off by default; tests of those pages turn them on."""
    monkeypatch.setenv("CABCAD_CABINET_PAGES", "1")
