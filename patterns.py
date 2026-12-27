"""Agregação de padrões entre partidas a partir dos arquivos em replays/*.json.gz."""

from __future__ import annotations

import gzip
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from db import get_raw_settings
from replay import REPLAY_DIR

router = APIRouter()

CHECKPOINTS_S = (15.0, 30.0, 45.0)
MAX_PATHS = 80
MAX_HEAT_POINTS = 6000


def _iter_replays(map_filter: str | None = None):
    if not REPLAY_DIR.is_dir():
        return
    files = sorted(REPLAY_DIR.glob("*.json.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files:
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        if map_filter and data.get("map") != map_filter:
            continue
        yield path.name.replace(".json.gz", ""), data


def _avg(vals: list[float], digits: int = 1) -> float | None:
    if not vals:
        return None
    return round(sum(vals) / len(vals), digits)


def _nearest_ally_dist(player: dict[str, Any], frame_players: list[dict[str, Any]]) -> float | None:
    pid = player["id"]
    side = player["side"]
    px, py = player["x"], player["y"]
    best = None
    for other in frame_players:
        if other["id"] == pid or other["side"] != side or (other.get("hp") or 0) <= 0:
            continue
        dist = math.hypot(other["x"] - px, other["y"] - py)
        if best is None or dist < best:
            best = dist
    return best


def _frame_at(frames: list[dict[str, Any]], target_t: float) -> dict[str, Any] | None:
    best = None
    for f in frames:
        if f["t"] <= target_t:
            best = f
        else:
            break
    if best is None:
        return None
    if abs(best["t"] - target_t) > 2.5:
        return None
    return best


@router.get("/api/patterns/meta")
def patterns_meta():
    raw = get_raw_settings()
    default_sid = (raw.get("steam_id64") or "").strip()

    maps_count: dict[str, dict[str, int]] = defaultdict(lambda: {"matches": 0, "rounds": 0})
    player_matches: dict[str, set[str]] = defaultdict(set)
    player_rounds: Counter[str] = Counter()
    player_names: dict[str, str] = {}
    player_maps: dict[str, Counter[str]] = defaultdict(Counter)
    total_replays = 0

    for rid, data in _iter_replays():
        total_replays += 1
        m = data.get("map") or "desconhecido"
        rounds = data.get("rounds") or []
        maps_count[m]["matches"] += 1
        maps_count[m]["rounds"] += len(rounds)
        for r in rounds:
            frames = r.get("frames") or []
            if not frames:
                continue
            for p in frames[0].get("players") or []:
                pid = str(p.get("id") or "")
                if not pid:
                    continue
                player_matches[pid].add(rid)
                player_rounds[pid] += 1
                player_maps[pid][m] += 1
                if p.get("name"):
                    player_names[pid] = p["name"]

    maps = [
        {"map": m, "matches": v["matches"], "rounds": v["rounds"]}
        for m, v in sorted(maps_count.items())
    ]
    players = [
        {
            "id": pid,
            "name": player_names.get(pid, pid),
            "matches": len(player_matches[pid]),
            "rounds": player_rounds[pid],
            "maps": dict(player_maps[pid].most_common()),
        }
        for pid in sorted(
            player_matches.keys(),
            key=lambda x: (-len(player_matches[x]), -player_rounds[x], player_names.get(x, x)),
        )
    ]
    if default_sid not in player_matches and players:
        recommended_id = players[0]["id"]
    else:
        recommended_id = default_sid

    return {
        "total_replays": total_replays,
        "default_steam_id": default_sid,
        "recommended_player_id": recommended_id,
        "maps": maps,
        "players": players,
    }


def _new_group_acc() -> dict[str, Any]:
    return {
        "rounds": 0,
        "time_alive": [],
        "death_times": [],
        "died_count": 0,
        "ally_dists": [],
        "checkpoint_dists": {str(int(c)): [] for c in CHECKPOINTS_S},
        "checkpoint_alive": {str(int(c)): 0 for c in CHECKPOINTS_S},
        "grenades": {"smoke": 0, "fire": 0, "flash": 0, "he": 0},
    }


def _summarize_group(acc: dict[str, Any]) -> dict[str, Any]:
    n = acc["rounds"]
    g = acc["grenades"]
    total_g = sum(g.values())
    return {
        "rounds": n,
        "time_alive_avg_s": _avg(acc["time_alive"], 1),
        "death_rate_pct": round(100.0 * acc["died_count"] / n, 1) if n else None,
        "death_time_avg_s": _avg(acc["death_times"], 1),
        "ally_dist_avg": _avg(acc["ally_dists"], 0),
        "checkpoints": {
            key: {
                "alive_count": acc["checkpoint_alive"][key],
                "alive_pct": round(100.0 * acc["checkpoint_alive"][key] / n, 1) if n else None,
                "ally_dist_avg": _avg(acc["checkpoint_dists"][key], 0),
            }
            for key in acc["checkpoint_alive"]
        },
        "grenades_per_round": {
            "smoke": round(g["smoke"] / n, 2) if n else None,
            "fire": round(g["fire"] / n, 2) if n else None,
            "flash": round(g["flash"] / n, 2) if n else None,
            "he": round(g["he"] / n, 2) if n else None,
            "total": round(total_g / n, 2) if n else None,
        },
    }


@router.get("/api/patterns")
def patterns_data(
    map_name: str = Query(..., alias="map"),
    side: str = Query(..., pattern="^(terrorist|counter-terrorist)$"),
    player_id: str = Query(...),
):
    matches_seen: set[str] = set()
    won_acc = _new_group_acc()
    lost_acc = _new_group_acc()
    paths: list[dict[str, Any]] = []
    heat_won: list[list[int]] = []
    heat_lost: list[list[int]] = []
    deaths: list[dict[str, Any]] = []
    checkpoints: dict[str, list[dict[str, Any]]] = {str(int(c)): [] for c in CHECKPOINTS_S}
    player_name = player_id

    for rid, data in _iter_replays(map_filter=map_name):
        for r in data.get("rounds") or []:
            frames = r.get("frames") or []
            if not frames:
                continue

            # Find player in first frame to verify participation and side
            p0 = next((p for p in (frames[0].get("players") or []) if str(p.get("id")) == player_id), None)
            if p0 is None or p0.get("side") != side:
                continue

            matches_seen.add(rid)
            if p0.get("name"):
                player_name = p0["name"]
            won = r.get("winner") == side
            acc = won_acc if won else lost_acc
            acc["rounds"] += 1
            round_num = r.get("round")
            events = r.get("events") or {}

            # Death event for this player in this round
            death_ev = next(
                (k for k in (events.get("kills") or []) if str(k.get("victim_id")) == player_id),
                None,
            )
            if death_ev is not None:
                acc["died_count"] += 1
                dt = float(death_ev.get("t") or 0.0)
                acc["death_times"].append(dt)
                acc["time_alive"].append(dt)
                if death_ev.get("vx") is not None and death_ev.get("vy") is not None:
                    deaths.append({
                        "x": round(death_ev["vx"]),
                        "y": round(death_ev["vy"]),
                        "z": round(death_ev.get("vz") or 0),
                        "t": round(dt, 1),
                        "won": won,
                        "round": round_num,
                        "replay_id": rid,
                        "weapon": death_ev.get("weapon") or "",
                        "attacker": death_ev.get("attacker") or "?",
                    })
            else:
                last_t = float(frames[-1].get("t") or 0.0)
                acc["time_alive"].append(last_t)

            # Grenades thrown by this player in this round
            # (matches by thrower name since Phase 2 events store thrower name)
            p_name_low = player_name.lower()
            for gkey, ev_key in (("smoke", "smokes"), ("fire", "fires"), ("flash", "flashes"), ("he", "hes")):
                acc["grenades"][gkey] += sum(
                    1
                    for g in (events.get(ev_key) or [])
                    if (g.get("thrower") or "").lower() == p_name_low
                )

            # Sample trajectory, heatmap points, and nearest-ally distance
            path_pts: list[list[int]] = []
            round_dists: list[float] = []
            stride = 8  # ~1 sample per second at 8 fps
            for idx, f in enumerate(frames):
                if idx % stride != 0:
                    continue
                f_players = f.get("players") or []
                me = next((p for p in f_players if str(p.get("id")) == player_id), None)
                if me is None or (me.get("hp") or 0) <= 0:
                    break
                pt = [round(me["x"]), round(me["y"]), round(me.get("z") or 0)]
                path_pts.append(pt)
                if won and len(heat_won) < MAX_HEAT_POINTS:
                    heat_won.append(pt)
                elif not won and len(heat_lost) < MAX_HEAT_POINTS:
                    heat_lost.append(pt)
                nd = _nearest_ally_dist(me, f_players)
                if nd is not None:
                    round_dists.append(nd)

            if round_dists:
                acc["ally_dists"].append(sum(round_dists) / len(round_dists))

            if len(paths) < MAX_PATHS and len(path_pts) >= 2:
                paths.append({
                    "replay_id": rid,
                    "round": round_num,
                    "won": won,
                    "points": path_pts,
                })

            # Checkpoints at 15s, 30s, 45s
            for c_sec in CHECKPOINTS_S:
                ck = str(int(c_sec))
                cf = _frame_at(frames, c_sec)
                if cf is None:
                    continue
                f_players = cf.get("players") or []
                me = next((p for p in f_players if str(p.get("id")) == player_id), None)
                if me is None or (me.get("hp") or 0) <= 0:
                    continue
                acc["checkpoint_alive"][ck] += 1
                nd = _nearest_ally_dist(me, f_players)
                if nd is not None:
                    acc["checkpoint_dists"][ck].append(nd)
                checkpoints[ck].append({
                    "x": round(me["x"]),
                    "y": round(me["y"]),
                    "z": round(me.get("z") or 0),
                    "won": won,
                    "round": round_num,
                    "replay_id": rid,
                })

    total_rounds = won_acc["rounds"] + lost_acc["rounds"]
    if total_rounds == 0:
        return {
            "map": map_name,
            "side": side,
            "player_id": player_id,
            "player_name": player_name,
            "sample": {
                "matches": len(matches_seen),
                "rounds_total": 0,
                "rounds_won": 0,
                "rounds_lost": 0,
            },
            "paths": [],
            "heatmap": {"won": [], "lost": []},
            "deaths": [],
            "checkpoints": checkpoints,
            "comparison": {
                "won": _summarize_group(won_acc),
                "lost": _summarize_group(lost_acc),
            },
        }

    return {
        "map": map_name,
        "side": side,
        "player_id": player_id,
        "player_name": player_name,
        "sample": {
            "matches": len(matches_seen),
            "rounds_total": total_rounds,
            "rounds_won": won_acc["rounds"],
            "rounds_lost": lost_acc["rounds"],
        },
        "paths": paths,
        "heatmap": {
            "won": heat_won,
            "lost": heat_lost,
        },
        "deaths": deaths,
        "checkpoints": checkpoints,
        "comparison": {
            "won": _summarize_group(won_acc),
            "lost": _summarize_group(lost_acc),
        },
    }
