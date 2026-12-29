"""Motor puro de estatísticas de CS2 (sem depender do Awpy).

Separa:
- Leitura/normalização dos eventos.
- Reconstrução dos rounds e equipes.
- Cálculo de trades, opening duels, clutches e Round Swing estimado.
- Agregação por lado (T/CT) e total.
- Geração do resumo principal e das 7 categorias avançadas (com nota 0-100).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from rating import (
    CT,
    T,
    estimate_rating,
    estimate_win_probability,
    score_category,
    score_linear,
)

TICKRATE = 64.0

SNIPER_WEAPONS = {"awp", "ssg08", "scar20", "g3sg1"}
GRENADE_MAP = {
    "smokegrenade": "smoke",
    "flashbang": "flash",
    "molotov": "molotov",
    "incgrenade": "molotov",
    "hegrenade": "he",
}
NON_WEAPON_ATTACKS = set(GRENADE_MAP.keys()) | {"decoy", "c4", "knife", "knife_t"}


def _clean_weapon(name: Any) -> str:
    if not name:
        return ""
    return str(name).lower().removeprefix("weapon_")


def _is_knife(weapon: str) -> bool:
    return weapon.startswith("knife") or weapon in {"bayonet", "knifegg"}


def _is_sniper(weapon: str) -> bool:
    return weapon in SNIPER_WEAPONS


def _div(num: float | int, den: float | int, mult: float = 1.0, digits: int = 2) -> float | None:
    if not den:
        return None
    return round(mult * num / den, digits)


def _new_bucket() -> dict[str, Any]:
    return {
        "rounds": 0,
        "rounds_won": 0,
        "kills": 0,
        "kills_in_wins": 0,
        "deaths": 0,
        "assists": 0,
        "assisted_kills": 0,
        "hs": 0,
        "damage": 0.0,
        "damage_taken": 0.0,
        "rws_sum": 0.0,
        "kast": 0,
        "rounds_with_kill": 0,
        "multi": 0,
        "open_k": 0,
        "open_d": 0,
        "open_attempts": 0,
        "open_d_traded": 0,
        "trade_k": 0,
        "trade_opps": 0,
        "trade_denials": 0,
        "tradeable_d": 0,
        "traded_d": 0,
        "bait_assists": 0,
        "bait_kills": 0,
        "perfect_kills": 0,
        "clutches": 0,
        "clutch_attempts": 0,
        "last_alive_rounds": 0,
        "post_plant_rounds": 0,
        "alive_post_plant": 0,
        "time_alive_s": 0.0,
        "first_duel_times": [],
        "first_duel_ranks": [],
        "weapon_attacks": 0,
        "has_shots_data": False,
        "has_loadout_data": False,
        "sniper_rounds": 0,
        "sniper_kills": 0,
        "awp_rounds": 0,
        "awp_kills": 0,
        "smoke": 0,
        "flash": 0,
        "molotov": 0,
        "he": 0,
        "swing_sum": 0.0,
    }


def compute(
    rounds: list[dict[str, Any]],
    rosters: dict[int, dict[Any, tuple[str, str]]],
    kills: list[dict[str, Any]],
    damages: list[dict[str, Any]],
    shots: list[dict[str, Any]],
    trade_s: float = 5.0,
    *,
    tickrate: float = TICKRATE,
    bomb_events: list[dict[str, Any]] | None = None,
    economy: dict[tuple[int, str], dict[str, Any]] | None = None,
    loadouts: dict[tuple[int, Any], dict[str, Any]] | None = None,
    map_name: str | None = None,
    collect_round_history: bool = False,
) -> dict[Any, Any]:
    """Calcula acumuladores por jogador e lado (T/CT).

    Assinatura posicional compatível com os testes originais:
    compute(rounds, rosters, kills, damages, shots, trade_s=5.0)
    """
    tr = float(tickrate or TICKRATE)
    window = trade_s * tr
    out: dict[Any, dict[str, Any]] = {}
    bomb_events = bomb_events or []
    economy = economy or {}
    loadouts = loadouts or {}
    has_shots_dataset = bool(shots)
    has_loadouts_dataset = bool(loadouts)
    round_history: list[dict[str, Any]] = []

    def enemy_event(e: dict[str, Any]) -> bool:
        a_side = e.get("attacker_side")
        v_side = e.get("victim_side")
        a_id = e.get("attacker_steamid")
        v_id = e.get("victim_steamid")
        if not a_side or not v_side or a_side == v_side:
            return False
        if a_id is not None and v_id is not None and a_id == v_id:
            return False
        return True

    for r in rounds:
        rn = r["round_num"]
        roster = rosters.get(rn, {})
        if not roster:
            continue

        start_t = r.get("start_tick", 0)
        freeze_t = r.get("freeze_end_tick", start_t)
        end_t = r.get("end_tick", start_t)
        off_end_t = r.get("official_end_tick", end_t)
        winner_side = r.get("winner_side")

        def inside(e: dict[str, Any]) -> bool:
            t = e.get("tick")
            if t is None:
                return False
            return (start_t <= t < off_end_t) or (t == end_t)

        ks = sorted((k for k in kills if inside(k)), key=lambda e: e["tick"])
        ds = [d for d in damages if inside(d)]
        sh = [s for s in shots if inside(s)]
        bm = [b for b in bomb_events if inside(b)]

        plant_event = next(
            (b for b in bm if str(b.get("event", "")).lower() in {"finish_plant", "plant", "bomb_planted", "planted"}),
            None,
        )
        plant_tick = plant_event.get("tick") if plant_event else None

        # Economia por lado neste round
        econ_t = economy.get((rn, T), {}).get("equipment_value")
        econ_ct = economy.get((rn, CT), {}).get("equipment_value")

        # Trades, trade opportunities, trade denials e opening duels
        dead = {k.get("victim_steamid") for k in ks if k.get("victim_steamid") is not None}
        traded_victims: set[Any] = set()
        trade_kill_idx: set[int] = set()
        trade_opp_players: set[Any] = set()
        trade_denial_players: set[Any] = set()
        tradeable_deaths: set[Any] = set()
        death_time_by_victim: dict[Any, float] = {}

        # Acompanhamento de vivos e Round Swing estimado
        alive_by_side: dict[str, set[Any]] = {
            s: {sid for sid, (_, side) in roster.items() if side == s} for s in (T, CT)
        }
        initial_counts = {T: len(alive_by_side[T]), CT: len(alive_by_side[CT])}
        round_duration_ticks = max(1.0, float(end_t - freeze_t))

        def _time_left_ratio(tick: float) -> float:
            return max(0.0, min(1.0, (end_t - tick) / round_duration_ticks))

        # First duel (opening) e primeiro duelo por jogador
        opening = next((k for k in ks if enemy_event(k)), None)
        first_duel_tick_by_player: dict[Any, float] = {}
        for k in ks:
            if not enemy_event(k):
                continue
            a_id = k.get("attacker_steamid")
            v_id = k.get("victim_steamid")
            if a_id in roster and a_id not in first_duel_tick_by_player:
                first_duel_tick_by_player[a_id] = k["tick"]
            if v_id in roster and v_id not in first_duel_tick_by_player:
                first_duel_tick_by_player[v_id] = k["tick"]

        # Dano por (attacker, victim) para "perfect kill" e "bait assist"
        dmg_by_victim: dict[Any, list[dict[str, Any]]] = defaultdict(list)
        dmg_by_pair: dict[tuple[Any, Any], float] = defaultdict(float)
        for d in ds:
            if not enemy_event(d):
                continue
            dmg_val = min(float(d.get("dmg_health", 0) or 0), float(d.get("health_pre", 100) or 100))
            dmg_by_pair[(d.get("attacker_steamid"), d.get("victim_steamid"))] += dmg_val
            dmg_by_victim[d.get("victim_steamid")].append(d)

        # Clutches: último vivo com inimigo vivo
        clutch_candidate: dict[str, Any] = {}
        last_alive_set: set[Any] = set()

        # Swing por jogador no round
        swing_delta: dict[Any, float] = defaultdict(float)
        round_kills_log: list[dict[str, Any]] = []

        # Track de mortes que abriram janela de trade (victim_side -> list of kill events)
        pending_trade_windows: list[dict[str, Any]] = []
        bomb_planted_now = False

        # Primeiro evento de plant para atualizar estado no tempo
        for i, k in enumerate(ks):
            k_tick = k["tick"]
            if plant_tick is not None and k_tick >= plant_tick:
                bomb_planted_now = True

            a_id = k.get("attacker_steamid")
            v_id = k.get("victim_steamid")
            a_side = k.get("attacker_side")
            v_side = k.get("victim_side")
            is_enemy = enemy_event(k)

            # Probabilidade antes do kill (para o lado atacante, se válido)
            p_before = None
            if is_enemy and a_side in (T, CT) and v_side in (T, CT):
                econ_a = econ_t if a_side == T else econ_ct
                econ_v = econ_ct if a_side == T else econ_t
                p_before = estimate_win_probability(
                    side=a_side,
                    alive_same=len(alive_by_side[a_side]),
                    alive_opp=len(alive_by_side[v_side]),
                    bomb_planted=bomb_planted_now,
                    time_left_ratio=_time_left_ratio(k_tick),
                    econ_same=econ_a,
                    econ_opp=econ_v,
                    map_name=map_name,
                )

            # Verifica se a morte anterior abriu oportunidade de trade para o time da vítima
            if is_enemy and v_id is not None:
                # Aliados vivos da vítima no momento da morte têm oportunidade de trade
                teammates_alive = alive_by_side.get(v_side, set()) - {v_id}
                if teammates_alive:
                    tradeable_deaths.add(v_id)
                    trade_opp_players.update(teammates_alive)
                    pending_trade_windows.append(
                        {"killer": a_id, "victim": v_id, "victim_side": v_side, "tick": k_tick, "resolved": False}
                    )

            # Verifica se este kill é um trade kill (vingança) ou trade denial
            if is_enemy:
                for p in pending_trade_windows:
                    if p["resolved"]:
                        continue
                    if k_tick - p["tick"] > window:
                        continue
                    if p["killer"] == v_id and p["victim_side"] == a_side:
                        traded_victims.add(p["victim"])
                        trade_kill_idx.add(i)
                        p["resolved"] = True
                    elif p["killer"] == a_id and p["victim_side"] == v_side:
                        # O mesmo jogador que matou antes matou novamente dentro da janela (negou o trade)
                        trade_denial_players.add(a_id)

            # Atualiza vivos até end_tick
            if v_id is not None and v_id not in death_time_by_victim:
                death_time_by_victim[v_id] = max(0.0, (k_tick - freeze_t) / tr)

            if k_tick <= end_t:
                for s, other in ((T, CT), (CT, T)):
                    alive_by_side[s].discard(v_id)
                    if len(alive_by_side[s]) == 1 and len(alive_by_side[other]) >= 1:
                        solo = next(iter(alive_by_side[s]))
                        clutch_candidate.setdefault(s, solo)
                        last_alive_set.add(solo)

            # Probabilidade depois do kill -> atribuição do Round Swing estimado
            if is_enemy and p_before is not None and a_side in (T, CT) and v_side in (T, CT):
                econ_a = econ_t if a_side == T else econ_ct
                econ_v = econ_ct if a_side == T else econ_t
                p_after = estimate_win_probability(
                    side=a_side,
                    alive_same=len(alive_by_side[a_side]),
                    alive_opp=len(alive_by_side[v_side]),
                    bomb_planted=bomb_planted_now,
                    time_left_ratio=_time_left_ratio(k_tick),
                    econ_same=econ_a,
                    econ_opp=econ_v,
                    map_name=map_name,
                )
                delta = (p_after - p_before) * 100.0  # em pontos percentuais
                if a_id in roster:
                    # Assistente recebe 20% do crédito quando presente
                    assister = k.get("assister_steamid")
                    if assister in roster and assister != a_id and k.get("assister_side") != v_side:
                        swing_delta[a_id] += delta * 0.80
                        swing_delta[assister] += delta * 0.20
                    else:
                        swing_delta[a_id] += delta
                if v_id in roster:
                    swing_delta[v_id] -= delta

            if collect_round_history and is_enemy:
                round_kills_log.append(
                    {
                        "tick": k_tick,
                        "time_s": round(max(0.0, (k_tick - freeze_t) / tr), 1),
                        "attacker": str(a_id) if a_id is not None else None,
                        "attacker_name": roster.get(a_id, ("?", ""))[0],
                        "victim": str(v_id) if v_id is not None else None,
                        "victim_name": roster.get(v_id, ("?", ""))[0],
                        "weapon": _clean_weapon(k.get("weapon")),
                        "headshot": bool(k.get("headshot")),
                        "is_trade": i in trade_kill_idx,
                        "is_opening": k is opening,
                    }
                )

        # Ranking do tempo de primeiro duelo dentro de cada equipe neste round
        team_duel_times: dict[str, list[tuple[float, Any]]] = {T: [], CT: []}
        for sid, (_, side) in roster.items():
            if sid in first_duel_tick_by_player:
                team_duel_times[side].append((first_duel_tick_by_player[sid], sid))
        duel_rank: dict[Any, int] = {}
        for side in (T, CT):
            sorted_duels = sorted(team_duel_times[side], key=lambda item: item[0])
            for rank_idx, (_, sid) in enumerate(sorted_duels, start=1):
                duel_rank[sid] = rank_idx

        # Dano total do time vencedor para RWS (Round Win Shares)
        win_team_total_dmg = sum(
            min(float(d.get("dmg_health", 0) or 0), float(d.get("health_pre", 100) or 100))
            for d in ds
            if enemy_event(d) and d.get("attacker_side") == winner_side
        )
        planted_and_t_won = winner_side == T and plant_tick is not None
        defused_and_ct_won = winner_side == CT and any(
            str(b.get("event", "")).lower() in {"defuse", "bomb_defused", "defused"} for b in bm
        )
        planter_id = plant_event.get("steamid") if plant_event else None
        defuser_event = next(
            (b for b in bm if str(b.get("event", "")).lower() in {"defuse", "bomb_defused", "defused"}),
            None,
        )
        defuser_id = defuser_event.get("steamid") if defuser_event else None

        # Pre-agrega arremessos / disparos por jogador
        shots_by_player: dict[Any, dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for s in sh:
            sid = s.get("steamid")
            if sid not in roster:
                continue
            w = _clean_weapon(s.get("weapon"))
            gkey = GRENADE_MAP.get(w)
            if gkey:
                shots_by_player[sid][gkey] += 1
            elif w and w not in NON_WEAPON_ATTACKS and not _is_knife(w):
                shots_by_player[sid]["weapon_attacks"] += 1

        # Atualiza acumuladores por jogador no round
        round_duration_s = max(0.0, (end_t - freeze_t) / tr)
        for sid, (name, side) in roster.items():
            player = out.setdefault(sid, {"name": name, "sides": {}})
            player["name"] = name or player["name"]
            a = player["sides"].setdefault(side, _new_bucket())

            mine = [(i, k) for i, k in enumerate(ks) if k.get("attacker_steamid") == sid and enemy_event(k)]
            my_deaths = [k for k in ks if k.get("victim_steamid") == sid]
            assists_list = [
                k for k in ks if k.get("assister_steamid") == sid and k.get("victim_side") != side
            ]
            dmg_dealt = sum(
                min(float(d.get("dmg_health", 0) or 0), float(d.get("health_pre", 100) or 100))
                for d in ds
                if d.get("attacker_steamid") == sid and enemy_event(d)
            )
            dmg_taken = sum(
                min(float(d.get("dmg_health", 0) or 0), float(d.get("health_pre", 100) or 100))
                for d in ds
                if d.get("victim_steamid") == sid and enemy_event(d)
            )

            a["rounds"] += 1
            won_round = winner_side == side
            if won_round:
                a["rounds_won"] += 1
                a["kills_in_wins"] += len(mine)

            a["kills"] += len(mine)
            a["deaths"] += len(my_deaths)
            a["assists"] += len(assists_list)
            a["assisted_kills"] += sum(
                1 for _, k in mine if k.get("assister_steamid") is not None
            )
            a["hs"] += sum(1 for _, k in mine if bool(k.get("headshot")))
            a["damage"] += dmg_dealt
            a["damage_taken"] += dmg_taken

            # RWS (Round Win Shares) — só pontua em rounds vencidos
            if won_round:
                if planted_and_t_won or defused_and_ct_won:
                    obj_bonus = 30.0 if (sid == planter_id or sid == defuser_id) else 0.0
                    dmg_share = (70.0 * dmg_dealt / win_team_total_dmg) if win_team_total_dmg > 0 else 0.0
                    a["rws_sum"] += obj_bonus + dmg_share
                elif win_team_total_dmg > 0:
                    a["rws_sum"] += 100.0 * dmg_dealt / win_team_total_dmg

            # KAST / Rounds with Kill / Multi-kill
            survived = sid not in dead
            was_traded = sid in traded_victims
            a["kast"] += int(bool(mine or assists_list or survived or was_traded))
            a["rounds_with_kill"] += int(len(mine) >= 1)
            a["multi"] += int(len(mine) >= 2)

            # Opening
            if opening:
                if opening.get("attacker_steamid") == sid:
                    a["open_k"] += 1
                    a["open_attempts"] += 1
                elif opening.get("victim_steamid") == sid:
                    a["open_d"] += 1
                    a["open_attempts"] += 1
                    if was_traded:
                        a["open_d_traded"] += 1

            # Trades & Bait
            a["trade_k"] += sum(1 for i, _ in mine if i in trade_kill_idx)
            if sid in trade_opp_players:
                a["trade_opps"] += 1
            if sid in trade_denial_players:
                a["trade_denials"] += 1
            if sid in tradeable_deaths:
                a["tradeable_d"] += 1
            if was_traded:
                a["traded_d"] += 1

            # Bait assists: assistiu e morreu no mesmo round
            if assists_list and my_deaths:
                a["bait_assists"] += len(assists_list)
            # Bait kills: kill em inimigo que já causou dano em um aliado antes
            for _, k in mine:
                vic = k.get("victim_steamid")
                k_tick = k["tick"]
                if vic is not None:
                    # Perfect kill: matou sem sofrer dano deste inimigo neste round
                    if dmg_by_pair.get((vic, sid), 0.0) <= 0.0:
                        a["perfect_kills"] += 1
                    # Bait kill: inimigo morreu tendo atingido algum aliado antes
                    hit_teammate = any(
                        p_k["attacker_steamid"] == vic and p_k["victim_side"] == side and p_k["tick"] < k_tick
                        for p_k in ks
                    )
                    if hit_teammate:
                        a["bait_kills"] += 1

            # Closing & tempo vivo
            if clutch_candidate.get(side) == sid:
                a["clutch_attempts"] += 1
                if won_round:
                    a["clutches"] += 1
            if sid in last_alive_set:
                a["last_alive_rounds"] += 1
            if plant_tick is not None:
                a["post_plant_rounds"] += 1
                death_tick_approx = (death_time_by_victim[sid] * tr + freeze_t) if sid in death_time_by_victim else None
                if death_tick_approx is None or death_tick_approx >= plant_tick:
                    a["alive_post_plant"] += 1
            a["time_alive_s"] += death_time_by_victim.get(sid, round_duration_s)

            if sid in first_duel_tick_by_player:
                a["first_duel_times"].append(max(0.0, (first_duel_tick_by_player[sid] - freeze_t) / tr))
            if sid in duel_rank:
                a["first_duel_ranks"].append(duel_rank[sid])

            # Sniping
            for _, k in mine:
                w = _clean_weapon(k.get("weapon"))
                if _is_sniper(w):
                    a["sniper_kills"] += 1
                if w == "awp":
                    a["awp_kills"] += 1

            if has_loadouts_dataset:
                a["has_loadout_data"] = True
                lo = loadouts.get((rn, sid), {})
                primary = _clean_weapon(lo.get("primary_weapon"))
                if _is_sniper(primary):
                    a["sniper_rounds"] += 1
                if primary == "awp":
                    a["awp_rounds"] += 1

            # Shots / Utility
            if has_shots_dataset:
                a["has_shots_data"] = True
                ps = shots_by_player.get(sid, {})
                a["weapon_attacks"] += ps.get("weapon_attacks", 0)
                a["smoke"] += ps.get("smoke", 0)
                a["flash"] += ps.get("flash", 0)
                a["molotov"] += ps.get("molotov", 0)
                a["he"] += ps.get("he", 0)

            # Round Swing estimado
            a["swing_sum"] += swing_delta.get(sid, 0.0)

        if collect_round_history:
            round_history.append(
                {
                    "round_num": rn,
                    "winner_side": winner_side,
                    "reason": r.get("reason"),
                    "bomb_planted": plant_tick is not None,
                    "duration_s": round(round_duration_s, 1),
                    "econ_t": econ_t,
                    "econ_ct": econ_ct,
                    "buy_type_t": economy.get((rn, T), {}).get("buy_type"),
                    "buy_type_ct": economy.get((rn, CT), {}).get("buy_type"),
                    "initial_t": initial_counts[T],
                    "initial_ct": initial_counts[CT],
                    "kills": round_kills_log,
                }
            )

    if collect_round_history:
        return {"players": out, "rounds": round_history}
    return out


def merge_buckets(buckets: list[dict[str, Any]]) -> dict[str, Any]:
    merged = _new_bucket()
    for b in buckets:
        for key, value in b.items():
            if isinstance(value, list):
                merged[key].extend(value)
            elif isinstance(value, bool):
                merged[key] = merged[key] or value
            else:
                merged[key] += value
    return merged


def summarize(a: dict[str, Any]) -> dict[str, Any]:
    """Gera o resumo plano (compatível com testes/UI legados)."""
    n, k, d = a["rounds"], a["kills"], a["deaths"]
    return {
        "Rounds": n,
        "K": k,
        "D": d,
        "A": a["assists"],
        "K/D": _div(k, d),
        "ADR": _div(a["damage"], n),
        "KPR": _div(k, n),
        "DPR": _div(d, n),
        "KAST %": _div(a["kast"], n, 100),
        "HS %": _div(a["hs"], k, 100),
        "Multi-kill %": _div(a["multi"], n, 100),
        "Opening kills": a["open_k"],
        "Opening deaths": a["open_d"],
        "Trade kills": a["trade_k"],
        "Mortes trocadas %": _div(a["traded_d"], d, 100),
        "Clutches": a["clutches"],
        "Smokes/round": _div(a["smoke"], n) if a["has_shots_data"] else None,
        "Flashes/round": _div(a["flash"], n) if a["has_shots_data"] else None,
        "Molotovs/round": _div(a["molotov"], n) if a["has_shots_data"] else None,
        "HE/round": _div(a["he"], n) if a["has_shots_data"] else None,
    }


def build_profile(a: dict[str, Any], *, rating_t: float | None = None, rating_ct: float | None = None) -> dict[str, Any]:
    """Constrói o perfil completo de um lado (ou total) com resumo e 7 categorias."""
    n = a["rounds"]
    k = a["kills"]
    d = a["deaths"]
    wins = a["rounds_won"]

    kpr = _div(k, n)
    dpr = _div(d, n)
    apr = _div(a["assists"], n)
    adr = _div(a["damage"], n)
    kd = _div(k, d)
    hs_pct = _div(a["hs"], k, 100)
    kast_pct = _div(a["kast"], n, 100)
    multi_pct = _div(a["multi"], n, 100)
    swing_avg = _div(a["swing_sum"], n) or 0.0
    opening_diff_pr = ((a["open_k"] - a["open_d"]) / n) if n else 0.0
    clutches_pr = (a["clutches"] / n) if n else 0.0

    rating_est = estimate_rating(
        rounds=n,
        kpr=kpr,
        dpr=dpr,
        adr=adr,
        kast_pct=kast_pct,
        multi_kill_pct=multi_pct,
        apr=apr,
        opening_diff_per_round=opening_diff_pr,
        clutches_per_round=clutches_pr,
        round_swing_avg=swing_avg,
    )

    # Firepower
    kills_per_win = _div(a["kills_in_wins"], wins)
    rws = _div(a["rws_sum"], n)
    perfect_kpr = _div(a["perfect_kills"], n)
    trade_denials_pr = _div(a["trade_denials"], n)
    rounds_with_kill_pct = _div(a["rounds_with_kill"], n, 100)
    net_kills_24 = _div(k - d, n, 24)
    net_dmg_pr = _div(a["damage"] - a["damage_taken"], n)

    # Entrying
    tradeable_d_pr = _div(a["tradeable_d"], n)
    deaths_traded_pct = _div(a["traded_d"], d, 100)
    bait_assists_pr = _div(a["bait_assists"], n)
    open_d_traded_pct = _div(a["open_d_traded"], a["open_d"], 100)

    # Trading
    trade_opps_pr = _div(a["trade_opps"], n)
    trade_kills_pct = _div(a["trade_k"], k, 100)
    bait_kills_pct = _div(a["bait_kills"], k, 100)
    assisted_kills_pct = _div(a["assisted_kills"], k, 100)

    # Opening
    open_attempts_pct = _div(a["open_attempts"], n, 100)
    first_duel_rank = (
        round(sum(a["first_duel_ranks"]) / len(a["first_duel_ranks"]), 2)
        if a["first_duel_ranks"]
        else None
    )
    first_duel_time = (
        round(sum(a["first_duel_times"]) / len(a["first_duel_times"]), 1)
        if a["first_duel_times"]
        else None
    )
    weapon_attacks_pr = _div(a["weapon_attacks"], n) if a["has_shots_data"] else None

    # Closing
    time_alive_pr = _div(a["time_alive_s"], n, digits=1)
    alive_post_plant_pct = _div(a["alive_post_plant"], a["post_plant_rounds"], 100)
    last_alive_pct = _div(a["last_alive_rounds"], n, 100)
    clutches_24 = _div(a["clutches"], n, 24)

    # Sniping
    rounds_with_sniper_pct = _div(a["sniper_rounds"], n, 100) if a["has_loadout_data"] else None
    sniper_kills_pct = _div(a["sniper_kills"], k, 100)
    rounds_with_awp_pct = _div(a["awp_rounds"], n, 100) if a["has_loadout_data"] else None
    awp_kills_pct = _div(a["awp_kills"], k, 100)

    # Utility
    smokes_pr = _div(a["smoke"], n) if a["has_shots_data"] else None
    flashes_pr = _div(a["flash"], n) if a["has_shots_data"] else None
    molotovs_pr = _div(a["molotov"], n) if a["has_shots_data"] else None
    he_pr = _div(a["he"], n) if a["has_shots_data"] else None

    # Notas de categoria (0 a 100) — metodologia documentada em FORMULAS.md
    fp_score = score_category([
        (score_linear(kills_per_win, 0.3, 1.8), 0.20),
        (score_linear(rws, 2.0, 22.0), 0.20),
        (score_linear(perfect_kpr, 0.05, 0.75), 0.10),
        (score_linear(trade_denials_pr, 0.0, 0.25), 0.10),
        (score_linear(rounds_with_kill_pct, 25.0, 70.0), 0.15),
        (score_linear(multi_pct, 5.0, 35.0), 0.10),
        (score_linear(net_kills_24, -10.0, 12.0), 0.075),
        (score_linear(net_dmg_pr, -35.0, 35.0), 0.075),
    ])
    ent_score = score_category([
        (score_linear(tradeable_d_pr, 0.1, 0.7), 0.20),
        (score_linear(deaths_traded_pct, 0.0, 50.0), 0.35),
        (score_linear(bait_assists_pr, 0.0, 0.25), 0.15),
        (score_linear(open_d_traded_pct, 0.0, 55.0), 0.30),
    ])
    trd_score = score_category([
        (score_linear(trade_opps_pr, 0.2, 1.4), 0.15),
        (score_linear(trade_kills_pct, 0.0, 40.0), 0.45),
        (score_linear(bait_kills_pct, 0.0, 35.0), 0.20),
        (score_linear(assisted_kills_pct, 0.0, 45.0), 0.20),
    ])
    opn_score = score_category([
        (score_linear(open_attempts_pct, 5.0, 40.0), 0.35),
        (score_linear(first_duel_rank, 1.0, 5.0, invert=True), 0.30),
        (score_linear(first_duel_time, 12.0, 55.0, invert=True), 0.20),
        (score_linear(weapon_attacks_pr, 3.0, 25.0), 0.15),
    ])
    cls_score = score_category([
        (score_linear(time_alive_pr, 25.0, 85.0), 0.20),
        (score_linear(alive_post_plant_pct, 10.0, 75.0), 0.25),
        (score_linear(last_alive_pct, 5.0, 35.0), 0.15),
        (score_linear(clutches_24, 0.0, 3.0), 0.40),
    ])
    snp_score = score_category([
        (score_linear(rounds_with_sniper_pct, 0.0, 65.0), 0.30),
        (score_linear(sniper_kills_pct, 0.0, 70.0), 0.25),
        (score_linear(rounds_with_awp_pct, 0.0, 55.0), 0.25),
        (score_linear(awp_kills_pct, 0.0, 60.0), 0.20),
    ])
    utl_score = score_category([
        (score_linear(smokes_pr, 0.0, 1.0), 0.30),
        (score_linear(flashes_pr, 0.0, 1.5), 0.30),
        (score_linear(molotovs_pr, 0.0, 0.9), 0.25),
        (score_linear(he_pr, 0.0, 0.8), 0.15),
    ])

    summary = {
        "rounds": n,
        "rounds_won": wins,
        "kills": k,
        "deaths": d,
        "assists": a["assists"],
        "kd": kd,
        "kpr": kpr,
        "dpr": dpr,
        "adr": adr,
        "kast_pct": kast_pct,
        "hs_pct": hs_pct,
        "multi_kill_pct": multi_pct,
        "opening_kills": a["open_k"],
        "opening_deaths": a["open_d"],
        "trade_kills": a["trade_k"],
        "deaths_traded_pct": deaths_traded_pct,
        "clutches": a["clutches"],
        "rating_est": rating_est,
        "rating_t": rating_t,
        "rating_ct": rating_ct,
        "round_swing_est": _div(a["swing_sum"], n),
    }

    categories = [
        {
            "id": "firepower",
            "title": "Firepower",
            "score": fp_score,
            "metrics": [
                {"key": "kills_per_win", "label": "Kills per Round Win", "value": kills_per_win, "bar": score_linear(kills_per_win, 0.3, 1.8), "kind": "calculada"},
                {"key": "rws", "label": "Round Win Shares", "value": rws, "suffix": "", "bar": score_linear(rws, 2.0, 22.0), "kind": "estimada"},
                {"key": "perfect_kpr", "label": "Perfect Kills per Round", "value": perfect_kpr, "bar": score_linear(perfect_kpr, 0.05, 0.75), "kind": "calculada"},
                {"key": "trade_denials_pr", "label": "Trade Denials per Round", "value": trade_denials_pr, "bar": score_linear(trade_denials_pr, 0.0, 0.25), "kind": "calculada"},
                {"key": "rounds_with_kill_pct", "label": "Rounds with a Kill", "value": rounds_with_kill_pct, "suffix": "%", "bar": score_linear(rounds_with_kill_pct, 25.0, 70.0), "kind": "direta"},
                {"key": "rounds_with_multi_pct", "label": "Rounds with a Multi-Kill", "value": multi_pct, "suffix": "%", "bar": score_linear(multi_pct, 5.0, 35.0), "kind": "direta"},
                {"key": "net_kills_24", "label": "Net Kills per 24 Rounds", "value": net_kills_24, "bar": score_linear(net_kills_24, -10.0, 12.0), "kind": "calculada"},
                {"key": "net_dmg_pr", "label": "Net Damage per Round", "value": net_dmg_pr, "bar": score_linear(net_dmg_pr, -35.0, 35.0), "kind": "calculada"},
            ],
        },
        {
            "id": "entrying",
            "title": "Entrying",
            "score": ent_score,
            "metrics": [
                {"key": "tradeable_d_pr", "label": "Tradeable Deaths per Round", "value": tradeable_d_pr, "bar": score_linear(tradeable_d_pr, 0.1, 0.7), "kind": "calculada"},
                {"key": "deaths_traded_pct", "label": "Deaths Traded %", "value": deaths_traded_pct, "suffix": "%", "bar": score_linear(deaths_traded_pct, 0.0, 50.0), "kind": "calculada"},
                {"key": "bait_assists_pr", "label": "Bait Assists per Round", "value": bait_assists_pr, "bar": score_linear(bait_assists_pr, 0.0, 0.25), "kind": "estimada"},
                {"key": "open_d_traded_pct", "label": "Opening Deaths Traded %", "value": open_d_traded_pct, "suffix": "%", "bar": score_linear(open_d_traded_pct, 0.0, 55.0), "kind": "calculada"},
            ],
        },
        {
            "id": "trading",
            "title": "Trading",
            "score": trd_score,
            "metrics": [
                {"key": "trade_opps_pr", "label": "Trade Opportunities per Round", "value": trade_opps_pr, "bar": score_linear(trade_opps_pr, 0.2, 1.4), "kind": "calculada"},
                {"key": "trade_kills_pct", "label": "Trade Kills %", "value": trade_kills_pct, "suffix": "%", "bar": score_linear(trade_kills_pct, 0.0, 40.0), "kind": "calculada"},
                {"key": "bait_kills_pct", "label": "Bait Kills %", "value": bait_kills_pct, "suffix": "%", "bar": score_linear(bait_kills_pct, 0.0, 35.0), "kind": "estimada"},
                {"key": "assisted_kills_pct", "label": "Assisted Kills %", "value": assisted_kills_pct, "suffix": "%", "bar": score_linear(assisted_kills_pct, 0.0, 45.0), "kind": "direta"},
            ],
        },
        {
            "id": "opening",
            "title": "Opening",
            "score": opn_score,
            "metrics": [
                {"key": "open_attempts_pct", "label": "Opening Attempts", "value": open_attempts_pct, "suffix": "%", "bar": score_linear(open_attempts_pct, 5.0, 40.0), "kind": "calculada"},
                {"key": "first_duel_rank", "label": "First Duel Rank in Team", "value": first_duel_rank, "bar": score_linear(first_duel_rank, 1.0, 5.0, invert=True), "kind": "calculada"},
                {"key": "first_duel_time", "label": "First Duel Time", "value": first_duel_time, "suffix": "s", "bar": score_linear(first_duel_time, 12.0, 55.0, invert=True), "kind": "calculada"},
                {"key": "weapon_attacks_pr", "label": "Weapon Attacks per Round", "value": weapon_attacks_pr, "bar": score_linear(weapon_attacks_pr, 3.0, 25.0), "kind": "direta"},
            ],
        },
        {
            "id": "closing",
            "title": "Closing",
            "score": cls_score,
            "metrics": [
                {"key": "time_alive_pr", "label": "Time Alive per Round", "value": time_alive_pr, "suffix": "s", "bar": score_linear(time_alive_pr, 25.0, 85.0), "kind": "calculada"},
                {"key": "alive_post_plant_pct", "label": "Alive for Post-Plant %", "value": alive_post_plant_pct, "suffix": "%", "bar": score_linear(alive_post_plant_pct, 10.0, 75.0), "kind": "calculada"},
                {"key": "last_alive_pct", "label": "Last Alive %", "value": last_alive_pct, "suffix": "%", "bar": score_linear(last_alive_pct, 5.0, 35.0), "kind": "calculada"},
                {"key": "clutches_24", "label": "Clutches per 24 Rounds", "value": clutches_24, "bar": score_linear(clutches_24, 0.0, 3.0), "kind": "calculada"},
            ],
        },
        {
            "id": "sniping",
            "title": "Sniping",
            "score": snp_score,
            "metrics": [
                {"key": "rounds_with_sniper_pct", "label": "Rounds with a Sniper", "value": rounds_with_sniper_pct, "suffix": "%", "bar": score_linear(rounds_with_sniper_pct, 0.0, 65.0), "kind": "direta"},
                {"key": "sniper_kills_pct", "label": "Sniper Kills %", "value": sniper_kills_pct, "suffix": "%", "bar": score_linear(sniper_kills_pct, 0.0, 70.0), "kind": "direta"},
                {"key": "rounds_with_awp_pct", "label": "Rounds with an AWP", "value": rounds_with_awp_pct, "suffix": "%", "bar": score_linear(rounds_with_awp_pct, 0.0, 55.0), "kind": "direta"},
                {"key": "awp_kills_pct", "label": "AWP Kills %", "value": awp_kills_pct, "suffix": "%", "bar": score_linear(awp_kills_pct, 0.0, 60.0), "kind": "direta"},
            ],
        },
        {
            "id": "utility",
            "title": "Utility",
            "score": utl_score,
            "metrics": [
                {"key": "smokes_pr", "label": "Smokes Thrown per Round", "value": smokes_pr, "bar": score_linear(smokes_pr, 0.0, 1.0), "kind": "direta"},
                {"key": "flashes_pr", "label": "Flashbangs Thrown per Round", "value": flashes_pr, "bar": score_linear(flashes_pr, 0.0, 1.5), "kind": "direta"},
                {"key": "molotovs_pr", "label": "Molotovs Thrown per Round", "value": molotovs_pr, "bar": score_linear(molotovs_pr, 0.0, 0.9), "kind": "direta"},
                {"key": "he_pr", "label": "HE Grenades Thrown per Round", "value": he_pr, "bar": score_linear(he_pr, 0.0, 0.8), "kind": "direta"},
            ],
        },
    ]

    return {
        "summary": summary,
        "totals": {k: v for k, v in a.items() if isinstance(v, (int, float))},
        "categories": categories,
        "legacy": summarize(a),
    }


def compute_round_context_metrics(rounds: list[dict[str, Any]], steamid: str) -> dict[str, Any]:
    """Calcula métricas contextuais (pistol rounds, eco e save rate) retornando None quando indisponível."""
    pistol_played = pistol_won = 0
    lost_rounds = saved_rounds = 0
    eco_played = eco_won = 0
    has_economy = False

    for r in rounds:
        rn = int(r.get("round") or 0)
        winner = str(r.get("winner") or "").strip().lower()
        my_side = str(r.get("player_side") or "").strip().lower()
        survived = r.get("survived")
        econ = r.get("economy")

        won = bool(winner and my_side and (
            (winner in ("ct", "counter-terrorist") and my_side in ("ct", "counter-terrorist"))
            or (winner in ("t", "terrorist") and my_side in ("t", "terrorist"))
        ))

        if rn in (1, 13):
            pistol_played += 1
            if won:
                pistol_won += 1

        if survived is not None and not won:
            lost_rounds += 1
            if survived:
                saved_rounds += 1

        if econ is not None:
            has_economy = True
            if str(econ).lower() in ("eco", "full_eco", "save"):
                eco_played += 1
                if won:
                    eco_won += 1

    return {
        "pistol_rounds": pistol_played,
        "pistol_win_rate": round((pistol_won / pistol_played) * 100.0, 1) if pistol_played else None,
        "save_rate": round((saved_rounds / lost_rounds) * 100.0, 1) if lost_rounds else None,
        "eco_rounds": eco_played if has_economy else None,
        "eco_win_rate": round((eco_won / eco_played) * 100.0, 1) if (has_economy and eco_played) else None,
    }
