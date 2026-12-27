"""Testes automatizados do motor de estatísticas, rating, parser (.bz2), Steam e API."""

from __future__ import annotations

import bz2
import urllib.error
from pathlib import Path
from unittest.mock import patch

import io

import pytest
from fastapi import HTTPException, UploadFile

import db
from app import SettingsPayload, api_update_settings, api_upload_demo
from engine import CT, T, build_profile, compute, merge_buckets, summarize
from parser import safe_extract_bz2
from rating import estimate_rating, estimate_win_probability
from steam_integration import (
    SteamIntegrationError,
    decode_share_code,
    fetch_next_share_code,
)

R1 = {"round_num": 1, "start_tick": 0, "freeze_end_tick": 0, "end_tick": 900, "official_end_tick": 1000, "winner_side": CT}
ROSTER1 = {1: {1: ("Alice", CT), 2: ("Bob", CT), 3: ("Carol", T), 4: ("Dave", T)}}


def _kill(t, a, v, a_side, v_side, *, assist=None, hs=False, weapon="ak47"):
    return {
        "tick": t,
        "attacker_steamid": a,
        "victim_steamid": v,
        "attacker_side": a_side,
        "victim_side": v_side,
        "assister_steamid": assist,
        "headshot": hs,
        "weapon": weapon,
    }


def test_trade_kast_opening_clutch():
    kills = [
        _kill(100, 3, 1, T, CT),
        _kill(200, 2, 3, CT, T),  # trade dentro da janela (100 ticks < 320)
        _kill(300, 2, 4, CT, T),  # 1v1 clutch vencido
    ]
    s = compute([R1], ROSTER1, kills, [], [])
    assert s[1]["sides"][CT]["kast"] == 1
    assert s[1]["sides"][CT]["open_d"] == 1
    assert s[1]["sides"][CT]["open_d_traded"] == 1
    assert s[2]["sides"][CT]["trade_k"] == 1
    assert s[2]["sides"][CT]["clutches"] == 1
    assert s[2]["sides"][CT]["multi"] == 1


def test_trade_outside_window_not_counted():
    kills = [
        _kill(100, 3, 1, T, CT),
        _kill(500, 2, 3, CT, T),  # 400 ticks > 320 (5s @ 64 tick)
    ]
    s = compute([R1], ROSTER1, kills, [], [], trade_s=5.0)
    assert s[1]["sides"][CT]["traded_d"] == 0
    assert s[2]["sides"][CT]["trade_k"] == 0


def test_missing_is_none_and_damage_capped():
    dmg = [{"tick": 50, "attacker_steamid": 1, "victim_steamid": 3, "attacker_side": CT, "victim_side": T, "dmg_health": 150, "health_pre": 80}]
    s = compute([R1], ROSTER1, [], dmg, [])
    prof = build_profile(s[1]["sides"][CT])
    assert prof["summary"]["adr"] == 80.0
    assert prof["summary"]["kd"] is None  # 0 mortes -> N/D
    assert prof["summary"]["hs_pct"] is None  # 0 kills -> N/D
    # Sem dados de shots -> utilitários devem ser N/D (None)
    util_cat = next(c for c in prof["categories"] if c["id"] == "utility")
    assert all(m["value"] is None for m in util_cat["metrics"])


def test_kill_on_final_tick_and_teamkill_ignored():
    last = [{**R1, "official_end_tick": 900}]
    kills = [
        _kill(900, 1, 3, CT, T),
        _kill(200, 1, 2, CT, CT),  # teamkill
    ]
    s = compute(last, ROSTER1, kills, [], [])
    assert s[1]["sides"][CT]["kills"] == 1


def test_t_and_ct_separation_and_halftime_swap():
    rounds = [
        {"round_num": 1, "start_tick": 0, "freeze_end_tick": 0, "end_tick": 500, "official_end_tick": 600, "winner_side": CT},
        {"round_num": 2, "start_tick": 1000, "freeze_end_tick": 1000, "end_tick": 1500, "official_end_tick": 1600, "winner_side": T},
    ]
    rosters = {
        1: {1: ("Alice", CT), 3: ("Carol", T)},
        2: {1: ("Alice", T), 3: ("Carol", CT)},  # troca de lado
    }
    kills = [
        _kill(100, 1, 3, CT, T, hs=True, weapon="awp"),
        _kill(1100, 1, 3, T, CT, hs=False, weapon="ak47"),
    ]
    shots = [
        {"tick": 50, "steamid": 1, "weapon": "weapon_smokegrenade"},
        {"tick": 1050, "steamid": 1, "weapon": "weapon_flashbang"},
    ]
    s = compute(rounds, rosters, kills, [], shots)
    assert s[1]["sides"][CT]["rounds"] == 1
    assert s[1]["sides"][CT]["awp_kills"] == 1
    assert s[1]["sides"][T]["rounds"] == 1
    assert s[1]["sides"][T]["flash"] == 1
    merged = merge_buckets(list(s[1]["sides"].values()))
    prof = build_profile(merged)
    assert prof["summary"]["rounds"] == 2
    assert prof["summary"]["kills"] == 2
    assert prof["summary"]["hs_pct"] == 50.0


def test_rating_and_win_probability_coherence():
    p_adv = estimate_win_probability(side=CT, alive_same=5, alive_opp=3, bomb_planted=False)
    p_dis = estimate_win_probability(side=CT, alive_same=3, alive_opp=5, bomb_planted=True)
    assert p_adv > 0.7
    assert p_dis < 0.2

    r_good = estimate_rating(rounds=24, kpr=0.9, dpr=0.55, adr=95, kast_pct=80, multi_kill_pct=25)
    r_bad = estimate_rating(rounds=24, kpr=0.45, dpr=0.85, adr=50, kast_pct=55, multi_kill_pct=8)
    assert r_good > 1.2
    assert r_bad < 0.85


def test_safe_extract_bz2(tmp_path: Path):
    src = tmp_path / "sample.dem.bz2"
    dst = tmp_path / "out.dem"
    src.write_bytes(bz2.compress(b"hello cs2 demo" * 100))
    written = safe_extract_bz2(src, dst)
    assert written == len(b"hello cs2 demo" * 100)
    assert dst.read_bytes() == b"hello cs2 demo" * 100

    # Limite excedido deve levantar ValueError
    with pytest.raises(ValueError, match="limite"):
        safe_extract_bz2(src, tmp_path / "too_big.dem", max_bytes=100)


def test_steam_share_code_decode_and_errors():
    with pytest.raises(ValueError):
        decode_share_code("INVALID-CODE")

    # Erro 403 simulado
    err_403 = urllib.error.HTTPError("https://example.com", 403, "Forbidden", {}, None)
    with patch("urllib.request.urlopen", side_effect=err_403):
        with pytest.raises(SteamIntegrationError) as exc:
            fetch_next_share_code(
                api_key="fake", steam_id64="76561190000000000", auth_code="XXXX", known_code="CSGO-aaaaa-bbbbb-ccccc-ddddd-eeeee"
            )
        assert exc.value.status_code == 403


def test_api_settings_never_leak_secrets(tmp_path: Path, monkeypatch):
    test_db = tmp_path / "test.db"
    monkeypatch.setattr(db, "DB_PATH", test_db)
    db.init_db(test_db)

    body = api_update_settings(
        SettingsPayload(
            steam_id64="76561190000000000",
            steam_api_key="SUPER_SECRET_API_KEY",
            steam_auth_code="SECRET_AUTH",
            trade_window_s=4.5,
        )
    )
    assert body["has_steam_api_key"] is True
    assert body["has_steam_auth_code"] is True
    assert "SUPER_SECRET_API_KEY" not in str(body)
    assert "SECRET_AUTH" not in str(body)

    # Upload inválido deve retornar 400
    bad_file = UploadFile(filename="nota_demo.txt", file=io.BytesIO(b"abc"))
    with pytest.raises(HTTPException) as exc:
        api_upload_demo(file=bad_file, trade=5.0, use_cache=False)
    assert exc.value.status_code == 400


def test_round_extras_site_and_flashes():
    from parser import round_extras

    rounds = [{"round_num": 1, "freeze_end_tick": 100, "end_tick": 500}]
    bomb = [{"event": "finish_plant", "tick": 300, "bombsite": "BombsiteB"}]
    blind = {"tick": 200, "attacker_steamid": 1, "victim_steamid": 2,
             "attacker_side": "terrorist", "victim_side": "counter-terrorist", "duration": 2.0}
    mate = {**blind, "victim_steamid": 3, "victim_side": "terrorist"}
    sites, matrix = round_extras(rounds, bomb, [blind, blind, mate])
    assert sites == {1: "B"}
    assert matrix == {"1>2": [2, 4.0]}
