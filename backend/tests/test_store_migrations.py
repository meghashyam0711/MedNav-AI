import sqlite3

from app.decision.store import MIGRATIONS, DecisionStore, migrate


def test_migrations_apply_and_are_idempotent(tmp_path) -> None:
    path = tmp_path / "m.db"
    store = DecisionStore(str(path))
    assert store.schema_version == len(MIGRATIONS)
    db = sqlite3.connect(path)
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    assert migrate(db) == len(MIGRATIONS)  # re-running is a no-op
    names = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
    assert {"decisions", "safety_events", "ix_decisions_run"} <= names
