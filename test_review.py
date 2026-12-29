"""Testes unitários para review.py, goals.py e novos alertas em alerts.py."""

from __future__ import annotations

import goals
import review
from db import init_db


def _make_match(match_id: str, rating: float, adr: float, kast: int, rounds: int = 20,
                open_d: int = 2, kills: int = 15, deaths: int = 12) -> dict:
    return {
        "id": match_id,
        "map": "de_mirage",
        "stats": {
            "all": {
                "summary": {"rating_est": rating, "adr": adr, "rounds": rounds, "kills": kills, "deaths": deaths},
                "totals": {
                    "rounds": rounds, "kills": kills, "deaths": deaths, "assists": 3,
                    "hs": 7, "kast": kast, "damage": adr * rounds, "swing_sum": 1.0,
                    "open_k": 2, "open_d": open_d, "trade_k": 3, "clutches": 1, "clutch_attempts": 2,
                },
            },
            "T": {
                "summary": {"rating_est": rating - 0.25, "adr": adr - 10, "rounds": rounds // 2},
                "totals": {"rounds": rounds // 2, "kills": kills // 2, "deaths": deaths // 2,
                           "damage": (adr - 10) * (rounds // 2), "kast": kast // 2},
            },
            "CT": {
                "summary": {"rating_est": rating + 0.25, "adr": adr + 10, "rounds": rounds // 2},
                "totals": {"rounds": rounds // 2, "kills": kills // 2, "deaths": deaths // 2,
                           "damage": (adr + 10) * (rounds // 2), "kast": kast // 2},
            },
        },
    }


def test_aggregate_stats_basic():
    matches = [_make_match("m1", 1.0, 70.0, 14), _make_match("m2", 1.2, 80.0, 16)]
    agg = review._aggregate_stats(matches, "all")
    assert agg is not None
    assert agg["matches"] == 2
    assert agg["rounds"] == 40
    assert agg["rating_est"] == 1.1
    assert agg["adr"] == 75.0
    assert agg["kast"] == 75.0


def test_build_weaknesses_respects_min_matches():
    matches = [_make_match(f"m{i}", 0.9, 60.0, 11, open_d=4) for i in range(3)]
    agg = review._aggregate_stats(matches, "all")
    weaknesses, suggestions = review._build_weaknesses(agg, None, None, {}, min_matches=5)
    assert weaknesses == []
    assert suggestions == []


def test_build_weaknesses_detects_patterns():
    matches = [_make_match(f"m{i}", 0.9, 60.0, 11, open_d=4) for i in range(6)]
    agg_all = review._aggregate_stats(matches, "all")
    agg_t = review._aggregate_stats(matches, "T")
    agg_ct = review._aggregate_stats(matches, "CT")
    weaknesses, suggestions = review._build_weaknesses(agg_all, agg_t, agg_ct, {"flashes_thrown": 0}, min_matches=5)
    ids = {w["id"] for w in weaknesses}
    assert "side_gap" in ids
    assert "high_open_deaths" in ids
    assert "low_kast" in ids
    assert "low_adr" in ids
    assert len(suggestions) >= 2


def test_evaluate_goal_ge_and_le():
    matches = [_make_match("m1", 1.1, 80.0, 15, open_d=2)]
    g_ge = goals._evaluate_goal({"metric": "adr", "target": 80.0, "op": ">=", "window": 10}, matches)
    assert g_ge["achieved"] is True
    assert g_ge["progress_pct"] == 100.0

    g_le = goals._evaluate_goal({"metric": "open_death_rate", "target": 5.0, "op": "<=", "window": 10}, matches)
    assert g_le["achieved"] is False
    assert g_le["current"] == 10.0


def test_init_db_creates_goals_table(tmp_path):
    db_file = tmp_path / "test.db"
    init_db(db_file)
    from db import connect
    with connect(db_file) as conn:
        row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='goals'").fetchone()
        assert row is not None


def test_group_sessions():
    m1 = {**_make_match("m1", 0.9, 65.0, 12), "played_at": 1000.0}
    m2 = {**_make_match("m2", 1.2, 85.0, 16), "played_at": 2800.0}  # +30 min (mesma sessão)
    m3 = {**_make_match("m3", 1.0, 70.0, 14), "played_at": 20000.0}  # +5h (nova sessão)
    sessions = review._group_sessions([m1, m2, m3], gap_hours=2.0)
    assert len(sessions) == 2
    assert sessions[0]["matches_count"] == 1
    assert sessions[1]["matches_count"] == 2
    assert sessions[1]["trend_rating"] == 0.3
