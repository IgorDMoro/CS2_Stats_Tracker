"""Armazenamento local em SQLite para configurações e cache temporário."""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from config import (
    DB_PATH,
    DEFAULT_CACHE_TTL_HOURS,
    DEFAULT_TRADE_WINDOW_S,
    detect_default_replays_dir,
)

SECRET_KEYS = {"steam_api_key", "steam_auth_code"}
SETTING_DEFAULTS: dict[str, Any] = {
    "steam_id64": "",
    "steam_api_key": "",
    "steam_auth_code": "",
    "known_share_code": "",
    "replays_dir": "",
    "trade_window_s": DEFAULT_TRADE_WINDOW_S,
    "cache_enabled": True,
}


def _db_path(override: Path | None = None) -> Path:
    return override if override is not None else DB_PATH


@contextmanager
def connect(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    path = _db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    with connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS match_cache (
                cache_key TEXT PRIMARY KEY,
                filename TEXT,
                payload_json TEXT NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                metric TEXT NOT NULL,
                label TEXT NOT NULL,
                target REAL NOT NULL,
                op TEXT NOT NULL DEFAULT '>=',
                window INTEGER NOT NULL DEFAULT 10,
                created_at REAL NOT NULL
            )
            """
        )


def get_raw_settings(db_path: Path | None = None) -> dict[str, Any]:
    """Retorna todas as configurações incluindo segredos (uso exclusivo do backend)."""
    init_db(db_path)
    result = dict(SETTING_DEFAULTS)
    with connect(db_path) as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    for row in rows:
        key = row["key"]
        if key not in SETTING_DEFAULTS:
            continue
        try:
            result[key] = json.loads(row["value"])
        except json.JSONDecodeError:
            result[key] = row["value"]
    if not result.get("replays_dir"):
        result["replays_dir"] = detect_default_replays_dir()
    return result


def get_public_settings(db_path: Path | None = None) -> dict[str, Any]:
    """Retorna configurações seguras para o frontend (sem expor segredos)."""
    raw = get_raw_settings(db_path)
    return {
        "steam_id64": raw["steam_id64"],
        "has_steam_api_key": bool(raw["steam_api_key"]),
        "has_steam_auth_code": bool(raw["steam_auth_code"]),
        "known_share_code": raw["known_share_code"],
        "replays_dir": raw["replays_dir"],
        "trade_window_s": float(raw["trade_window_s"]),
        "cache_enabled": bool(raw["cache_enabled"]),
        "cache_entries": count_cache_entries(db_path),
    }


def update_settings(updates: dict[str, Any], db_path: Path | None = None) -> dict[str, Any]:
    """Atualiza configurações. Segredos vazios preservam o valor anterior salvo."""
    init_db(db_path)
    current = get_raw_settings(db_path)
    with connect(db_path) as conn:
        for key, value in updates.items():
            if key not in SETTING_DEFAULTS:
                continue
            if key in SECRET_KEYS and value is None:
                continue
            if key in SECRET_KEYS and isinstance(value, str) and value == "":
                # Mantém segredo existente; para limpar, use clear_steam_secrets=True
                continue
            if key == "trade_window_s":
                value = max(1.0, min(15.0, float(value)))
            if key == "cache_enabled":
                value = bool(value)
            if isinstance(value, str):
                value = value.strip()
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )
            current[key] = value
    return get_public_settings(db_path)


def clear_secrets(db_path: Path | None = None) -> dict[str, Any]:
    init_db(db_path)
    with connect(db_path) as conn:
        for key in SECRET_KEYS:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, json.dumps("")),
            )
    return get_public_settings(db_path)


def get_cached_match(cache_key: str, db_path: Path | None = None) -> dict[str, Any] | None:
    init_db(db_path)
    min_created = time.time() - (DEFAULT_CACHE_TTL_HOURS * 3600)
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT payload_json, created_at FROM match_cache WHERE cache_key = ?",
            (cache_key,),
        ).fetchone()
        if not row:
            return None
        if row["created_at"] < min_created:
            conn.execute("DELETE FROM match_cache WHERE cache_key = ?", (cache_key,))
            return None
        return json.loads(row["payload_json"])


def set_cached_match(
    cache_key: str,
    payload: dict[str, Any],
    filename: str = "",
    db_path: Path | None = None,
) -> None:
    init_db(db_path)
    with connect(db_path) as conn:
        conn.execute(
            "INSERT INTO match_cache (cache_key, filename, payload_json, created_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(cache_key) DO UPDATE SET "
            "filename = excluded.filename, payload_json = excluded.payload_json, "
            "created_at = excluded.created_at",
            (cache_key, filename, json.dumps(payload), time.time()),
        )


def count_cache_entries(db_path: Path | None = None) -> int:
    init_db(db_path)
    with connect(db_path) as conn:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM match_cache").fetchone()
        return int(row["cnt"]) if row else 0


def clear_cache(db_path: Path | None = None) -> int:
    init_db(db_path)
    with connect(db_path) as conn:
        cur = conn.execute("DELETE FROM match_cache")
        return cur.rowcount or 0
