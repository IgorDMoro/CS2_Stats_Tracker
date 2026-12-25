"""Modelo próprio de Rating estimado e Round Swing estimado.

IMPORTANTE: Estas métricas NÃO são fórmulas oficiais da HLTV.
São estimativas próprias, transparentes e modulares, inspiradas conceitualmente
no impacto por round, dano, sobrevivência, trocas e probabilidade de vitória.
"""

from __future__ import annotations

import math

T = "terrorist"
CT = "counter-terrorist"

# Ajuste leve de probabilidade base por lado antes do plant (viés histórico de mapa).
MAP_CT_BIAS: dict[str, float] = {
    "de_nuke": 0.06,
    "de_overpass": 0.04,
    "de_ancient": 0.03,
    "de_inferno": 0.02,
    "de_vertigo": 0.02,
    "de_mirage": 0.02,
    "de_dust2": 0.00,
    "de_anubis": -0.02,
    "de_train": 0.05,
}


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _sigmoid(x: float) -> float:
    x = clamp(x, -12.0, 12.0)
    return 1.0 / (1.0 + math.exp(-x))


def estimate_win_probability(
    *,
    side: str,
    alive_same: int,
    alive_opp: int,
    bomb_planted: bool = False,
    time_left_ratio: float | None = None,
    econ_same: float | None = None,
    econ_opp: float | None = None,
    map_name: str | None = None,
) -> float:
    """Heurística de probabilidade de vitória do round (0.01 a 0.99).

    Fatores considerados (conforme disponíveis):
    - Diferença de jogadores vivos (fator dominante).
    - Lado (T ou CT) e viés leve do mapa.
    - Estado da bomba plantada (favorece fortemente o T e aumenta com tempo curto).
    - Razão econômica / equipamento (quando disponível).
    - Tempo restante no round (quando disponível).
    """
    if alive_same <= 0 and alive_opp > 0:
        return 0.01
    if alive_opp <= 0 and alive_same > 0:
        return 0.99
    if alive_same <= 0 and alive_opp <= 0:
        return 0.50

    # Vantagem numérica: cada jogador vivo extra pesa significativamente.
    man_diff = alive_same - alive_opp
    logit = 1.08 * man_diff

    # Ajuste por razão relativa em situações de clutch (ex.: 1v2 vs 4v5).
    total_alive = max(1, alive_same + alive_opp)
    ratio_term = (alive_same / total_alive) - 0.5
    logit += 0.95 * ratio_term

    # Viés de lado / mapa antes do plant.
    ct_bias = MAP_CT_BIAS.get((map_name or "").lower(), 0.02)
    if not bomb_planted:
        logit += (ct_bias * 2.2) if side == CT else (-ct_bias * 2.2)
    else:
        # Bomba plantada favorece T; quanto menos tempo restante, maior o viés.
        urgency = 0.25 if time_left_ratio is None else clamp(1.0 - time_left_ratio, 0.0, 1.0)
        plant_bonus = 0.65 + 0.55 * urgency
        logit += plant_bonus if side == T else -plant_bonus

    # Economia / equipamento (peso moderado para não distorcer anti-ecos).
    if econ_same is not None and econ_opp is not None and (econ_same + econ_opp) > 0:
        econ_norm = (econ_same - econ_opp) / max(5000.0, econ_same + econ_opp)
        logit += clamp(econ_norm * 1.4, -0.75, 0.75)

    # Tempo restante sem plant favorece levemente CT.
    if not bomb_planted and time_left_ratio is not None:
        late_pressure = clamp(0.4 - time_left_ratio, 0.0, 0.4) * 0.9
        logit += late_pressure if side == CT else -late_pressure

    return clamp(_sigmoid(logit), 0.01, 0.99)


def estimate_rating(
    *,
    rounds: int,
    kpr: float | None,
    dpr: float | None,
    adr: float | None,
    kast_pct: float | None,
    multi_kill_pct: float | None,
    apr: float | None = None,
    opening_diff_per_round: float = 0.0,
    clutches_per_round: float = 0.0,
    round_swing_avg: float = 0.0,
) -> float | None:
    """Calcula o Rating estimado próprio (média esperada ~ 1.00).

    Pesos:
    - KPR (kills por round): 0.44
    - Sobrevivência (1 - DPR): 0.20
    - KAST%: 0.16
    - ADR (dano por round): 0.14
    - Impacto (multi-kills, assistências, opening diff, clutches): 0.06
    - Ajuste fino de Round Swing estimado: 0.45 * round_swing_avg (%)
    """
    if rounds <= 0 or kpr is None or dpr is None:
        return None

    kast = (kast_pct if kast_pct is not None else 70.0) / 100.0
    adr_v = adr if adr is not None else 72.0
    mk = (multi_kill_pct if multi_kill_pct is not None else 17.0) / 100.0
    apr_v = apr if apr is not None else 0.18

    # Cada componente é normalizado ao redor da média de uma partida competitiva (1.00).
    c_kill = kpr / 0.68
    c_surv = (1.0 - clamp(dpr, 0.0, 1.35)) / 0.32
    c_kast = kast / 0.70
    c_adr = adr_v / 72.0
    c_impact = (
        0.55 * (mk / 0.17)
        + 0.25 * (apr_v / 0.18)
        + 0.20 * clamp(1.0 + opening_diff_per_round * 4.5 + clutches_per_round * 6.0, 0.2, 2.5)
    )

    raw = (
        0.44 * c_kill
        + 0.20 * c_surv
        + 0.16 * c_kast
        + 0.14 * c_adr
        + 0.06 * c_impact
        + 0.015 * round_swing_avg
    )
    return round(clamp(raw, 0.05, 3.00), 2)


def score_linear(value: float | None, low: float, high: float, invert: bool = False) -> int | None:
    """Converte uma métrica em nota de 0 a 100 usando faixa de referência linear."""
    if value is None:
        return None
    if high == low:
        return 50
    ratio = (value - low) / (high - low)
    if invert:
        ratio = 1.0 - ratio
    return int(round(clamp(ratio, 0.0, 1.0) * 100))


def score_category(items: list[tuple[int | None, float]]) -> int | None:
    """Média ponderada de sub-scores (ignora valores None/N/D)."""
    weighted_sum = 0.0
    weight_total = 0.0
    for val, weight in items:
        if val is None or weight <= 0:
            continue
        weighted_sum += val * weight
        weight_total += weight
    if weight_total <= 0:
        return None
    return int(round(clamp(weighted_sum / weight_total, 0.0, 100.0)))
