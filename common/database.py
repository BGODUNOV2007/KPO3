"""Каждый процесс создаёт собственную БД в своём DATA_DIR."""

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS records (
                id TEXT PRIMARY KEY, assignment_id TEXT, created_at TEXT NOT NULL,
                body TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS by_assignment ON records(assignment_id, created_at)")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def put(self, value: dict, *, immutable: bool = False) -> dict:
        with self.connect() as db:
            conflict = "DO NOTHING" if immutable else "DO UPDATE SET body=excluded.body"
            db.execute(
                "INSERT INTO records VALUES (?, ?, ?, ?) ON CONFLICT(id) " + conflict,
                (
                    str(value["id"]),
                    value.get("assignment_id"),
                    value["created_at"],
                    json.dumps(value, ensure_ascii=False),
                ),
            )
            return json.loads(db.execute("SELECT body FROM records WHERE id=?", (str(value["id"]),)).fetchone()[0])

    def get(self, identifier: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT body FROM records WHERE id=?", (str(identifier),)).fetchone()
        return json.loads(row[0]) if row else None

    def for_assignment(self, assignment_id: str) -> list[dict]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT body FROM records WHERE assignment_id=? ORDER BY created_at, id", (assignment_id,)
            ).fetchall()
        return [json.loads(row[0]) for row in rows]
