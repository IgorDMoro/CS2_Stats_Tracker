"""Replay 2D: extrai posições da demo, salva por partida e serve para o navegador."""
import gzip
import json
import re
from pathlib import Path

import polars as pl
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

BASE = Path(__file__).parent
REPLAY_DIR = BASE / "replays"
AWPY_DIR = Path.home() / ".awpy"
router = APIRouter()


def replay_path(replay_id: str) -> Path:
    return REPLAY_DIR / f"{replay_id}.json.gz"


def _safe_df(getter):
    try:
        df = getter()
        return df if df is not None and len(df) > 0 else None
    except Exception:
        return None


def _round_num_val(val, digits=1):
    return round(float(val), digits) if val is not None else None


def _equipment(s):
    """Colete, kit, C4, arma e granadas de um snapshot."""
    nades = {k: int(s.get(c) or 0) for k, c in (("smoke", "smoke_grenades"), ("fire", "fire_grenades"),
             ("flash", "flashbangs"), ("he", "he_grenades"), ("decoy", "decoy_grenades"))}
    return {
        "armor": int(s.get("armor") or 0),
        "helmet": bool(s.get("has_helmet")),
        "kit": bool(s.get("has_defuser")),
        "c4": bool(s.get("has_bomb")),
        "weapon": s.get("primary_weapon") or s.get("secondary_weapon") or "",
        "nades": nades,
    }


def _trajectories(df, start, end, tickrate):
    """Caminho de cada granada, do arremesso até parar."""
    if df is None:
        return []
    out = []
    part = df.filter(pl.col("tick").is_between(start, end) & pl.col("x").is_not_null()).sort("tick")
    keys = [c for c in ("entity_id", "entity_serial") if c in part.columns]
    if not keys or len(part) == 0:
        return out
    for g in part.partition_by(keys, maintain_order=True):
        rows = g.to_dicts()
        name = str(rows[0].get("type") or rows[0].get("grenade_type") or "").lower()
        kind = next((k for k, words in (("smoke", ("smoke",)), ("flash", ("flash",)), ("decoy", ("decoy",)),
                     ("fire", ("molotov", "incendiary", "incgrenade", "fire")), ("he", ("he",)))
                     if any(w in name for w in words)), None)
        if kind is None:
            continue
        # descarta as amostras finais em que a granada já está parada
        last = len(rows) - 1
        while last > 0 and all(abs(rows[last][a] - rows[last - 1][a]) < 1 for a in "xyz"):
            last -= 1
        picked = rows[:last + 1:4]
        if picked[-1] is not rows[last]:
            picked.append(rows[last])
        out.append({
            "type": kind,
            "side": rows[0].get("thrower_side"),
            "thrower": rows[0].get("thrower_name") or "",
            "pts": [[round((r["tick"] - start) / tickrate, 2), round(r["x"]), round(r["y"]), round(r["z"])] for r in picked],
        })
    return out


def extract_replay(d, rounds, tickrate, fps=8):
    step = max(1, round(tickrate / fps))
    snaps = d.snapshots(every=step)
    kills_df = _safe_df(lambda: d.kills)
    bomb_df = _safe_df(lambda: d.bomb)
    smokes_df = _safe_df(lambda: d.smokes)
    fires_df = _safe_df(lambda: d.fires)
    grenades_df = _safe_df(lambda: d.grenades)
    blinds_df = _safe_df(lambda: d.blinds)
    damages_df = _safe_df(lambda: d.damages)

    # Exact victim active_weapon one tick before each kill
    victim_weapon_map: dict[tuple[int, str], str] = {}
    if kills_df is not None:
        kill_ticks = sorted({max(0, int(k["tick"]) - 1) for k in kills_df.iter_rows(named=True) if k.get("tick") is not None})
        if kill_ticks:
            try:
                ksnaps = d.snapshots(ticks=kill_ticks)
                for row in ksnaps.iter_rows(named=True):
                    sid = row.get("steamid")
                    t = row.get("tick")
                    aw = row.get("active_weapon")
                    if sid is not None and t is not None and aw is not None:
                        victim_weapon_map[(int(t), str(sid))] = str(aw).lower()
            except Exception:
                pass

    # Pre-index blinds and HE damages for fast matching
    blinds_rows = blinds_df.to_dicts() if blinds_df is not None else []
    he_dmg_rows = []
    if damages_df is not None and "weapon" in damages_df.columns:
        he_part = damages_df.filter(pl.col("weapon").cast(pl.Utf8).str.to_lowercase() == "hegrenade")
        he_dmg_rows = he_part.to_dicts() if len(he_part) > 0 else []

    # Detonations for flashbang & HE: last observed row per (entity_id, entity_serial)
    flash_detonations = None
    he_detonations = None
    if grenades_df is not None:
        g_sorted = grenades_df.sort("tick")
        group_cols = [c for c in ("entity_id", "entity_serial", "type") if c in g_sorted.columns]
        if group_cols:
            last_rows = g_sorted.group_by(group_cols).last()
            flash_detonations = last_rows.filter(pl.col("type") == "flashbang")
            he_detonations = last_rows.filter(pl.col("type") == "he")

    replay = []
    for r in rounds:
        start = r.get("freeze_end_tick") or r["start_tick"]
        end = r.get("official_end_tick") or r["end_tick"]
        round_start = r.get("start_tick") or start
        frames = {}
        part = snaps.filter(pl.col("tick").is_between(start, end)).sort("tick")
        for s in part.iter_rows(named=True):
            if s["steamid"] in (None, 0) or s["x"] is None:
                continue
            frames.setdefault(s["tick"], []).append({
                "id": str(s["steamid"]),
                "name": s["name"],
                "side": s["side"],
                "x": round(s["x"]),
                "y": round(s["y"]),
                "z": round(s["z"]) if s.get("z") is not None else 0,
                "yaw": round(s["yaw"] or 0, 1),
                "hp": s["health"] or 0,
                **_equipment(s),
            })

        def _rel(tick_val):
            return round((tick_val - start) / tickrate, 2)

        ev_kills = []
        if kills_df is not None:
            kp = kills_df.filter(pl.col("tick").is_between(start, end)).sort("tick")
            for k in kp.iter_rows(named=True):
                vid = str(k["victim_steamid"]) if k.get("victim_steamid") is not None else None
                kt_prev = max(0, int(k["tick"]) - 1) if k.get("tick") is not None else -1
                ev_kills.append({
                    "t": _rel(k["tick"]),
                    "attacker_id": str(k["attacker_steamid"]) if k.get("attacker_steamid") is not None else None,
                    "attacker": k.get("attacker_name") or "?",
                    "attacker_side": k.get("attacker_side"),
                    "ax": _round_num_val(k.get("attacker_x"), 0),
                    "ay": _round_num_val(k.get("attacker_y"), 0),
                    "az": _round_num_val(k.get("attacker_z"), 0),
                    "victim_id": vid,
                    "victim": k.get("victim_name") or "?",
                    "victim_side": k.get("victim_side"),
                    "victim_weapon": victim_weapon_map.get((kt_prev, vid)) if vid else None,
                    "vx": _round_num_val(k.get("victim_x"), 0),
                    "vy": _round_num_val(k.get("victim_y"), 0),
                    "vz": _round_num_val(k.get("victim_z"), 0),
                    "weapon": k.get("weapon") or "",
                    "hs": bool(k.get("headshot")),
                    "trade": bool(k.get("is_trade")),
                })

        ev_bomb = []
        if bomb_df is not None:
            bp = bomb_df.filter(pl.col("tick").is_between(round_start, end)).sort("tick")
            for b in bp.iter_rows(named=True):
                ev_bomb.append({
                    "t": max(0.0, _rel(b["tick"])),
                    "event": b.get("event") or "",
                    "name": b.get("name") or "",
                    "bombsite": b.get("bombsite"),
                    "x": _round_num_val(b.get("x"), 0),
                    "y": _round_num_val(b.get("y"), 0),
                    "z": _round_num_val(b.get("z"), 0),
                })

        ev_smokes = []
        if smokes_df is not None:
            sp = smokes_df.filter(
                (pl.col("start_tick") <= end) & (pl.col("end_tick") >= start)
            ).sort("start_tick")
            for sm in sp.iter_rows(named=True):
                ev_smokes.append({
                    "t0": max(0.0, _rel(sm["start_tick"])),
                    "t1": _rel(sm["end_tick"]),
                    "x": _round_num_val(sm.get("x"), 0),
                    "y": _round_num_val(sm.get("y"), 0),
                    "z": _round_num_val(sm.get("z"), 0),
                    "side": sm.get("thrower_side"),
                    "thrower_id": str(sm["thrower_steamid"]) if sm.get("thrower_steamid") is not None else None,
                    "thrower": sm.get("thrower_name") or "",
                })

        ev_fires = []
        if fires_df is not None:
            fp = fires_df.filter(
                (pl.col("start_tick") <= end) & (pl.col("end_tick") >= start)
            ).sort("start_tick")
            for fi in fp.iter_rows(named=True):
                ev_fires.append({
                    "t0": max(0.0, _rel(fi["start_tick"])),
                    "t1": _rel(fi["end_tick"]),
                    "x": _round_num_val(fi.get("x"), 0),
                    "y": _round_num_val(fi.get("y"), 0),
                    "z": _round_num_val(fi.get("z"), 0),
                    "side": fi.get("thrower_side"),
                    "thrower_id": str(fi["thrower_steamid"]) if fi.get("thrower_steamid") is not None else None,
                    "thrower": fi.get("thrower_name") or "",
                })

        ev_flashes = []
        if flash_detonations is not None:
            flash_win = tickrate * 0.5
            flp = flash_detonations.filter(pl.col("end_tick").is_between(start, end)).sort("end_tick")
            for fl in flp.iter_rows(named=True):
                tid = fl.get("thrower_steamid")
                tside = fl.get("thrower_side")
                et = fl["end_tick"]
                enemy_blinds = 0
                team_blinds = 0
                max_blind_s = 0.0
                for b in blinds_rows:
                    bt = b.get("tick")
                    if bt is None or abs(bt - et) > flash_win:
                        continue
                    if b.get("attacker_steamid") != tid:
                        continue
                    dur = float(b.get("duration") or 0.0)
                    if dur < 0.2:
                        continue
                    if b.get("victim_side") and tside and b.get("victim_side") != tside:
                        enemy_blinds += 1
                        if dur > max_blind_s:
                            max_blind_s = dur
                    elif b.get("victim_side") == tside:
                        team_blinds += 1
                ev_flashes.append({
                    "t": _rel(et),
                    "x": _round_num_val(fl.get("x"), 0),
                    "y": _round_num_val(fl.get("y"), 0),
                    "z": _round_num_val(fl.get("z"), 0),
                    "side": tside,
                    "thrower_id": str(tid) if tid is not None else None,
                    "thrower": fl.get("thrower_name") or "",
                    "enemy_blinds": enemy_blinds,
                    "team_blinds": team_blinds,
                    "max_blind_s": round(max_blind_s, 2),
                })

        ev_hes = []
        if he_detonations is not None:
            hep = he_detonations.filter(
                (pl.col("start_tick") <= end) & (pl.col("end_tick") >= start)
            ).sort("start_tick")
            for he in hep.iter_rows(named=True):
                tid = he.get("thrower_steamid")
                tside = he.get("thrower_side")
                st = he["start_tick"]
                et = he["end_tick"]
                enemy_dmg = 0
                hits = 0
                det_tick = None
                for dm in he_dmg_rows:
                    dt = dm.get("tick")
                    if dt is None or not (st <= dt <= et):
                        continue
                    if dm.get("attacker_steamid") != tid:
                        continue
                    if det_tick is None:
                        det_tick = dt
                    if dm.get("victim_side") and tside and dm.get("victim_side") != tside:
                        enemy_dmg += int(dm.get("dmg_health") or 0)
                        hits += 1
                # CS2 HE entities linger ~5s (319 ticks at 64 tick) after exploding
                if det_tick is None:
                    det_tick = max(st, et - round(tickrate * 5.0))
                if not (start <= det_tick <= end):
                    continue
                ev_hes.append({
                    "t": _rel(det_tick),
                    "x": _round_num_val(he.get("x"), 0),
                    "y": _round_num_val(he.get("y"), 0),
                    "z": _round_num_val(he.get("z"), 0),
                    "side": tside,
                    "thrower_id": str(tid) if tid is not None else None,
                    "thrower": he.get("thrower_name") or "",
                    "enemy_dmg": enemy_dmg,
                    "hits": hits,
                })

        replay.append({
            "round": r["round_num"],
            "winner": r["winner_side"],
            "frames": [{"t": (t - start) / tickrate, "players": p} for t, p in frames.items()],
            "events": {
                "kills": ev_kills,
                "bomb": ev_bomb,
                "smokes": ev_smokes,
                "fires": ev_fires,
                "flashes": ev_flashes,
                "hes": ev_hes,
                "nades": _trajectories(grenades_df, start, end, tickrate),
            },
        })
    return replay


def save_replay(path: Path, d, rounds, tickrate) -> None:
    data = {"map": d.header["map_name"], "rounds": extract_replay(d, rounds, tickrate)}
    path.parent.mkdir(exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump(data, f)


def _newest(pattern: str) -> Path:
    found = sorted(AWPY_DIR.rglob(pattern), key=lambda p: p.stat().st_mtime)
    if not found:
        raise HTTPException(404, f"{pattern} não encontrado. Rode: awpy get")
    return found[-1]


def _check_map(name: str) -> str:
    if not re.fullmatch(r"[a-z0-9_]+", name):
        raise HTTPException(400, "Mapa inválido.")
    return name


@router.get("/replay")
def replay_page():
    return FileResponse(BASE / "replay.html")


def score_before(rounds, index):
    """Placar antes do round, visto pelos lados atuais (os times trocam de lado)."""
    def ct_ids(r):
        players = r["frames"][0]["players"] if r["frames"] else []
        return {p["id"] for p in players if p["side"] == "counter-terrorist"}

    first = ct_ids(rounds[0])
    def a_is_ct(r):
        ids = ct_ids(r)
        return len(ids & first) * 2 >= len(ids)

    wins = [0, 0]  # time A (começa de CT), time B
    for r in rounds[:index]:
        a_won = (r["winner"] == "counter-terrorist") == a_is_ct(r)
        wins[0 if a_won else 1] += 1
    a, b = wins
    return {"ct": a, "t": b} if a_is_ct(rounds[index]) else {"ct": b, "t": a}


@router.get("/api/replay/{replay_id}/{index}")
def replay_round(replay_id: str, index: int):
    if replay_id == "latest":
        files = sorted(REPLAY_DIR.glob("*.json.gz"), key=lambda p: p.stat().st_mtime)
        path = files[-1] if files else None
    elif re.fullmatch(r"[0-9a-f]{64}", replay_id):
        path = replay_path(replay_id)
    else:
        path = None
    if path is None or not path.is_file():
        raise HTTPException(404, "Replay não encontrado. Envie a demo de novo.")
    with gzip.open(path, "rt", encoding="utf-8") as f:
        data = json.load(f)
    if not 0 <= index < len(data["rounds"]):
        raise HTTPException(404, "Round inexistente.")
    return {"map": data["map"], "total": len(data["rounds"]), "round": data["rounds"][index], "score": score_before(data["rounds"], index)}


@router.get("/api/radar/{map_name}.png")
def radar_image(map_name: str):
    return FileResponse(_newest(f"{_check_map(map_name)}.png"))


@router.get("/api/radar/{map_name}.json")
def radar_info(map_name: str):
    safe_name = _check_map(map_name)
    data = json.loads(_newest("map*data.json").read_text(encoding="utf-8"))
    info = data.get(safe_name)
    if not info:
        raise HTTPException(404, "Mapa sem dados de radar.")
    out = dict(info)
    lower_exists = any(AWPY_DIR.rglob(f"{safe_name}_lower.png"))
    lower_section = (info.get("verticalsections") or {}).get("lower") or {}
    lower_max_z = lower_section.get("AltitudeMax")
    out["has_lower"] = bool(lower_exists and lower_max_z is not None)
    out["lower_max_z"] = float(lower_max_z) if lower_max_z is not None else None
    return out
