"""Camada de Player Intelligence (AI Coach), Benchmark Competitivo e Estatísticas de Evolução."""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, Query

from db import get_raw_settings
from history import list_matches
from review import _aggregate_stats, _aggregate_utility_from_replays, _build_weaknesses

router = APIRouter()

VALID_WINDOWS = (5, 10, 20, 50)

# Referências documentadas (não são dados em tempo real de APIs externas).
BENCHMARKS: dict[str, dict[str, Any]] = {
    "premier_avg": {
        "label": "Premier / Competitivo (Média)",
        "context": "Premier / Matchmaking competitivo",
        "source": "Modelo interno de referência (ver FORMULAS.md)",
        "methodology": "Faixas lineares calibradas para atuação mediana competitiva (~1.00 Rating est.).",
        "metrics": {
            "rating_est": 1.00,
            "adr": 72.0,
            "kast": 70.0,
            "kd": 1.00,
            "hs": 42.0,
            "open_death_rate": 11.0,
        },
    },
    "premier_high": {
        "label": "Premier / Competitivo (Alto nível)",
        "context": "Premier alto / ELO elevado",
        "source": "Modelo interno de referência (ver FORMULAS.md)",
        "methodology": "Referência para jogadores consistentes acima da média do servidor.",
        "metrics": {
            "rating_est": 1.15,
            "adr": 85.0,
            "kast": 75.0,
            "kd": 1.20,
            "hs": 48.0,
            "open_death_rate": 9.0,
        },
    },
    "pro_reference": {
        "label": "Cenário Profissional (Contexto)",
        "context": "Tiers profissionais (não comparável diretamente ao Premier)",
        "source": "Referência conceitual inspirada em médias públicas de eventos LAN/Tier 1",
        "methodology": "Exibido apenas como referência contextual; o nível de adversário e coordenação difere substancialmente.",
        "metrics": {
            "rating_est": 1.06,
            "adr": 74.0,
            "kast": 72.0,
            "kd": 1.02,
            "hs": 46.0,
            "open_death_rate": 10.0,
        },
    },
}


def _series_stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"mean": None, "median": None, "stdev": None, "min": None, "max": None, "count": 0}
    mean = statistics.fmean(values)
    median = statistics.median(values)
    stdev = statistics.pstdev(values) if len(values) >= 2 else 0.0
    return {
        "mean": round(mean, 2),
        "median": round(median, 2),
        "stdev": round(stdev, 2),
        "min": round(min(values), 2),
        "max": round(max(values), 2),
        "count": len(values),
    }


def compute_evolution_stats(matches: list[dict[str, Any]], window: int = 20) -> dict[str, Any]:
    """Calcula média, mediana, variação, consistência e outliers para uma janela."""
    subset = matches[:window]
    metrics_keys = ("rating_est", "adr", "kast", "kd")
    series: dict[str, list[tuple[str, float]]] = {k: [] for k in metrics_keys}

    for m in subset:
        mid = str(m.get("id") or "")
        s = ((m.get("stats") or {}).get("all") or {}).get("summary") or {}
        t = ((m.get("stats") or {}).get("all") or {}).get("totals") or {}
        rounds = int(t.get("rounds") or s.get("rounds") or 0)
        if s.get("rating_est") is not None:
            series["rating_est"].append((mid, float(s["rating_est"])))
        if s.get("adr") is not None:
            series["adr"].append((mid, float(s["adr"])))
        if rounds > 0 and t.get("kast") is not None:
            series["kast"].append((mid, (float(t["kast"]) / rounds) * 100.0))
        elif s.get("kast") is not None:
            series["kast"].append((mid, float(s["kast"])))
        if s.get("kd") is not None:
            series["kd"].append((mid, float(s["kd"])))

    stats_out = {k: _series_stats([v for _, v in pairs]) for k, pairs in series.items()}

    # Consistência baseada no coeficiente de variação do rating estimado (0..100).
    consistency_score = None
    rating_info = stats_out["rating_est"]
    if rating_info["count"] >= 3 and rating_info["mean"] and rating_info["stdev"] is not None:
        cv = rating_info["stdev"] / max(0.01, rating_info["mean"])
        consistency_score = round(max(0.0, min(100.0, 100.0 * (1.0 - min(1.0, cv / 0.45)))), 1)

    # Outliers: partidas com rating > 1.5 desvios padrão da média.
    outliers: list[dict[str, Any]] = []
    if rating_info["count"] >= 4 and rating_info["mean"] is not None and rating_info["stdev"]:
        mu = rating_info["mean"]
        sd = rating_info["stdev"]
        by_id = {str(m.get("id") or ""): m for m in subset}
        for mid, val in series["rating_est"]:
            z = (val - mu) / sd
            if abs(z) >= 1.5:
                m = by_id.get(mid, {})
                outliers.append({
                    "match_id": mid,
                    "map": m.get("map") or "",
                    "rating_est": round(val, 2),
                    "z_score": round(z, 2),
                    "kind": "above" if z > 0 else "below",
                })

    # Comparação recente (últimas 5) vs histórico completo.
    recent_agg = _aggregate_stats(matches[:5], "all")
    all_agg = _aggregate_stats(matches, "all")
    recent_vs_all: dict[str, float | None] = {}
    for k in metrics_keys:
        if recent_agg and all_agg and recent_agg.get(k) is not None and all_agg.get(k) is not None:
            recent_vs_all[k] = round(float(recent_agg[k]) - float(all_agg[k]), 2)
        else:
            recent_vs_all[k] = None

    return {
        "window": window,
        "matches_in_window": len(subset),
        "total_matches": len(matches),
        "metrics": stats_out,
        "consistency_score": consistency_score,
        "outliers": outliers,
        "recent_5_vs_all": recent_vs_all,
    }


def _map_breakdown(matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in matches:
        by_map[m.get("map") or "desconhecido"].append(m)
    out = []
    for map_name, items in sorted(by_map.items()):
        agg_all = _aggregate_stats(items, "all")
        agg_t = _aggregate_stats(items, "T")
        agg_ct = _aggregate_stats(items, "CT")
        out.append({
            "map": map_name,
            "matches": len(items),
            "all": agg_all,
            "sides": {"T": agg_t, "CT": agg_ct},
        })
    out.sort(key=lambda x: (-x["matches"], x["map"]))
    return out


def build_coach_report(matches: list[dict[str, Any]], steamid: str, min_matches: int = 5) -> dict[str, Any]:
    """Consolida diagnóstico explicável fundamentado apenas nos dados reais."""
    n = len(matches)
    if n == 0:
        return {
            "steamid": steamid,
            "matches_analyzed": 0,
            "min_matches": min_matches,
            "has_enough_data": False,
            "summary": "Nenhuma partida encontrada para este SteamID64.",
            "strengths": [],
            "weaknesses": [],
            "map_trends": [],
            "recommendations": [],
            "evidence_match_ids": [],
            "disclaimer": "Diagnóstico gerado apenas a partir de métricas reais das demos importadas.",
        }

    agg_all = _aggregate_stats(matches, "all")
    agg_t = _aggregate_stats(matches, "T")
    agg_ct = _aggregate_stats(matches, "CT")
    util = _aggregate_utility_from_replays(steamid)
    weaknesses, suggested_goals = _build_weaknesses(agg_all, agg_t, agg_ct, util, min_matches)
    evo = compute_evolution_stats(matches, window=min(20, max(5, n)))
    maps = _map_breakdown(matches)

    strengths: list[dict[str, str]] = []
    if agg_all:
        if agg_all.get("rating_est") is not None and agg_all["rating_est"] >= 1.10:
            strengths.append({
                "title": "Rating estimado acima da média",
                "evidence": f"Rating médio ponderado de {agg_all['rating_est']} em {n} partidas.",
            })
        if agg_all.get("adr") is not None and agg_all["adr"] >= 80:
            strengths.append({
                "title": "Alto impacto em dano (ADR)",
                "evidence": f"ADR médio de {agg_all['adr']} em {agg_all['rounds']} rounds.",
            })
        if agg_all.get("kast") is not None and agg_all["kast"] >= 73:
            strengths.append({
                "title": "Boa consistência de round (KAST)",
                "evidence": f"KAST médio de {agg_all['kast']}% em {n} partidas.",
            })

    recommendations: list[str] = []
    for w in weaknesses:
        if w.get("suggestion"):
            recommendations.append(w["suggestion"])
    if n < min_matches:
        recommendations.append(
            f"Importe pelo menos {min_matches - n} partida(s) adicional(is) para habilitar diagnósticos completos com amostra confiável."
        )

    evidence_ids = [str(m.get("id") or "") for m in matches[:10] if m.get("id")]
    return {
        "steamid": steamid,
        "matches_analyzed": n,
        "min_matches": min_matches,
        "has_enough_data": n >= min_matches,
        "totals": agg_all,
        "sides": {"T": agg_t, "CT": agg_ct},
        "evolution": evo,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "suggested_goals": suggested_goals,
        "map_trends": maps,
        "recommendations": recommendations,
        "evidence_match_ids": evidence_ids,
        "disclaimer": (
            "As conclusões abaixo descrevem padrões estatísticos observados nas demos analisadas "
            "e não afirmam causalidade absoluta. Verifique o contexto de cada round no replay 2D."
        ),
    }


@router.get("/api/evolution/stats")
def api_evolution_stats(
    steamid: str = Query(default=""),
    window: int = Query(default=20, ge=5, le=50),
):
    sid = (steamid or get_raw_settings().get("steam_id64") or "").strip()
    if not sid:
        return {"steamid": "", "window": window, "matches_in_window": 0, "metrics": {}, "consistency_score": None, "outliers": []}
    matches = list_matches(sid)
    return {"steamid": sid, **compute_evolution_stats(matches, window=window)}


@router.get("/api/coach")
def api_coach(
    steamid: str = Query(default=""),
    min_matches: int = Query(default=5, ge=1, le=50),
):
    sid = (steamid or get_raw_settings().get("steam_id64") or "").strip()
    if not sid:
        return build_coach_report([], "", min_matches)
    matches = list_matches(sid)
    return build_coach_report(matches, sid, min_matches=min_matches)


@router.get("/api/benchmark")
def api_benchmark(
    profile: str = Query(default="premier_avg"),
    steamid: str = Query(default=""),
):
    bench = BENCHMARKS.get(profile) or BENCHMARKS["premier_avg"]
    sid = (steamid or get_raw_settings().get("steam_id64") or "").strip()
    matches = list_matches(sid) if sid else []
    agg = _aggregate_stats(matches, "all") if matches else None

    comparison: dict[str, dict[str, Any]] = {}
    for metric, ref_val in bench["metrics"].items():
        cur_val = agg.get(metric) if agg else None
        delta = round(float(cur_val) - float(ref_val), 2) if cur_val is not None else None
        comparison[metric] = {
            "reference": ref_val,
            "current": cur_val,
            "delta": delta,
        }

    return {
        "profile": profile if profile in BENCHMARKS else "premier_avg",
        "available_profiles": {k: v["label"] for k, v in BENCHMARKS.items()},
        "context": bench["context"],
        "source": bench["source"],
        "methodology": bench["methodology"],
        "matches_analyzed": len(matches),
        "comparison": comparison,
    }
