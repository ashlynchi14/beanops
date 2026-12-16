"""Compare predicted causes with gold causes. Pure functions, no I/O.

A predicted cause is FULLY correct when category, amount and the set of cited
evidence ids all equal a gold cause. Partial credit is tracked separately so
we can see *how* predictions go wrong (wrong amount vs wrong evidence).
"""
from __future__ import annotations

import statistics
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from typing import Any


@dataclass(frozen=True)
class Cause:
    category: str
    amount: Decimal
    evidence_ids: frozenset[str]


def to_cause(raw: Any) -> Cause | None:
    """Tolerant conversion; None means the prediction is malformed."""
    try:
        amount = Decimal(str(raw["amount"]))
        ids = raw["evidence_ids"]
        if not amount.is_finite() or not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            return None
        return Cause(str(raw["category"]), amount.quantize(Decimal("0.01")), frozenset(ids))
    except (KeyError, TypeError, InvalidOperation, ValueError):
        return None


@dataclass
class CaseScore:
    n_pred: int
    n_gold: int
    n_invalid: int  # malformed predictions
    full_matches: int  # category + amount + evidence all correct
    category_matches: int  # includes full matches
    amount_correct: int  # among category matches
    evidence_correct: int  # among category matches
    false_explanations: int  # predictions that are not fully correct
    unsupported: int  # predictions matching no gold cause even by category
    missed: int  # gold causes not fully found
    abstention_expected: bool
    abstained: bool
    explained_pred: str
    explained_gold: str
    explained_correct: bool
    exact: bool  # the case's whole answer is right
    variance_correct: bool | None = None  # only for conditions where the model computes the variance


def score_case(predictions: list, gold: list, variance_pred: Any = None, variance_true: Decimal | None = None) -> CaseScore:
    preds = [to_cause(p) for p in predictions]
    valid = [p for p in preds if p is not None]
    golds = [to_cause(g) for g in gold]
    assert all(g is not None for g in golds), "gold labels must be well-formed"

    remaining = list(golds)
    unmatched: list[Cause] = []
    full = 0
    for p in valid:
        if p in remaining:
            remaining.remove(p)
            full += 1
        else:
            unmatched.append(p)

    partial = amount_ok = evidence_ok = 0
    for p in unmatched:
        same_cat = [g for g in remaining if g.category == p.category]
        if not same_cat:
            continue
        g = next((g for g in same_cat if g.evidence_ids & p.evidence_ids), same_cat[0])
        remaining.remove(g)
        partial += 1
        amount_ok += g.amount == p.amount
        evidence_ok += g.evidence_ids == p.evidence_ids

    explained_pred = sum((p.amount for p in valid), Decimal("0.00"))
    explained_gold = sum((g.amount for g in golds), Decimal("0.00"))
    variance_correct = None
    if variance_true is not None:
        try:
            variance_correct = Decimal(str(variance_pred)).quantize(Decimal("0.01")) == variance_true
        except (InvalidOperation, ValueError, TypeError):
            variance_correct = False

    return CaseScore(
        n_pred=len(predictions), n_gold=len(golds), n_invalid=len(predictions) - len(valid),
        full_matches=full, category_matches=full + partial,
        amount_correct=full + amount_ok, evidence_correct=full + evidence_ok,
        false_explanations=len(predictions) - full,
        unsupported=len(predictions) - full - partial,
        missed=len(golds) - full,
        abstention_expected=not golds, abstained=not predictions,
        explained_pred=str(explained_pred), explained_gold=str(explained_gold),
        explained_correct=explained_pred == explained_gold and len(valid) == len(predictions),
        exact=full == len(golds) == len(predictions),
        variance_correct=variance_correct,
    )


def _rate(num: int, den: int) -> float | None:
    return round(num / den, 4) if den else None


def aggregate(scores: list[CaseScore]) -> dict:
    """Totals and rates over cases. Rates are None when undefined (division by zero)."""
    s = scores
    n_pred = sum(x.n_pred for x in s)
    n_gold = sum(x.n_gold for x in s)
    cat = sum(x.category_matches for x in s)
    abst_cases = [x for x in s if x.abstention_expected]
    cause_cases = [x for x in s if not x.abstention_expected]
    var = [x.variance_correct for x in s if x.variance_correct is not None]
    return {
        "cases": len(s),
        "exact_case_accuracy": _rate(sum(x.exact for x in s), len(s)),
        "precision": _rate(sum(x.full_matches for x in s), n_pred),
        "recall": _rate(sum(x.full_matches for x in s), n_gold),
        "category_recall": _rate(cat, n_gold),
        "amount_accuracy_given_category": _rate(sum(x.amount_correct for x in s), cat),
        "evidence_accuracy_given_category": _rate(sum(x.evidence_correct for x in s), cat),
        "explained_amount_accuracy": _rate(sum(x.explained_correct for x in s), len(s)),
        "predictions": n_pred,
        "gold_causes": n_gold,
        "false_explanations": sum(x.false_explanations for x in s),
        "unsupported_explanations": sum(x.unsupported for x in s),
        "malformed_predictions": sum(x.n_invalid for x in s),
        "cases_with_false_explanation": sum(x.false_explanations > 0 for x in s),
        "abstention_correct": f"{sum(x.abstained for x in abst_cases)}/{len(abst_cases)}",
        "abstention_rate": _rate(sum(x.abstained for x in abst_cases), len(abst_cases)),
        "over_abstention": f"{sum(x.abstained for x in cause_cases)}/{len(cause_cases)}",
        "variance_accuracy": _rate(sum(var), len(var)) if var else None,
    }


def latency_summary(values: list[float]) -> dict:
    if not values:
        return {"mean_s": None, "median_s": None, "max_s": None}
    return {"mean_s": round(statistics.fmean(values), 3), "median_s": round(statistics.median(values), 3),
            "max_s": round(max(values), 3)}


__all__ = ["Cause", "CaseScore", "aggregate", "asdict", "latency_summary", "score_case", "to_cause"]
