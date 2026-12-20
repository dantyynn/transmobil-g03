"""Stockage SQLite des prédictions, des retours réels et de l'état de l'ACI (EF4.2).

Le schéma ci-dessous est celui à reprendre dans le rapport.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS predictions (
    prediction_id TEXT PRIMARY KEY,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    origin_stop   TEXT NOT NULL,
    dest_stop     TEXT NOT NULL,
    line_id       TEXT NOT NULL,
    mode          TEXT NOT NULL,
    departure_ts  TEXT NOT NULL,
    weather       TEXT NOT NULL,
    event         TEXT NOT NULL,
    traffic_index REAL,
    confidence    REAL NOT NULL,
    q05 REAL NOT NULL, q50 REAL NOT NULL, q95 REAL NOT NULL,
    lower REAL NOT NULL, upper REAL NOT NULL,
    empty_interval INTEGER NOT NULL DEFAULT 0,
    method        TEXT NOT NULL,
    alpha_t       REAL NOT NULL,
    segment       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback (
    feedback_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    prediction_id   TEXT NOT NULL REFERENCES predictions(prediction_id),
    actual_duration REAL NOT NULL,
    covered         INTEGER NOT NULL,
    alpha_t_after   REAL NOT NULL,
    received_at     TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS aci_state (
    id        INTEGER PRIMARY KEY CHECK (id = 1),
    alpha_t   REAL NOT NULL,
    n_updates INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_feedback_pred ON feedback(prediction_id);
"""

PRED_COLS = [
    "prediction_id",
    "origin_stop",
    "dest_stop",
    "line_id",
    "mode",
    "departure_ts",
    "weather",
    "event",
    "traffic_index",
    "confidence",
    "q05",
    "q50",
    "q95",
    "lower",
    "upper",
    "empty_interval",
    "method",
    "alpha_t",
    "segment",
]


class Database:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.conn.executescript(SCHEMA)
            cols = {r[1] for r in self.conn.execute("PRAGMA table_info(predictions)")}
            if "empty_interval" not in cols:  # base créée avant la colonne
                self.conn.execute(
                    "ALTER TABLE predictions ADD COLUMN empty_interval INTEGER NOT NULL DEFAULT 0"
                )

    def insert_prediction(self, row: dict) -> None:
        sql = (
            f"INSERT INTO predictions ({', '.join(PRED_COLS)}) "
            f"VALUES ({', '.join('?' * len(PRED_COLS))})"
        )
        with self.lock, self.conn:
            self.conn.execute(sql, [row[c] for c in PRED_COLS])

    def get_prediction(self, prediction_id: str) -> dict | None:
        with self.lock:
            r = self.conn.execute(
                "SELECT * FROM predictions WHERE prediction_id = ?", (prediction_id,)
            ).fetchone()
        return dict(r) if r else None

    def has_feedback(self, prediction_id: str) -> bool:
        with self.lock:
            r = self.conn.execute(
                "SELECT 1 FROM feedback WHERE prediction_id = ?", (prediction_id,)
            ).fetchone()
        return r is not None

    def insert_feedback(
        self, prediction_id: str, actual: float, covered: int, alpha_t: float
    ) -> None:
        with self.lock, self.conn:
            self.conn.execute(
                "INSERT INTO feedback (prediction_id, actual_duration, covered, alpha_t_after) "
                "VALUES (?, ?, ?, ?)",
                (prediction_id, actual, covered, alpha_t),
            )
            self.conn.execute(
                "INSERT INTO aci_state (id, alpha_t, n_updates) VALUES (1, ?, 1) "
                "ON CONFLICT(id) DO UPDATE SET alpha_t = excluded.alpha_t, "
                "n_updates = n_updates + 1",
                (alpha_t,),
            )

    def aci_state(self) -> dict | None:
        with self.lock:
            r = self.conn.execute(
                "SELECT alpha_t, n_updates FROM aci_state WHERE id = 1"
            ).fetchone()
        return dict(r) if r else None

    def feedback_frame(self):
        """Retours joints à leurs prédictions (pour le calcul de couverture)."""
        import pandas as pd

        with self.lock:
            return pd.read_sql_query(
                "SELECT p.departure_ts, p.segment, p.lower, p.upper, p.method, "
                "f.actual_duration, f.covered, f.alpha_t_after "
                "FROM feedback f JOIN predictions p USING (prediction_id) "
                "ORDER BY p.departure_ts",
                self.conn,
                parse_dates=["departure_ts"],
            )
