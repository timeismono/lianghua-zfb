"""Alembic 0004 upgrade/downgrade on an isolated SQLite file."""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
QUANT_TABLES = {"quant_model_versions", "quant_jobs", "quant_forecasts",
                "benchmark_observations"}


def _alembic(db_path, *args):
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}"}
    result = subprocess.run([sys.executable, "-m", "alembic", *args],
                            cwd=BACKEND, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    return result


def _tables(db_path):
    with sqlite3.connect(db_path) as conn:
        return {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}


def test_migration_0004_round_trip(tmp_path):
    db_path = tmp_path / "migration.db"
    _alembic(db_path, "upgrade", "head")
    assert QUANT_TABLES <= _tables(db_path)
    _alembic(db_path, "check")
    _alembic(db_path, "downgrade", "0003_holdings")
    assert not (QUANT_TABLES & _tables(db_path))
    _alembic(db_path, "upgrade", "head")
    assert QUANT_TABLES <= _tables(db_path)
