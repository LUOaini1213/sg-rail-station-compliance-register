"""Risk scoring, ranking, sensitivity and the miss simulation on hand-worked fixtures."""
import numpy as np
import pytest

from stationreg import risk


def R(i, l, c):
    return {"id": i, "inherent_l": l, "inherent_c": c, "residual_l": l, "residual_c": c}


RISKS = [R("A", 5, 2), R("B", 2, 5), R("C", 3, 3), R("D", 1, 4), R("E", 4, 1)]


def test_scores_hand_worked():
    assert risk.score(3, 4) == 12 and risk.score(3, 4, "additive") == 7
    assert risk.score(3, 4, "consequence_squared") == 48 and risk.score(3, 4, "consequence_first") == 43
    assert risk.score(4, 3, "consequence_first") == 34
    for bad in ((0, 3, "product"), (3, 6, "product"), (3, 3, "geometric")):
        with pytest.raises(ValueError):
            risk.score(*bad)


def test_bands_and_escalation_boundaries():
    assert [risk.band(l, c) for l, c in ((1, 4), (2, 2), (1, 5), (3, 3), (2, 5), (5, 2), (3, 5), (5, 5))] == [
        "Low", "Low", "Medium", "Medium", "High", "High", "Extreme", "Extreme"]
    assert risk.band(2, 4) == "Medium" and risk.band(3, 4) == "High" and risk.band(4, 4) == "Extreme"
    assert risk.band(3, 3, cuts=(3, 8, 12)) == "High"
    assert risk.escalation(1, 5) == "Senior management, at once"            # consequence override, band is Medium
    assert risk.escalation(4, 4) == "Senior management, at once"
    assert risk.escalation(3, 4) == "Head of division, within the month"
    assert risk.escalation(2, 4) == "Risk owner, quarterly review"
    assert risk.escalation(4, 1) == "Risk owner, annual review"


def test_ranking_and_tie_breaks():
    # product: A 10, B 10, C 9, D 4, E 4; ties go to the higher consequence
    assert risk.ranking(RISKS) == ["B", "A", "C", "D", "E"]
    assert risk.ranking(RISKS, "additive") == ["B", "A", "C", "D", "E"]          # 7, 7, 6, 5, 5
    assert risk.ranking(RISKS, "consequence_squared") == ["B", "C", "A", "D", "E"]   # 50, 27, 20, 16, 4
    assert risk.ranking(RISKS, "consequence_first") == ["B", "D", "C", "A", "E"]
    twins = [R("Z", 2, 3), R("Y", 2, 3), R("X", 3, 2)]
    assert risk.ranking(twins) == ["Y", "Z", "X"]


def test_kendall_tau_hand_worked():
    assert risk.kendall_tau(list("ABCD"), list("ABCD")) == 1.0
    assert risk.kendall_tau(list("ABCD"), list("DCBA")) == -1.0
    assert risk.kendall_tau(list("ABCD"), list("ABDC")) == pytest.approx(4 / 6)
    assert risk.kendall_tau(["A"], ["A"]) == 1.0
    with pytest.raises(ValueError):
        risk.kendall_tau(list("ABC"), list("ABD"))


def test_tau_b_leaves_ties_tied():
    assert risk.tau_b([1, 2, 3, 4], [1, 2, 4, 3]) == pytest.approx(4 / 6)            # no ties: the same as tau
    assert risk.tau_b([1, 1, 2, 3], [1, 2, 3, 3]) == pytest.approx(4 / 5)            # 4 agree, 1 tie on each side
    assert risk.tau_b([1, 1, 1], [1, 2, 3]) == 0.0


def test_method_sensitivity_reports_who_moves():
    out = risk.method_sensitivity(RISKS, top_n=2)
    assert out["baseline"] == ["B", "A", "C", "D", "E"]
    cf = out["methods"]["consequence_first"]
    assert cf["order"] == ["B", "D", "C", "A", "E"]
    assert cf["top_n_entered"] == ["D"] and cf["top_n_left"] == ["A"]
    assert cf["largest_rise"] == ("D", 2) and cf["largest_fall"] == ("A", -2)
    assert cf["kendall_tau"] == pytest.approx(0.4)        # 7 concordant, 3 discordant pairs out of 10
    assert out["methods"]["additive"]["kendall_tau"] == 1.0
    assert out["methods"]["additive"]["top_n_entered"] == []


def test_rating_perturbation_extremes_and_reproducibility():
    still = risk.rating_perturbation(RISKS, 200, seed=1, p_shift=0.0, top_n=2)
    assert still["share_in_top_n"] == {"A": 1.0, "B": 1.0, "C": 0.0, "D": 0.0, "E": 0.0}
    assert still["rank_p05"]["B"] == 1 and still["rank_p95"]["E"] == 5
    a = risk.rating_perturbation(RISKS, 2000, seed=7, top_n=2)
    b = risk.rating_perturbation(RISKS, 2000, seed=7, top_n=2)
    assert a == b
    assert sum(a["share_in_top_n"].values()) == pytest.approx(2.0, abs=1e-3)     # exactly two risks are in the top two
    assert a["share_in_top_n"]["B"] > a["share_in_top_n"]["E"]
    assert 0 < a["share_in_top_n"]["C"] < 1


def test_miss_probability_hand_worked():
    p = risk.miss_probability(0.02, np.array([30, 120, 7.5, 0]), np.array([10, 10, 40, 10]), capacity=20)
    assert p[0] == pytest.approx(0.02)
    assert p[1] == pytest.approx(0.01)                      # four times the alert window halves the chance
    assert p[2] == pytest.approx(0.02 * 2 * 2)              # a quarter of the window doubles it; week is 100% over capacity
    assert p[3] == pytest.approx(0.02 * 30 ** 0.5)
    assert risk.miss_probability(0.9, np.array([1]), np.array([100]), capacity=10)[0] == 1.0
    assert risk.miss_probability(0.02, np.array([30]), np.array([40]), capacity=20, load_weight=0.5)[0] == pytest.approx(0.03)


def test_simulate_misses_limits_and_ceiling():
    p = np.array([0.0, 1.0, 1.0])
    out = risk.simulate_misses(p, np.array([5000.0, 10000.0, 0.0]), 500, seed=3)
    assert out["mean_misses"] == 2.0 and out["p_at_least_one"] == 1.0 and out["p_three_or_more"] == 0.0
    assert out["fine_ceiling_mean"] == 10000.0 and out["fine_ceiling_p95"] == 10000.0
    assert out["misses_p50"] == 2 and out["expected_misses"] == 2.0 and out["n_tasks"] == 3
    assert list(out["miss_rate_by_task"]) == [0.0, 1.0, 1.0]
    half = risk.simulate_misses(np.full(40, 0.5), np.ones(40), 20000, seed=11)
    assert half["mean_misses"] == pytest.approx(20.0, abs=0.15)
    assert half["fine_ceiling_mean"] == pytest.approx(20.0, abs=0.15)
    assert risk.simulate_misses(np.full(40, 0.5), np.ones(40), 2000, seed=5)["mean_misses"] == \
        risk.simulate_misses(np.full(40, 0.5), np.ones(40), 2000, seed=5)["mean_misses"]


def test_one_certain_miss_counts_as_at_least_one():
    # added after mutation run 1 (mutant 60)
    out = risk.simulate_misses(np.array([1.0]), np.array([0.0]), 200, seed=1)
    assert out["p_at_least_one"] == 1.0 and out["p_three_or_more"] == 0.0 and out["misses_p95"] == 1


def test_ratings_move_up_as_well_as_down():
    # added in review (mutant 90): a lower-rated risk can overtake a higher one only if ratings can rise
    out = risk.rating_perturbation([R("A", 4, 4), R("B", 3, 3)], 4000, seed=3, p_shift=0.25, top_n=1)
    assert 0.01 < out["share_in_top_n"]["B"] < 0.15
    assert out["share_in_top_n"]["A"] + out["share_in_top_n"]["B"] == pytest.approx(1.0)
