"""Testes unitários para coach.py (evolução, consistência, outliers, AI Coach e benchmark)."""

from coach import BENCHMARKS, build_coach_report, compute_evolution_stats


def _make_match(mid: str, rating: float, adr: float = 75.0, kd: float = 1.0, kast: float = 70.0, map_name: str = "de_mirage"):
    rounds = 24
    return {
        "id": mid,
        "map": map_name,
        "rounds": rounds,
        "played_at": 1700000000,
        "stats": {
            "all": {
                "summary": {
                    "rounds": rounds,
                    "rating_est": rating,
                    "adr": adr,
                    "kd": kd,
                    "kast": kast,
                },
                "totals": {
                    "rounds": rounds,
                    "kills": int(round(18 * kd)),
                    "deaths": 18,
                    "assists": 4,
                    "hs": 8,
                    "kast": int(round(rounds * kast / 100.0)),
                    "damage": adr * rounds,
                    "open_k": 3,
                    "open_d": 2,
                    "trade_k": 2,
                    "swing_sum": 12.0,
                },
            }
        },
    }


def test_compute_evolution_stats_and_outliers():
    matches = [
        _make_match("m1", 1.00),
        _make_match("m2", 1.02),
        _make_match("m3", 0.98),
        _make_match("m4", 1.01),
        _make_match("m5", 0.99),
        _make_match("m6", 1.85),  # outlier above
    ]
    res = compute_evolution_stats(matches, window=20)
    assert res["matches_in_window"] == 6
    assert res["metrics"]["rating_est"]["median"] is not None
    assert res["consistency_score"] is not None
    assert any(o["match_id"] == "m6" and o["kind"] == "above" for o in res["outliers"])


def test_build_coach_report_empty():
    rep = build_coach_report([], "76561198000000000")
    assert rep["has_enough_data"] is False
    assert rep["matches_analyzed"] == 0
    assert rep["evidence_match_ids"] == []


def test_build_coach_report_with_matches():
    matches = [_make_match(f"m{i}", 1.18, adr=86.0, kd=1.25, kast=76.0, map_name="de_inferno") for i in range(6)]
    rep = build_coach_report(matches, "76561198000000000", min_matches=5)
    assert rep["has_enough_data"] is True
    assert len(rep["strengths"]) >= 2
    assert rep["map_trends"][0]["map"] == "de_inferno"
    assert len(rep["evidence_match_ids"]) == 6


def test_benchmarks_have_required_metadata():
    for key, bench in BENCHMARKS.items():
        assert "label" in bench and "source" in bench and "methodology" in bench and "metrics" in bench
