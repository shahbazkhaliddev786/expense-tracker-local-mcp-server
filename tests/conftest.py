"""Shared pytest fixtures."""

from __future__ import annotations

import sqlite3

import pytest

from local_mcp_server_basic import repo, service


@pytest.fixture
def db(tmp_path) -> sqlite3.Connection:
    """A connection to a fresh, initialized, seeded temp DB (isolated per test)."""
    conn = repo.connect(tmp_path / "test.db")
    repo.init_db(conn)
    repo.seed_categories(conn)
    yield conn
    conn.close()


@pytest.fixture
def svc(tmp_path, monkeypatch):
    """Point the repo singleton at a fresh temp DB so service.* functions hit it.

    service functions call repo.get_connection(), which returns the module-level
    `_connection`; overriding it isolates each test from the real finance.db.
    """
    conn = repo.connect(tmp_path / "svc.db")
    repo.init_db(conn)
    repo.seed_categories(conn)
    monkeypatch.setattr(repo, "_connection", conn)
    yield service
    conn.close()
