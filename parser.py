"""Único módulo que conhece o Awpy e trata extração segura de .dem / .bz2."""

from __future__ import annotations

import bz2
import hashlib
import os
import tempfile
from pathlib import Path
from typing import Any

from awpy import Demo

from config import MAX_EXTRACTED_BYTES
from engine import CT, T, build_profile, compute, compute_round_context_metrics, merge_buckets, summarize
from rating import estimate_rating
from replay import save_replay


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def safe_extract_bz2(src_path: str | Path, dst_path: str | Path, max_bytes: int = MAX_EXTRACTED_BYTES) -> int:
    """Extrai um arquivo .bz2 com limite estrito de tamanho para evitar bombas de descompressão."""
    written = 0
    with bz2.open(src_path, "rb") as src, open(dst_path, "wb") as dst:
        while chunk := src.read(1 << 20):
            written += len(chunk)
            if written > max_bytes:
                raise ValueError(
                    f"Arquivo descompactado excede o limite de {max_bytes // (1024 * 1024)} MB."
                )
            dst.write(chunk)
    if written == 0:
        raise ValueError("Arquivo .bz2 vazio ou corrompido.")
    return written


def _safe_to_dicts(getter) -> list[dict[str, Any]]:
    try:
        df = getter()
        return df.to_dicts() if df is not None else []
    except Exception:
        return []


def round_extras(rounds, bomb_events, blinds):
    """Bombsite de cada round e matriz de flashes em inimigos: {"autor>cegado": [vezes, segundos]}."""
    sites: dict[int, str] = {}
    matrix: dict[str, list[float]] = {}
    for r in rounds:
        start, end = r.get("freeze_end_tick"), r.get("end_tick")
        if start is None or end is None:
            continue
        for b in bomb_events:
            if b.get("event") == "finish_plant" and start <= (b.get("tick") or -1) <= end:
                site = str(b.get("bombsite") or "").upper().replace(" ", "").replace("_", "")
                if site.endswith(("A", "B")):
                    sites[r["round_num"]] = site[-1]
        for f in blinds:
            a, v = f.get("attacker_steamid"), f.get("victim_steamid")
            seconds = float(f.get("duration") or 0)
            enemy = f.get("attacker_side") != f.get("victim_side")
            if a and v and enemy and seconds >= 0.2 and start <= (f.get("tick") or -1) <= end:
                cell = matrix.setdefault(f"{a}>{v}", [0, 0.0])
                cell[0] += 1
                cell[1] = round(cell[1] + seconds, 1)
    return sites, matrix


def analyze(
    path: str | Path,
    trade_s: float = 5.0,
    *,
    source_name: str | None = None,
    replay_file: str | Path | None = None,
) -> dict[str, Any]:
    """Processa uma demo `.dem` ou `.dem.bz2` e retorna o relatório completo."""
    src = Path(path)
    if not src.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {src.name}")

    is_bz2 = src.name.lower().endswith(".bz2")
    if is_bz2:
        with tempfile.TemporaryDirectory() as tmp:
            extracted = Path(tmp) / "match.dem"
            safe_extract_bz2(src, extracted)
            return _analyze_dem(
                extracted,
                trade_s=trade_s,
                source_name=source_name or src.name,
                replay_file=replay_file,
            )

    return _analyze_dem(
        src,
        trade_s=trade_s,
        source_name=source_name or src.name,
        replay_file=replay_file,
    )


def _analyze_dem(
    dem_path: Path,
    trade_s: float,
    source_name: str,
    replay_file: str | Path | None = None,
) -> dict[str, Any]:
    if dem_path.stat().st_size == 0:
        raise ValueError("Arquivo de demo vazio.")

    d = Demo(str(dem_path))
    raw_rounds = _safe_to_dicts(lambda: d.rounds)
    rounds = [r for r in raw_rounds if not r.get("is_knife_round") and r.get("winner_side")]
    if not rounds:
        raise ValueError("Nenhum round válido encontrado na demo.")

    try:
        tickrate = float(d.tick_rate or 64.0)
    except Exception:
        tickrate = 64.0

    # Snapshots no freeze_end de cada round: rosters, armas iniciais e equipamento
    ticks = {r["freeze_end_tick"]: r["round_num"] for r in rounds if r.get("freeze_end_tick") is not None}
    rosters: dict[int, dict[Any, tuple[str, str]]] = {}
    loadouts: dict[tuple[int, Any], dict[str, Any]] = {}
    if ticks:
        try:
            snap_df = d.snapshots(ticks=list(ticks))
            for s in snap_df.to_dicts():
                side = s.get("side")
                sid = s.get("steamid")
                t = s.get("tick")
                if side in (T, CT) and sid not in (None, 0, "0") and t in ticks:
                    rn = ticks[t]
                    rosters.setdefault(rn, {})[sid] = (s.get("name") or str(sid), side)
                    loadouts[(rn, sid)] = {
                        "primary_weapon": s.get("primary_weapon"),
                        "secondary_weapon": s.get("secondary_weapon"),
                        "equipment_value": s.get("equipment_value"),
                    }
        except Exception as exc:
            raise ValueError(f"Falha ao ler snapshots de jogadores: {exc}") from exc

    if not rosters:
        raise ValueError("Não foi possível reconstruir as equipes da partida.")

    if replay_file is not None:
        save_replay(Path(replay_file), d, rounds, tickrate)

    # Kills, damages e shots
    kills = _safe_to_dicts(lambda: d.kills)
    damages = _safe_to_dicts(lambda: d.damages)
    shots: list[dict[str, Any]] = []
    try:
        shots_df = d.shots
        if shots_df is not None and len(shots_df) > 0:
            col = next(
                (c for c in ("steamid", "player_steamid", "shooter_steamid", "attacker_steamid") if c in shots_df.columns),
                None,
            )
            if col:
                shots = shots_df.to_dicts()
                for s in shots:
                    s["steamid"] = s.get(col)
    except Exception:
        shots = []

    # Bomb events (opcional)
    bomb_events = _safe_to_dicts(lambda: d.bomb)

    # Economia por round/lado (opcional)
    economy: dict[tuple[int, str], dict[str, Any]] = {}
    for row in _safe_to_dicts(lambda: d.round_economy):
        rn = row.get("round_num")
        side = row.get("side")
        if rn is not None and side in (T, CT):
            economy[(rn, side)] = {
                "equipment_value": row.get("equipment_value"),
                "buy_type": row.get("buy_type"),
            }

    header = {}
    try:
        header = dict(d.header or {})
    except Exception:
        header = {}
    map_name = header.get("map_name") or "desconhecido"

    result = compute(
        rounds,
        rosters,
        kills,
        damages,
        shots,
        trade_s=trade_s,
        tickrate=tickrate,
        bomb_events=bomb_events,
        economy=economy,
        loadouts=loadouts,
        map_name=map_name,
        collect_round_history=True,
    )
    stats = result["players"]
    round_history = result["rounds"]
    sites, flash_matrix = round_extras(rounds, bomb_events, _safe_to_dicts(lambda: d.blinds))
    for h in round_history:
        h["site"] = sites.get(h["round_num"])

    # Identifica Time A / Time B a partir do primeiro round válido (respeitando trocas de lado e OT)
    first_round_num = next((r["round_num"] for r in rounds if r["round_num"] in rosters), None)
    first_roster = rosters.get(first_round_num, {}) if first_round_num is not None else {}
    team_a = {sid for sid, (_, side) in first_roster.items() if side == CT}

    score = [0, 0]
    winners = {}
    for r in rounds:
        roster = rosters.get(r["round_num"], {})
        a_sides = [side for sid, (_, side) in roster.items() if sid in team_a]
        if not a_sides:
            continue
        a_side = max((T, CT), key=a_sides.count)
        won = 0 if r["winner_side"] == a_side else 1
        score[won] += 1
        winners[r["round_num"]] = "AB"[won]
    for h in round_history:
        h["winner_team"] = winners.get(h["round_num"])

    players_payload = []
    for sid, p in stats.items():
        buckets = list(p["sides"].values())
        total_bucket = merge_buckets(buckets)

        t_profile = build_profile(p["sides"][T]) if T in p["sides"] else None
        ct_profile = build_profile(p["sides"][CT]) if CT in p["sides"] else None
        r_t = t_profile["summary"]["rating_est"] if t_profile else None
        r_ct = ct_profile["summary"]["rating_est"] if ct_profile else None
        all_profile = build_profile(total_bucket, rating_t=r_t, rating_ct=r_ct)

        ctx_rounds = []
        for h in round_history:
            rn = h.get("round_num")
            roster = rosters.get(rn, {})
            if sid not in roster:
                continue
            _, p_side = roster[sid]
            dead_in_round = any(str(k.get("victim")) == str(sid) for k in (h.get("kills") or []))
            econ_info = economy.get((rn, p_side), {}) if economy else {}
            ctx_rounds.append({
                "round": rn,
                "winner": h.get("winner_side"),
                "player_side": p_side,
                "survived": not dead_in_round,
                "economy": econ_info.get("buy_type"),
            })
        context_metrics = compute_round_context_metrics(ctx_rounds, str(sid))

        players_payload.append(
            {
                "steamid": str(sid),
                "name": p["name"],
                "avatar": None,
                "team": "A" if sid in team_a else "B",
                "context": context_metrics,
                # Compatibilidade com UI/API anterior
                "all": all_profile["legacy"],
                **({("T"): t_profile["legacy"]} if t_profile else {}),
                **({("CT"): ct_profile["legacy"]} if ct_profile else {}),
                # Perfis completos novos
                "profiles": {
                    "all": all_profile,
                    **({"T": t_profile} if t_profile else {}),
                    **({"CT": ct_profile} if ct_profile else {}),
                },
            }
        )

    # Ordena por time e Rating estimado decrescente
    players_payload.sort(
        key=lambda pl: (
            pl["team"],
            -(pl["profiles"]["all"]["summary"]["rating_est"] or 0.0),
        )
    )

    winner_team = "Empate"
    if score[0] > score[1]:
        winner_team = "Time A"
    elif score[1] > score[0]:
        winner_team = "Time B"

    return {
        "map": map_name,
        "source_name": source_name,
        "score": score,
        "winner_team": winner_team,
        "total_rounds": len(rounds),
        "tickrate": tickrate,
        "trade_window_s": trade_s,
        "data_availability": {
            "kills": bool(kills),
            "damages": bool(damages),
            "shots": bool(shots),
            "bomb": bool(bomb_events),
            "economy": bool(economy),
            "loadouts": bool(loadouts),
        },
        "rounds": round_history,
        "flash_matrix": flash_matrix,
        "players": players_payload,
    }
