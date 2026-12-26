"""Histórico permanente de partidas (não expira junto com o cache)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from db import connect


def _init(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS history_matches (id TEXT PRIMARY KEY, map TEXT, source TEXT,"
        " rounds INTEGER, played_at REAL, imported_at REAL NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS history_players (match_id TEXT, steamid TEXT, name TEXT,"
        " stats_json TEXT NOT NULL, PRIMARY KEY (match_id, steamid))"
    )


def save_match(result: dict[str, Any], match_id: str, source: str,
               played_at: float | None = None, db_path: Path | None = None) -> None:
    """Grava os 10 jogadores; reimportar a mesma demo atualiza sem duplicar."""
    players = []
    for p in result.get("players", []):
        profiles = p.get("profiles") or {}
        if not p.get("steamid") or "all" not in profiles:
            continue
        stats = {
            side: {k: prof.get(k) for k in ("summary", "totals", "categories")}
            for side, prof in profiles.items() if prof
        }
        players.append((match_id, str(p["steamid"]), p.get("name") or "?", json.dumps(stats)))
    if not players:
        return
    rounds = max(json.loads(row[3])["all"]["summary"].get("rounds", 0) for row in players)
    map_name = result.get("map") or (result.get("match") or {}).get("map") or ""
    with connect(db_path) as conn:
        _init(conn)
        # a data da primeira importação com data conhecida é preservada
        conn.execute(
            "INSERT INTO history_matches VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET"
            " map=excluded.map, rounds=excluded.rounds, played_at=COALESCE(history_matches.played_at, excluded.played_at)",
            (match_id, map_name, source, rounds, played_at, time.time()),
        )
        conn.executemany("INSERT OR REPLACE INTO history_players VALUES (?, ?, ?, ?)", players)


def set_date(match_id: str, played_at: float, db_path: Path | None = None) -> bool:
    with connect(db_path) as conn:
        _init(conn)
        cur = conn.execute("UPDATE history_matches SET played_at = ? WHERE id = ?", (played_at, match_id))
        return cur.rowcount > 0


def list_matches(steamid: str, db_path: Path | None = None) -> list[dict[str, Any]]:
    with connect(db_path) as conn:
        _init(conn)
        rows = conn.execute(
            "SELECT m.*, p.name, p.stats_json FROM history_matches m JOIN history_players p ON p.match_id = m.id"
            " WHERE p.steamid = ? ORDER BY COALESCE(m.played_at, m.imported_at) DESC",
            (steamid,),
        ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["stats"] = json.loads(item.pop("stats_json"))
        out.append(item)
    return out
