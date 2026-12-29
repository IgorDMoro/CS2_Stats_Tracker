"""Alertas ("pontos para revisar") extraídos de um replay salvo."""

from __future__ import annotations

import gzip
import json
import math
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from db import get_raw_settings
from replay import REPLAY_DIR, replay_path

router = APIRouter()

GRENADE_LABELS = {
    "smokegrenade": "smoke",
    "flashbang": "flashbang",
    "hegrenade": "HE",
    "molotov": "molotov",
    "incgrenade": "incendiária",
    "decoy": "decoy",
}

ALERT_LABELS = {
    "isolated_death": "Morte isolada",
    "opening_death": "Primeira morte do round",
    "man_advantage_death": "Morte com vantagem numérica",
    "empty_flash": "Flash sem cegar inimigo",
    "zero_dmg_he": "HE sem dano",
    "grenade_death": "Morte com granada na mão",
    "lost_clutch": "Clutch perdido",
}


def _resolve_replay(replay_id: str):
    if replay_id == "latest":
        files = sorted(REPLAY_DIR.glob("*.json.gz"), key=lambda p: p.stat().st_mtime)
        if not files:
            return None, None
        path = files[-1]
        return path.name.replace(".json.gz", ""), path
    if re.fullmatch(r"[0-9a-f]{64}", replay_id):
        path = replay_path(replay_id)
        if path.is_file():
            return replay_id, path
    return None, None


def _frame_at(frames: list[dict[str, Any]], target_t: float) -> dict[str, Any] | None:
    best = None
    for f in frames:
        if f["t"] <= target_t:
            best = f
        else:
            break
    return best


def _nearest_ally(victim_id: str, victim_side: str, vx: float, vy: float, frame_players: list[dict[str, Any]]):
    best_dist = None
    best_name = None
    alive_allies = 0
    for p in frame_players:
        if str(p.get("id")) == victim_id or p.get("side") != victim_side or (p.get("hp") or 0) <= 0:
            continue
        alive_allies += 1
        d = math.hypot(p["x"] - vx, p["y"] - vy)
        if best_dist is None or d < best_dist:
            best_dist = d
            best_name = p.get("name") or "?"
    return alive_allies, best_dist, best_name


@router.get("/api/alerts")
def get_alerts(
    replay_id: str = Query(default="latest"),
    player_id: str = Query(default=""),
    iso_dist: float = Query(default=750.0, ge=250.0, le=2000.0),
):
    rid, path = _resolve_replay(replay_id)
    if path is None or rid is None:
        raise HTTPException(404, "Replay não encontrado. Importe ou analise uma demo primeiro.")

    with gzip.open(path, "rt", encoding="utf-8") as f:
        data = json.load(f)

    rounds = data.get("rounds") or []
    raw = get_raw_settings()
    default_sid = (raw.get("steam_id64") or "").strip()

    players_map: dict[str, str] = {}
    for r in rounds:
        frames = r.get("frames") or []
        if frames:
            for p in frames[0].get("players") or []:
                pid = str(p.get("id") or "")
                if pid:
                    players_map[pid] = p.get("name") or pid

    selected_pid = player_id.strip()
    if selected_pid == "":
        selected_pid = default_sid if default_sid in players_map else "all"

    def match_player(pid: str | None) -> bool:
        if selected_pid == "all":
            return True
        return pid is not None and str(pid) == selected_pid

    items: list[dict[str, Any]] = []
    summary = {k: 0 for k in ALERT_LABELS}
    utility_summary = {
        "flashes_thrown": 0,
        "flashes_empty": 0,
        "enemy_blinds": 0,
        "team_blinds": 0,
        "blind_duration_s": 0.0,
        "hes_thrown": 0,
        "hes_zero_dmg": 0,
        "he_enemy_dmg": 0,
        "grenade_deaths": 0,
    }
    has_detailed_events = False

    for r in rounds:
        rn = r.get("round")
        frames = r.get("frames") or []
        ev = r.get("events") or {}

        # 1) Kills: morte isolada, primeira morte, vantagem numérica & morte com granada na mão
        kills = sorted(ev.get("kills") or [], key=lambda x: float(x.get("t") or 0.0))
        first_kill_id = kills[0] if kills else None
        for k in kills:
            vid = k.get("victim_id")
            if not match_player(vid):
                continue
            vname = k.get("victim") or "?"
            vside = k.get("victim_side") or ""
            kt = float(k.get("t") or 0.0)
            seek_t = round(max(0.0, kt - 2.0), 1)
            vx, vy = k.get("vx"), k.get("vy")

            # Primeira morte do round
            if k is first_kill_id:
                items.append({
                    "type": "opening_death",
                    "label": ALERT_LABELS["opening_death"],
                    "round": rn,
                    "t": round(kt, 1),
                    "seek_t": seek_t,
                    "player_id": str(vid),
                    "player_name": vname,
                    "side": vside,
                    "reason": (
                        f"Primeira eliminação sofrida no round (aos {round(kt, 1)}s, para {k.get('attacker') or '?'}). "
                        "Revise se havia cobertura, utilitário ou se o duelo era necessário."
                    ),
                })
                summary["opening_death"] += 1

            # Morte com granada na mão
            vw = (k.get("victim_weapon") or "").lower()
            if "victim_weapon" in k:
                has_detailed_events = True
            if vw in GRENADE_LABELS:
                glabel = GRENADE_LABELS[vw]
                utility_summary["grenade_deaths"] += 1
                items.append({
                    "type": "grenade_death",
                    "label": ALERT_LABELS["grenade_death"],
                    "round": rn,
                    "t": round(kt, 1),
                    "seek_t": seek_t,
                    "player_id": str(vid),
                    "player_name": vname,
                    "side": vside,
                    "reason": (
                        f"Morreu segurando {glabel} (para {k.get('attacker') or '?'}). "
                        "Vale revisar se estava em área exposta ou se dava para puxar antes com cobertura."
                    ),
                })
                summary["grenade_death"] += 1

            cf = _frame_at(frames, kt) if frames else None

            # Morte em vantagem numérica (antes da morte, seu lado tinha mais vivos)
            if cf and vside:
                all_p = cf.get("players") or []
                alive_ally = sum(1 for p in all_p if p.get("side") == vside and (p.get("hp") or 0) > 0)
                alive_enemy = sum(1 for p in all_p if p.get("side") and p.get("side") != vside and (p.get("hp") or 0) > 0)
                if alive_ally > alive_enemy:
                    items.append({
                        "type": "man_advantage_death",
                        "label": ALERT_LABELS["man_advantage_death"],
                        "round": rn,
                        "t": round(kt, 1),
                        "seek_t": seek_t,
                        "player_id": str(vid),
                        "player_name": vname,
                        "side": vside,
                        "reason": (
                            f"Morreu em vantagem numérica ({alive_ally}v{alive_enemy}) para {k.get('attacker') or '?'}. "
                            "Em vantagem, jogar por troca ou tempo costuma reduzir risco."
                        ),
                    })
                    summary["man_advantage_death"] += 1

            # Morte isolada (sem possibilidade de troca)
            if not k.get("trade") and vx is not None and vy is not None and cf:
                alive_allies, best_dist, best_name = _nearest_ally(
                    str(vid), vside, vx, vy, cf.get("players") or []
                )
                if alive_allies > 0 and best_dist is not None and best_dist > iso_dist:
                    items.append({
                        "type": "isolated_death",
                        "label": ALERT_LABELS["isolated_death"],
                        "round": rn,
                        "t": round(kt, 1),
                        "seek_t": seek_t,
                        "player_id": str(vid),
                        "player_name": vname,
                        "side": vside,
                        "reason": (
                            f"Aliado vivo mais próximo ({best_name}) estava a {round(best_dist)} u.j. "
                            f"(acima de {round(iso_dist)} u.j.). "
                            "Pode fazer sentido em lurk ou coleta de informação — revise se dava para jogar mais próximo para troca."
                        ),
                    })
                    summary["isolated_death"] += 1

        # 2) Flashes sem cegar inimigo
        for fl in ev.get("flashes") or []:
            if "enemy_blinds" not in fl:
                continue
            has_detailed_events = True
            tid = fl.get("thrower_id")
            if not match_player(tid):
                continue
            eb = int(fl.get("enemy_blinds") or 0)
            tb = int(fl.get("team_blinds") or 0)
            utility_summary["flashes_thrown"] += 1
            utility_summary["enemy_blinds"] += eb
            utility_summary["team_blinds"] += tb
            utility_summary["blind_duration_s"] = round(
                utility_summary["blind_duration_s"] + float(fl.get("blind_duration") or fl.get("duration") or 0.0), 2
            )
            if eb == 0:
                utility_summary["flashes_empty"] += 1
                ft = float(fl.get("t") or 0.0)
                team_note = (
                    f" ({tb} aliado(s) cegado(s))"
                    if tb > 0
                    else ""
                )
                items.append({
                    "type": "empty_flash",
                    "label": ALERT_LABELS["empty_flash"],
                    "round": rn,
                    "t": round(ft, 1),
                    "seek_t": round(max(0.0, ft - 2.0), 1),
                    "player_id": str(tid) if tid else "",
                    "player_name": fl.get("thrower") or "?",
                    "side": fl.get("side") or "",
                    "reason": (
                        f"Nenhum inimigo cegado (≥0,2s) próximo à explosão{team_note}. "
                        "Às vezes uma flash serve para forçar recuo ou checar posição — revise o timing e o ângulo."
                    ),
                })
                summary["empty_flash"] += 1

        # 3) HEs sem dano
        for he in ev.get("hes") or []:
            if "enemy_dmg" not in he:
                continue
            has_detailed_events = True
            tid = he.get("thrower_id")
            if not match_player(tid):
                continue
            dmg = int(he.get("enemy_dmg") or 0)
            utility_summary["hes_thrown"] += 1
            utility_summary["he_enemy_dmg"] += dmg
            if dmg == 0:
                utility_summary["hes_zero_dmg"] += 1
                ht = float(he.get("t") or 0.0)
                items.append({
                    "type": "zero_dmg_he",
                    "label": ALERT_LABELS["zero_dmg_he"],
                    "round": rn,
                    "t": round(ht, 1),
                    "seek_t": round(max(0.0, ht - 2.0), 1),
                    "player_id": str(tid) if tid else "",
                    "player_name": he.get("thrower") or "?",
                    "side": he.get("side") or "",
                    "reason": (
                        "Nenhum dano registrado em inimigos. "
                        "Pode ter sido usada para abrir smoke ou negar espaço — revise se havia outra oportunidade."
                    ),
                })
                summary["zero_dmg_he"] += 1

    items.sort(key=lambda x: (x["round"], x["t"]))

    # 4) Clutch perdido (último vivo do lado perdedor contra >=1 inimigo vivo)
    def _norm_side(val: str | None) -> str:
        s = str(val or "").strip().lower()
        if s in ("ct", "counter-terrorist", "counterterrorist"):
            return "CT"
        if s in ("t", "terrorist"):
            return "T"
        return ""

    clutch_summary = {"won": 0, "lost": 0, "total": 0, "win_rate": None}
    for r in rounds:
        winner = _norm_side(r.get("winner"))
        if winner not in ("T", "CT"):
            continue
        frames = r.get("frames") or []
        if not frames:
            continue
        rn = r.get("round")
        seen_won = set()
        seen_lost = set()
        for f in frames:
            ps = f.get("players") or []
            alive_t = [p for p in ps if _norm_side(p.get("side")) == "T" and (p.get("hp") or 0) > 0]
            alive_ct = [p for p in ps if _norm_side(p.get("side")) == "CT" and (p.get("hp") or 0) > 0]
            # Clutch vencido (último vivo do lado vencedor contra >=1 inimigo vivo)
            winner_alive = alive_t if winner == "T" else alive_ct
            w_opp_alive = alive_ct if winner == "T" else alive_t
            if len(winner_alive) == 1 and len(w_opp_alive) >= 1:
                wp = winner_alive[0]
                wpid = str(wp.get("id") or "")
                if match_player(wpid) and wpid not in seen_won:
                    seen_won.add(wpid)
                    clutch_summary["won"] += 1
            # Clutch perdido (último vivo do lado perdedor contra >=1 inimigo vivo)
            loser_alive = alive_t if winner == "CT" else alive_ct
            opp_alive = alive_ct if winner == "CT" else alive_t
            if len(loser_alive) == 1 and len(opp_alive) >= 1:
                lp = loser_alive[0]
                lpid = str(lp.get("id") or "")
                if match_player(lpid) and lpid not in seen_lost:
                    seen_lost.add(lpid)
                    clutch_summary["lost"] += 1
                    ft = float(f.get("t") or 0.0)
                    items.append({
                        "type": "lost_clutch",
                        "label": ALERT_LABELS["lost_clutch"],
                        "round": rn,
                        "t": round(ft, 1),
                        "seek_t": round(max(0.0, ft - 2.0), 1),
                        "player_id": lpid,
                        "player_name": lp.get("name") or "?",
                        "side": _norm_side(lp.get("side")),
                        "reason": (
                            f"Último vivo do seu time em situação 1v{len(opp_alive)} em round perdido. "
                            "Revise o posicionamento, uso de utilitário e tempo de bomba."
                        ),
                    })
                    summary["lost_clutch"] += 1

    clutch_summary["total"] = clutch_summary["won"] + clutch_summary["lost"]
    if clutch_summary["total"] > 0:
        clutch_summary["win_rate"] = round((clutch_summary["won"] / clutch_summary["total"]) * 100.0, 1)

    items.sort(key=lambda x: (x["round"], x["t"]))

    players = [
        {"id": pid, "name": name}
        for pid, name in sorted(players_map.items(), key=lambda kv: kv[1].lower())
    ]

    return {
        "replay_id": rid,
        "map": data.get("map"),
        "sample_rounds": len(rounds),
        "selected_player_id": selected_pid,
        "iso_dist": iso_dist,
        "has_detailed_events": has_detailed_events,
        "players": players,
        "summary": summary,
        "clutch_summary": clutch_summary,
        "utility_summary": utility_summary,
        "total": len(items),
        "items": items,
        "disclaimer": (
            "Estes alertas são pontos para revisar, não erros absolutos. "
            "Contexto do round (lurk, fake, economia, pressão de tempo ou controle de espaço) pode justificar cada jogada."
        ),
    }
