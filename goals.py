"""Metas pessoais persistidas no SQLite e avaliadas sobre o histórico real."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from db import connect, get_raw_settings, init_db
from history import list_matches
from review import _aggregate_stats

router = APIRouter()

VALID_METRICS = {
    "rating_est": "Rating (est.)",
    "adr": "ADR",
    "kast": "KAST (%)",
    "kd": "K/D",
    "hs": "HS (%)",
    "open_diff": "Opening Diff",
    "open_death_rate": "Taxa de 1ª morte (%)",
}


class GoalPayload(BaseModel):
    metric: str
    label: str = Field(min_length=1, max_length=80)
    target: float
    op: str = Field(default=">=", pattern="^(>=|<=)$")
    window: int = Field(default=10, ge=1, le=100)


def _evaluate_goal(goal: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any]:
    window = int(goal.get("window") or 10)
    subset = history[:window]
    agg = _aggregate_stats(subset, "all")
    metric = goal["metric"]
    current = agg.get(metric) if agg else None
    target = float(goal["target"])
    op = goal.get("op") or ">="

    achieved = False
    progress_pct = None
    if current is not None:
        if op == ">=":
            achieved = current >= target
            progress_pct = round(min(100.0, max(0.0, (current / target) * 100.0)), 1) if target > 0 else (100.0 if achieved else 0.0)
        else:
            achieved = current <= target
            if current <= target:
                progress_pct = 100.0
            elif current > 0:
                progress_pct = round(min(100.0, max(0.0, (target / current) * 100.0)), 1)
            else:
                progress_pct = 100.0

    return {
        **goal,
        "metric_name": VALID_METRICS.get(metric, metric),
        "current": current,
        "sample_matches": len(subset),
        "achieved": achieved,
        "progress_pct": progress_pct,
    }


@router.get("/api/goals/suggestions")
def suggest_goals(min_matches: int = 5):
    """Sugere metas automáticas com base nos pontos fracos detectados."""
    from review import _aggregate_utility_from_replays, _build_weaknesses

    raw = get_raw_settings()
    sid = (raw.get("steam_id64") or "").strip()
    if not sid:
        return {"steamid": "", "suggestions": []}
    history = list_matches(sid)
    agg_all = _aggregate_stats(history, "all")
    agg_t = _aggregate_stats(history, "T")
    agg_ct = _aggregate_stats(history, "CT")
    util = _aggregate_utility_from_replays(sid)
    _, suggested = _build_weaknesses(agg_all, agg_t, agg_ct, util, min_matches)
    return {"steamid": sid, "matches_analyzed": len(history), "suggestions": suggested}


@router.get("/api/goals")
def list_goals():
    init_db()
    raw = get_raw_settings()
    sid = (raw.get("steam_id64") or "").strip()
    history = list_matches(sid) if sid else []

    with connect() as conn:
        rows = conn.execute("SELECT * FROM goals ORDER BY id DESC").fetchall()

    items = [_evaluate_goal(dict(r), history) for r in rows]
    return {"steamid": sid, "goals": items, "metrics": VALID_METRICS}


@router.post("/api/goals")
def create_goal(payload: GoalPayload):
    if payload.metric not in VALID_METRICS:
        raise HTTPException(400, f"Métrica inválida. Use: {', '.join(VALID_METRICS)}")
    init_db()
    now = time.time()
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO goals (metric, label, target, op, window, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (payload.metric, payload.label.strip(), payload.target, payload.op, payload.window, now),
        )
        goal_id = cur.lastrowid
    return {
        "id": goal_id,
        "metric": payload.metric,
        "label": payload.label.strip(),
        "target": payload.target,
        "op": payload.op,
        "window": payload.window,
        "created_at": now,
    }


@router.delete("/api/goals/{goal_id}")
def delete_goal(goal_id: int):
    init_db()
    with connect() as conn:
        cur = conn.execute("DELETE FROM goals WHERE id = ?", (goal_id,))
        if cur.rowcount == 0:
            raise HTTPException(404, "Meta não encontrada.")
    return {"deleted": True, "id": goal_id}
