"""Risk register scoring, ranking sensitivity and a missed-deadline simulation.

Every rating in data/risks.csv is the author's judgement on public information; nothing here is a
finding about a real station. The functions are deliberately small so that each scoring choice can be
swapped and its effect on the ranking measured.
"""
from __future__ import annotations

import csv
import itertools
from pathlib import Path

import numpy as np

METHODS = ("product", "additive", "consequence_squared", "consequence_first")
BANDS = ("Low", "Medium", "High", "Extreme")


def score(likelihood: int, consequence: int, method: str = "product") -> float:
    """Risk score on a 5 x 5 scale under one of four scoring rules.

    product              L x C                     (the register's stated rule)
    additive             L + C
    consequence_squared  L x C x C                 (weights severity more heavily)
    consequence_first    C x 10 + L                (ranks by consequence, likelihood only breaks ties)
    """
    if not (1 <= likelihood <= 5 and 1 <= consequence <= 5):
        raise ValueError("likelihood and consequence must be between 1 and 5")
    if method == "product":
        return float(likelihood * consequence)
    if method == "additive":
        return float(likelihood + consequence)
    if method == "consequence_squared":
        return float(likelihood * consequence * consequence)
    if method == "consequence_first":
        return float(consequence * 10 + likelihood)
    raise ValueError(f"unknown method {method!r}")


def band(likelihood: int, consequence: int, cuts: tuple[int, int, int] = (4, 9, 14)) -> str:
    """Band of the product score: Low up to cuts[0], Medium up to cuts[1], High up to cuts[2], else Extreme."""
    s = likelihood * consequence
    if s <= cuts[0]:
        return "Low"
    if s <= cuts[1]:
        return "Medium"
    if s <= cuts[2]:
        return "High"
    return "Extreme"


def escalation(likelihood: int, consequence: int, cuts: tuple[int, int, int] = (4, 9, 14)) -> str:
    """Who must be told about a residual rating (roles, not people).

    A consequence of 5 is escalated to the top level whatever the likelihood: a rare catastrophic
    outcome must not be averaged away by the product score.
    """
    b = band(likelihood, consequence, cuts)
    if b == "Extreme" or consequence == 5:
        return "Senior management, at once"
    if b == "High":
        return "Head of division, within the month"
    if b == "Medium":
        return "Risk owner, quarterly review"
    return "Risk owner, annual review"


def load_risks(path: Path) -> list[dict]:
    rows = list(csv.DictReader(path.open(encoding="utf-8", newline="")))
    for r in rows:
        for k in ("inherent_l", "inherent_c", "residual_l", "residual_c"):
            r[k] = int(r[k])
    return rows


def ranking(risks: list[dict], method: str = "product", which: str = "residual") -> list[str]:
    """Risk ids from highest to lowest score; ties broken by consequence, then likelihood, then id."""
    def key(r):
        l, c = r[f"{which}_l"], r[f"{which}_c"]
        return (-score(l, c, method), -c, -l, r["id"])
    return [r["id"] for r in sorted(risks, key=key)]


def kendall_tau(order_a: list[str], order_b: list[str]) -> float:
    """Kendall rank correlation between two orderings of the same ids (1 = identical, -1 = reversed)."""
    if sorted(order_a) != sorted(order_b):
        raise ValueError("the two orderings must contain the same ids")
    pos = {x: i for i, x in enumerate(order_b)}
    n = len(order_a)
    if n < 2:
        return 1.0
    concordant = discordant = 0
    for i, j in itertools.combinations(range(n), 2):
        if pos[order_a[i]] < pos[order_a[j]]:
            concordant += 1
        else:
            discordant += 1
    return (concordant - discordant) / (n * (n - 1) / 2)


def tau_b(x: list[float], y: list[float]) -> float:
    """Kendall tau-b between two lists of scores: a pair tied in either list is not counted as agreement.

    `kendall_tau` compares two listed orders, in which every tie has already been broken (in the end by id),
    so tied risks count as agreeing there; this version leaves them tied.
    """
    balance = pairs_x = pairs_y = 0
    for i, j in itertools.combinations(range(len(x)), 2):
        a, b = int(np.sign(x[i] - x[j])), int(np.sign(y[i] - y[j]))
        balance += a * b
        pairs_x += a != 0
        pairs_y += b != 0
    return balance / (pairs_x * pairs_y) ** 0.5 if pairs_x and pairs_y else 0.0


def method_sensitivity(risks: list[dict], top_n: int = 5, which: str = "residual") -> dict:
    """How the ranking changes when the scoring rule changes, against the product rule."""
    base = ranking(risks, "product", which)
    scores = {m: [score(r[f"{which}_l"], r[f"{which}_c"], m) for r in risks] for m in METHODS}
    out = {"baseline": base, "top_n": top_n, "methods": {}}
    for m in METHODS[1:]:
        order = ranking(risks, m, which)
        moved = {rid: base.index(rid) - order.index(rid) for rid in base}
        out["methods"][m] = {
            "order": order,
            "kendall_tau": round(kendall_tau(base, order), 3),
            "tau_b_scores": round(tau_b(scores["product"], scores[m]), 3),
            "top_n_entered": sorted(set(order[:top_n]) - set(base[:top_n])),
            "top_n_left": sorted(set(base[:top_n]) - set(order[:top_n])),
            "largest_rise": max(moved.items(), key=lambda kv: (kv[1], kv[0])),
            "largest_fall": min(moved.items(), key=lambda kv: (kv[1], kv[0])),
        }
    return out


def rating_perturbation(risks: list[dict], n_sims: int, seed: int, p_shift: float = 0.25, top_n: int = 5,
                        which: str = "residual") -> dict:
    """Shift each likelihood and consequence by -1, 0 or +1 at random and count how often each risk is in the top n.

    Each rating moves down with probability p_shift, up with probability p_shift and stays otherwise;
    ratings are clipped to the 1 to 5 scale. This asks how much the top of the register depends on
    judgements that could reasonably be one step different.
    """
    rng = np.random.default_rng(seed)
    ids = [r["id"] for r in risks]
    l0 = np.array([r[f"{which}_l"] for r in risks])
    c0 = np.array([r[f"{which}_c"] for r in risks])
    steps = np.array([-1, 0, 1])
    probs = [p_shift, 1 - 2 * p_shift, p_shift]
    l = np.clip(l0 + rng.choice(steps, size=(n_sims, len(ids)), p=probs), 1, 5)
    c = np.clip(c0 + rng.choice(steps, size=(n_sims, len(ids)), p=probs), 1, 5)
    s = l * c
    # rank 1 = highest score; ties broken by consequence then by position in the register
    keyed = s * 10_000 + c * 100 - np.arange(len(ids))
    order = np.argsort(-keyed, axis=1)
    ranks = np.empty_like(order)
    rows = np.arange(n_sims)[:, None]
    ranks[rows, order] = np.arange(1, len(ids) + 1)
    in_top = (ranks <= top_n).mean(axis=0)
    return {"n_sims": n_sims, "seed": seed, "p_shift": p_shift, "top_n": top_n,
            "share_in_top_n": {i: round(float(v), 4) for i, v in zip(ids, in_top)},
            "rank_p05": {i: int(np.percentile(ranks[:, k], 5)) for k, i in enumerate(ids)},
            "rank_p95": {i: int(np.percentile(ranks[:, k], 95)) for k, i in enumerate(ids)}}


def miss_probability(base: float, alert_days: np.ndarray, week_load: np.ndarray, capacity: float,
                     ref_alert_days: float = 30.0, load_weight: float = 1.0) -> np.ndarray:
    """ASSUMED chance that one dated task is missed.

    base x (ref_alert_days / alert_days) ** 0.5 x (1 + load_weight x overload), where overload is the
    share by which the effort due in the task's week exceeds the weekly capacity (0 when it does not).
    A task with no alert window (alert_days of 0) is treated as having one day. Capped at 1.
    """
    alert = np.maximum(np.asarray(alert_days, dtype=float), 1.0)
    overload = np.maximum(np.asarray(week_load, dtype=float) / capacity - 1.0, 0.0)
    return np.minimum(base * np.sqrt(ref_alert_days / alert) * (1.0 + load_weight * overload), 1.0)


def simulate_misses(p: np.ndarray, fines: np.ndarray, n_sims: int, seed: int) -> dict:
    """Independent Bernoulli draw per task; returns the distribution of misses and of the fine ceiling touched.

    `fines` holds, for each task, the maximum fine quoted in the register for the linked obligation
    (0 where no figure is quoted). The sum is a ceiling on fines for the simulated misses, not a forecast:
    a missed internal deadline is not a conviction and courts rarely impose the maximum.
    """
    rng = np.random.default_rng(seed)
    missed = rng.random((n_sims, len(p))) < p
    n = missed.sum(axis=1)
    ceiling = (missed * fines).sum(axis=1)
    return {
        "n_sims": n_sims, "seed": seed, "n_tasks": int(len(p)),
        "expected_misses": round(float(p.sum()), 4),
        "mean_misses": round(float(n.mean()), 4),
        "p_at_least_one": round(float((n >= 1).mean()), 4),
        "p_three_or_more": round(float((n >= 3).mean()), 4),
        "misses_p50": int(np.percentile(n, 50)), "misses_p95": int(np.percentile(n, 95)),
        "fine_ceiling_mean": round(float(ceiling.mean()), 2),
        "fine_ceiling_p95": round(float(np.percentile(ceiling, 95)), 2),
        "miss_rate_by_task": missed.mean(axis=0),
    }
