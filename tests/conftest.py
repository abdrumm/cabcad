"""Tests never read or write the real saved jobs (jobs/saved): an open job there would stamp its
name and client onto every form."""
import pytest


@pytest.fixture(autouse=True)
def _private_jobs_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CABCAD_JOBS_DIR", str(tmp_path / "_saved_jobs"))


@pytest.fixture
def cabinet_pages(monkeypatch):
    """Per-cabinet pages are on by default (kept so older tests keep naming the fixture)."""
    monkeypatch.setenv("CABCAD_CABINET_PAGES", "1")


@pytest.fixture
def no_cabinet_pages(monkeypatch):
    """Leave the per-cabinet pages out."""
    monkeypatch.setenv("CABCAD_CABINET_PAGES", "0")
