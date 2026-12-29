"""Match Review pós-partida e insights históricos (pontos fracos + utilitários)."""

from __future__ import annotations

import gzip
import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from db import get_raw_settings
from history import list_matches, load_match
from replay import REPLAY_DIR

router = APIRouter()


def _safe_div(num: float, den: float, mult: float = 1.0, digits: int = 2) -> float | None:
    if not den:
        return None
    return round(num * mult / den, digits)


def _aggregate_stats(matches: list[dict[str, Any]], side: str = "all") -> dict[str, Any] | None:
    """Agrega totais ponderados por rounds para uma lista de partidas do histórico."""
    rounds = kills = deaths = assists = hs = kast = open_k = open_d = trade_k = 0
    clutches = clutch_attempts = 0
    damage = swing_sum = rating_weighted = 0.0
    count = 0

    for m in matches:
        prof = (m.get("stats") or {}).get(side)
        if not prof:
            continue
        t = prof.get("totals") or {}
        s = prof.get("summary") or {}
        r = int(t.get("rounds") or s.get("rounds") or 0)
        if r <= 0:
            continue
        count += 1
        rounds += r
        kills += int(t.get("kills") or s.get("kills") or 0)
        deaths += int(t.get("deaths") or s.get("deaths") or 0)
        assists += int(t.get("assists") or s.get("assists") or 0)
        hs += int(t.get("hs") or 0)
        kast += int(t.get("kast") or 0)
        open_k += int(t.get("open_k") or 0)
        open_d += int(t.get("open_d") or 0)
        trade_k += int(t.get("trade_k") or 0)
        clutches += int(t.get("clutches") or 0)
        clutch_attempts += int(t.get("clutch_attempts") or 0)
        damage += float(t.get("damage") or 0.0)
        swing_sum += float(t.get("swing_sum") or 0.0)
        if s.get("rating_est") is not None:
            rating_weighted += float(s["rating_est"]) * r

    if not rounds:
        return None

    return {
        "matches": count,
        "rounds": rounds,
        "rating_est": _safe_div(rating_weighted, rounds, 1.0, 2),
        "adr": _safe_div(damage, rounds, 1.0, 1),
        "kast": _safe_div(kast, rounds, 100.0, 1),
        "kd": _safe_div(kills, deaths, 1.0, 2),
        "hs": _safe_div(hs, kills, 100.0, 1),
        "swing_est": _safe_div(swing_sum, rounds, 1.0, 2),
        "open_k": open_k,
        "open_d": open_d,
        "open_diff": open_k - open_d,
        "open_death_rate": _safe_div(open_d, rounds, 100.0, 1),
        "trade_k": trade_k,
        "trade_rate": _safe_div(trade_k, kills, 100.0, 1),
        "clutches": clutches,
        "clutch_attempts": clutch_attempts,
    }


def _side_summary(prof: dict[str, Any] | None) -> dict[str, Any] | None:
    if not prof:
        return None
    s = prof.get("summary") or {}
    t = prof.get("totals") or {}
    rounds = int(t.get("rounds") or s.get("rounds") or 0)
    kills = int(t.get("kills") or s.get("kills") or 0)
    deaths = int(t.get("deaths") or s.get("deaths") or 0)
    return {
        "rounds": rounds,
        "kills": kills,
        "deaths": deaths,
        "assists": int(t.get("assists") or s.get("assists") or 0),
        "rating_est": s.get("rating_est"),
        "adr": s.get("adr"),
        "kd": s.get("kd"),
        "kast": _safe_div(int(t.get("kast") or 0), rounds, 100.0, 1) if rounds else s.get("kast"),
        "hs": _safe_div(int(t.get("hs") or 0), kills, 100.0, 1) if kills else s.get("hs"),
        "open_k": int(t.get("open_k") or 0),
        "open_d": int(t.get("open_d") or 0),
    }


def _aggregate_utility_from_replays(steamid: str) -> dict[str, Any]:
    totals = {
        "replays_scanned": 0,
        "flashes_thrown": 0,
        "flashes_empty": 0,
        "enemy_blinds": 0,
        "team_blinds": 0,
        "hes_thrown": 0,
        "hes_zero_dmg": 0,
        "he_enemy_dmg": 0,
        "grenade_deaths": 0,
    }
    if not steamid or not REPLAY_DIR.is_dir():
        return totals

    for path in REPLAY_DIR.glob("*.json.gz"):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue
        totals["replays_scanned"] += 1
        for r in data.get("rounds") or []:
            ev = r.get("events") or {}
            for fl in ev.get("flashes") or []:
                if str(fl.get("thrower_id") or "") != steamid or "enemy_blinds" not in fl:
                    continue
                eb = int(fl.get("enemy_blinds") or 0)
                tb = int(fl.get("team_blinds") or 0)
                totals["flashes_thrown"] += 1
                totals["enemy_blinds"] += eb
                totals["team_blinds"] += tb
                if eb == 0:
                    totals["flashes_empty"] += 1
            for he in ev.get("hes") or []:
                if str(he.get("thrower_id") or "") != steamid or "enemy_dmg" not in he:
                    continue
                dmg = int(he.get("enemy_dmg") or 0)
                totals["hes_thrown"] += 1
                totals["he_enemy_dmg"] += dmg
                if dmg == 0:
                    totals["hes_zero_dmg"] += 1
            for k in ev.get("kills") or []:
                if str(k.get("victim_id") or "") != steamid:
                    continue
                vw = (k.get("victim_weapon") or "").lower()
                if vw in {"smokegrenade", "flashbang", "hegrenade", "molotov", "incgrenade", "decoy"}:
                    totals["grenade_deaths"] += 1

    totals["empty_flash_pct"] = _safe_div(totals["flashes_empty"], totals["flashes_thrown"], 100.0, 1)
    totals["zero_dmg_he_pct"] = _safe_div(totals["hes_zero_dmg"], totals["hes_thrown"], 100.0, 1)
    totals["avg_he_dmg"] = _safe_div(totals["he_enemy_dmg"], totals["hes_thrown"], 1.0, 1)
    return totals


def _build_weaknesses(
    agg_all: dict[str, Any] | None,
    agg_t: dict[str, Any] | None,
    agg_ct: dict[str, Any] | None,
    util: dict[str, Any],
    min_matches: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    weaknesses: list[dict[str, Any]] = []
    suggested_goals: list[dict[str, Any]] = []

    if not agg_all or agg_all["matches"] < min_matches:
        return weaknesses, suggested_goals

    n = agg_all["matches"]
    r = agg_all["rounds"]

    if agg_t and agg_ct and agg_t.get("rating_est") is not None and agg_ct.get("rating_est") is not None:
        diff = round(agg_t["rating_est"] - agg_ct["rating_est"], 2)
        if abs(diff) >= 0.15:
            weaker = "T" if diff < 0 else "CT"
            weaknesses.append({
                "id": "side_gap",
                "title": f"Desempenho menor no lado {weaker}",
                "severity": "alta" if abs(diff) >= 0.25 else "média",
                "metric": f"T {agg_t['rating_est']:.2f} vs CT {agg_ct['rating_est']:.2f}",
                "sample": f"{n} partidas ({r} rounds)",
                "recommendation": f"Revise rounds do lado {weaker} no /replay e identifique duelos iniciais ou posições repetidas.",
            })

    if agg_all.get("open_death_rate") is not None and agg_all["open_death_rate"] >= 14.0:
        weaknesses.append({
            "id": "high_open_deaths",
            "title": "Alta taxa de primeira morte no round",
            "severity": "alta" if agg_all["open_death_rate"] >= 18.0 else "média",
            "metric": f"{agg_all['open_death_rate']:.1f}% dos rounds ({agg_all['open_d']} em {r})",
            "sample": f"{n} partidas",
            "recommendation": "Priorize duelos com flash/cobertura e evite agressões isoladas repetidas nos primeiros segundos.",
        })
        suggested_goals.append({
            "metric": "open_death_rate",
            "label": "Reduzir primeiras mortes",
            "target": round(max(8.0, agg_all["open_death_rate"] - 3.0), 1),
            "op": "<=",
            "window": 10,
        })

    if agg_all.get("kast") is not None and agg_all["kast"] < 68.0:
        weaknesses.append({
            "id": "low_kast",
            "title": "KAST abaixo da referência competitiva",
            "severity": "alta" if agg_all["kast"] < 62.0 else "média",
            "metric": f"{agg_all['kast']:.1f}%",
            "sample": f"{n} partidas ({r} rounds)",
            "recommendation": "Jogue mais próximo de aliados para garantir trocas e sobreviver em rounds vencidos.",
        })
        suggested_goals.append({
            "metric": "kast",
            "label": "Subir KAST médio",
            "target": round(min(75.0, agg_all["kast"] + 4.0), 1),
            "op": ">=",
            "window": 10,
        })

    if agg_all.get("adr") is not None and agg_all["adr"] < 70.0:
        weaknesses.append({
            "id": "low_adr",
            "title": "Dano médio por round (ADR) abaixo de 70",
            "severity": "média",
            "metric": f"{agg_all['adr']:.1f} ADR",
            "sample": f"{n} partidas ({r} rounds)",
            "recommendation": "Busque mais participação em trocas e dano de utilitários (HE/molotov) antes do contato.",
        })
        suggested_goals.append({
            "metric": "adr",
            "label": "Aumentar ADR médio",
            "target": round(agg_all["adr"] + 8.0, 1),
            "op": ">=",
            "window": 10,
        })

    if util.get("flashes_thrown", 0) >= 10 and (util.get("empty_flash_pct") or 0) >= 55.0:
        weaknesses.append({
            "id": "empty_flashes",
            "title": "Muitas flashbangs sem cegar inimigos",
            "severity": "média",
            "metric": f"{util['empty_flash_pct']:.1f}% ({util['flashes_empty']}/{util['flashes_thrown']})",
            "sample": f"{util['replays_scanned']} replay(s)",
            "recommendation": "Revise o timing e o ângulo das flashes no /replay para explodirem na linha de visão inimiga.",
        })

    if util.get("grenade_deaths", 0) >= 3:
        weaknesses.append({
            "id": "grenade_deaths",
            "title": "Mortes recorrentes segurando granada",
            "severity": "média",
            "metric": f"{util['grenade_deaths']} morte(s)",
            "sample": f"{util['replays_scanned']} replay(s)",
            "recommendation": "Recue para cobertura antes de puxar utilitários ou aguarde um aliado segurar o ângulo.",
        })

    return weaknesses, suggested_goals


@router.get("/api/review/{match_id}")
def get_match_review(match_id: str, steamid: str = Query(default="")):
    raw = get_raw_settings()
    sid = (steamid or raw.get("steam_id64") or "").strip()
    if not sid:
        raise HTTPException(400, "Informe seu SteamID64 em Configurações para gerar o Match Review.")

    payload = load_match(match_id)
    if not payload:
        raise HTTPException(404, "Partida não encontrada no histórico.")

    player = next((p for p in payload.get("players", []) if str(p.get("steamid") or "") == sid), None)
    if not player:
        raise HTTPException(404, "O SteamID64 configurado não participou desta partida.")

    profiles = player.get("profiles") or {}
    match_all = _side_summary(profiles.get("all"))
    match_t = _side_summary(profiles.get("T"))
    match_ct = _side_summary(profiles.get("CT"))

    # Histórico excluindo a partida atual para comparação justa
    history = [m for m in list_matches(sid) if m.get("id") != match_id]
    baseline = _aggregate_stats(history, "all")

    deltas: list[dict[str, Any]] = []
    strengths: list[str] = []
    weaknesses: list[str] = []

    def add_delta(key: str, label: str, digits: int = 2, suffix: str = "", good_high: bool = True, threshold: float = 0.0):
        cur = match_all.get(key) if match_all else None
        base = baseline.get(key) if baseline else None
        if cur is None or base is None:
            return
        d = round(float(cur) - float(base), digits)
        deltas.append({
            "key": key,
            "label": label,
            "current": round(float(cur), digits),
            "baseline": round(float(base), digits),
            "delta": d,
            "suffix": suffix,
            "good": (d >= 0) if good_high else (d <= 0),
        })
        if abs(d) >= threshold and threshold > 0:
            is_good = (d > 0) if good_high else (d < 0)
            msg = f"{label}: {cur:.{digits}f}{suffix} ({'+' if d > 0 else ''}{d:.{digits}f}{suffix} vs média histórica)"
            (strengths if is_good else weaknesses).append(msg)

    if match_all and baseline:
        add_delta("rating_est", "Rating (est.)", 2, "", True, 0.12)
        add_delta("adr", "ADR", 1, "", True, 8.0)
        add_delta("kast", "KAST", 1, "%", True, 5.0)
        add_delta("kd", "K/D", 2, "", True, 0.20)
        add_delta("hs", "HS", 1, "%", True, 10.0)

    if match_t and match_ct and match_t.get("rating_est") is not None and match_ct.get("rating_est") is not None:
        side_diff = round(float(match_t["rating_est"]) - float(match_ct["rating_est"]), 2)
        if abs(side_diff) >= 0.25:
            stronger, weaker = ("T", "CT") if side_diff > 0 else ("CT", "T")
            weaknesses.append(f"Queda no lado {weaker}: T {match_t['rating_est']:.2f} vs CT {match_ct['rating_est']:.2f}.")
            strengths.append(f"Destaque no lado {stronger} ({max(match_t['rating_est'], match_ct['rating_est']):.2f} rating).")

    return {
        "match_id": match_id,
        "map": payload.get("map") or (payload.get("match") or {}).get("map") or "",
        "score": payload.get("score"),
        "player_name": player.get("name") or sid,
        "steamid": sid,
        "baseline_matches": baseline["matches"] if baseline else 0,
        "all": match_all,
        "sides": {"T": match_t, "CT": match_ct},
        "deltas": deltas,
        "strengths": strengths,
        "weaknesses": weaknesses,
    }


@router.get("/api/insights")
def get_insights(
    steamid: str = Query(default=""),
    min_matches: int = Query(default=5, ge=1, le=50),
):
    raw = get_raw_settings()
    sid = (steamid or raw.get("steam_id64") or "").strip()
    if not sid:
        return {
            "steamid": "",
            "matches_analyzed": 0,
            "min_matches": min_matches,
            "has_enough_data": False,
            "weaknesses": [],
            "suggested_goals": [],
            "utility": {},
        }

    history = list_matches(sid)
    agg_all = _aggregate_stats(history, "all")
    agg_t = _aggregate_stats(history, "T")
    agg_ct = _aggregate_stats(history, "CT")
    util = _aggregate_utility_from_replays(sid)
    weaknesses, suggested_goals = _build_weaknesses(agg_all, agg_t, agg_ct, util, min_matches)

    return {
        "steamid": sid,
        "matches_analyzed": len(history),
        "min_matches": min_matches,
        "has_enough_data": len(history) >= min_matches,
        "totals": agg_all,
        "sides": {"T": agg_t, "CT": agg_ct},
        "utility": util,
        "weaknesses": weaknesses,
        "suggested_goals": suggested_goals,
    }


def _group_sessions(matches: list[dict[str, Any]], gap_hours: float = 2.0) -> list[dict[str, Any]]:
    """Agrupa partidas ordenadas cronologicamente quando o intervalo entre elas <= gap_hours."""
    if not matches:
        return []
    ordered = sorted(matches, key=lambda m: float(m.get("played_at") or m.get("imported_at") or 0.0))
    gap_s = gap_hours * 3600.0
    groups: list[list[dict[str, Any]]] = [[ordered[0]]]
    for m in ordered[1:]:
        prev_ts = float(groups[-1][-1].get("played_at") or groups[-1][-1].get("imported_at") or 0.0)
        cur_ts = float(m.get("played_at") or m.get("imported_at") or 0.0)
        if cur_ts - prev_ts <= gap_s:
            groups[-1].append(m)
        else:
            groups.append([m])

    sessions: list[dict[str, Any]] = []
    for g in reversed(groups):
        agg = _aggregate_stats(g, "all")
        first_ts = float(g[0].get("played_at") or g[0].get("imported_at") or 0.0)
        last_ts = float(g[-1].get("played_at") or g[-1].get("imported_at") or 0.0)
        r_start = ((g[0].get("stats") or {}).get("all") or {}).get("summary", {}).get("rating_est")
        r_end = ((g[-1].get("stats") or {}).get("all") or {}).get("summary", {}).get("rating_est")
        trend = None
        if len(g) >= 2 and r_start is not None and r_end is not None:
            trend = round(float(r_end) - float(r_start), 2)
        sessions.append({
            "start_ts": first_ts,
            "end_ts": last_ts,
            "matches_count": len(g),
            "maps": [m.get("map") or "" for m in g],
            "rating_est": agg["rating_est"] if agg else None,
            "adr": agg["adr"] if agg else None,
            "kast": agg["kast"] if agg else None,
            "first_rating": round(float(r_start), 2) if r_start is not None else None,
            "last_rating": round(float(r_end), 2) if r_end is not None else None,
            "trend_rating": trend,
        })
    return sessions


@router.get("/api/sessions")
def get_sessions(steamid: str = Query(default=""), gap_hours: float = Query(default=2.0, ge=0.5, le=12.0)):
    raw = get_raw_settings()
    sid = (steamid or raw.get("steam_id64") or "").strip()
    if not sid:
        return {"steamid": "", "sessions": []}
    history = list_matches(sid)
    return {"steamid": sid, "gap_hours": gap_hours, "sessions": _group_sessions(history, gap_hours)}


@router.get("/api/players/relations")
def get_player_relations(
    steamid: str = Query(default=""),
    min_matches: int = Query(default=2, ge=1, le=20),
):
    """Lista jogadores recorrentes nas demos do usuário, usando history_players."""
    from db import connect

    raw = get_raw_settings()
    sid = (steamid or raw.get("steam_id64") or "").strip()
    if not sid:
        return {"steamid": "", "players": [], "min_matches": min_matches}

    with connect() as conn:
        rows = conn.execute(
            """
            SELECT hp.steamid, hp.name, hp.match_id, me.stats_json AS my_stats
            FROM history_players hp
            JOIN history_players me ON me.match_id = hp.match_id AND me.steamid = ?
            WHERE hp.steamid != ?
            """,
            (sid, sid),
        ).fetchall()

    acc: dict[str, dict[str, Any]] = {}
    for row in rows:
        pid = str(row["steamid"])
        item = acc.setdefault(pid, {"steamid": pid, "name": row["name"] or pid, "matches": 0, "rating_sum": 0.0, "adr_sum": 0.0, "r_cnt": 0})
        if row["name"]:
            item["name"] = row["name"]
        item["matches"] += 1
        try:
            my_all = (json.loads(row["my_stats"]).get("all") or {}).get("summary") or {}
            if my_all.get("rating_est") is not None:
                item["rating_sum"] += float(my_all["rating_est"])
                item["r_cnt"] += 1
            if my_all.get("adr") is not None:
                item["adr_sum"] += float(my_all["adr"])
        except Exception:
            pass

    players = []
    for item in acc.values():
        if item["matches"] < min_matches:
            continue
        players.append({
            "steamid": item["steamid"],
            "name": item["name"],
            "matches": item["matches"],
            "my_avg_rating": round(item["rating_sum"] / item["r_cnt"], 2) if item["r_cnt"] else None,
            "my_avg_adr": round(item["adr_sum"] / item["r_cnt"], 1) if item["r_cnt"] else None,
        })
    players.sort(key=lambda p: (-p["matches"], p["name"].lower()))
    return {"steamid": sid, "min_matches": min_matches, "players": players[:30]}
