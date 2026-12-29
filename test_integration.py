"""Testes de integração dos novos endpoints da API (chamadas diretas sem exigir httpx2)."""

import io

import pytest
from fastapi import HTTPException, UploadFile

from app import api_restore_db, api_scan_replays, health
from coach import api_benchmark, api_coach, api_evolution_stats
from goals import suggest_goals


def test_health_endpoint():
    data = health()
    assert data["status"] == "ok"


def test_coach_endpoint():
    data = api_coach(steamid="", min_matches=5)
    assert "has_enough_data" in data
    assert "disclaimer" in data


def test_evolution_stats_endpoint():
    data = api_evolution_stats(steamid="", window=20)
    assert data["window"] == 20
    assert "consistency_score" in data


def test_benchmark_endpoint():
    data = api_benchmark(profile="premier_avg", steamid="")
    assert data["profile"] == "premier_avg"
    assert "available_profiles" in data
    assert "source" in data
    assert "methodology" in data


def test_goals_suggestions_endpoint():
    data = suggest_goals(min_matches=5)
    assert "suggestions" in data


def test_replays_scan_endpoint():
    data = api_scan_replays()
    assert "exists" in data
    assert "new_files" in data


def test_backup_restore_rejects_invalid_file():
    bad = UploadFile(filename="invalid.db", file=io.BytesIO(b"not a sqlite db"))
    with pytest.raises(HTTPException) as exc:
        api_restore_db(bad)
    assert exc.value.status_code == 400
