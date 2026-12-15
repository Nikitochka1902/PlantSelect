"""Trapezoidal group Fuzzy VIKOR based on Papathanasiou and Ploskas."""

from dataclasses import dataclass
from decimal import Context, Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
from enum import StrEnum
from typing import Sequence

ENGINE_VERSION = "1"
ZERO = Decimal(0)
ONE = Decimal(1)
RANK_QUANTUM = Decimal("1e-12")
ARITHMETIC = Context(prec=34, rounding=ROUND_HALF_EVEN)
DecimalInput = Decimal | str | int


def _decimal(value: DecimalInput) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, str, int)):
        raise ValueError("Expected a decimal, integer or decimal string")
    try:
        result = Decimal(value)
    except InvalidOperation as error:
        raise ValueError("Invalid decimal") from error
    if not result.is_finite():
        raise ValueError("Expected a finite decimal")
    return result


@dataclass(frozen=True, slots=True, init=False)
class Trapezoid:
    a: Decimal
    b: Decimal
    c: Decimal
    d: Decimal

    def __init__(
        self, a: DecimalInput, b: DecimalInput, c: DecimalInput, d: DecimalInput
    ) -> None:
        a, b, c, d = map(_decimal, (a, b, c, d))
        if not a <= b <= c <= d:
            raise ValueError("Expected a <= b <= c <= d")
        for name, value in zip(("a", "b", "c", "d"), (a, b, c, d), strict=True):
            object.__setattr__(self, name, value)


def aggregate(values: Sequence[Trapezoid]) -> Trapezoid:
    if not values or any(not isinstance(value, Trapezoid) for value in values):
        raise ValueError("Expected a nonempty group of trapezoids")
    with localcontext(ARITHMETIC):
        if len(values) == 1:
            return values[0]
        # Sorting each sum makes the result independent of expert ordering.
        count = len(values)
        lower_core = sum(sorted(value.b for value in values), ZERO) / count
        upper_core = sum(sorted(value.c for value in values), ZERO) / count
        lower = min(value.a for value in values)
        upper = max(value.d for value in values)
        # Rounding of a mean must not extend the support.
        return Trapezoid(
            lower,
            min(upper, max(lower, lower_core)),
            min(upper, max(lower, upper_core)),
            upper,
        )


def defuzzify(value: Trapezoid) -> Decimal:
    with localcontext(ARITHMETIC):
        if value.a == value.d:
            return value.a
        # Translate and scale the shape before calculating its centroid.
        span = value.d - value.a
        b = (value.b - value.a) / span
        c = (value.c - value.a) / span
        centroid = (c + ((ONE - c) ** 2 - b**2) / 3) / (ONE + c - b)
        return value.a + span * centroid


class Direction(StrEnum):
    MIN = "MIN"
    MAX = "MAX"


class Outcome(StrEnum):
    EMPTY = "EMPTY"
    SINGLE = "SINGLE"
    RANKED = "RANKED"


@dataclass(frozen=True, slots=True)
class Criterion:
    id: str
    direction: Direction
    weights: Sequence[Trapezoid]


@dataclass(frozen=True, slots=True)
class Alternative:
    id: str
    ratings: Sequence[Sequence[Trapezoid]]


@dataclass(frozen=True, slots=True)
class CriterionTrace:
    id: str
    direction: Direction
    fuzzy_weight: Trapezoid
    weight: Decimal
    best: Decimal | None
    worst: Decimal | None


@dataclass(frozen=True, slots=True)
class AlternativeTrace:
    id: str
    fuzzy_ratings: tuple[Trapezoid, ...]
    ratings: tuple[Decimal, ...]
    losses: tuple[Decimal, ...]
    s: Decimal
    r: Decimal
    q: Decimal


@dataclass(frozen=True, slots=True)
class Result:
    outcome: Outcome
    v: Decimal
    criteria: tuple[CriterionTrace, ...]
    alternatives: tuple[AlternativeTrace, ...]
    ranking_s: tuple[str, ...]
    ranking_r: tuple[str, ...]
    ranking_q: tuple[str, ...]
    dq: Decimal | None
    acceptable_advantage: bool | None
    acceptable_stability: bool | None
    compromise: tuple[str, ...]
    warnings: tuple[str, ...]


def _validate_ids(items: Sequence[Criterion] | Sequence[Alternative]) -> None:
    ids = [item.id for item in items]
    if any(not isinstance(item_id, str) or not item_id.strip() for item_id in ids):
        raise ValueError("Identifiers must be nonempty strings")
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate identifier")


def _normalize(value: Decimal, lower: Decimal, upper: Decimal) -> Decimal:
    if lower == upper:
        return ZERO
    return (value - lower) / (upper - lower)


def calculate(
    criteria: Sequence[Criterion],
    alternatives: Sequence[Alternative],
    *,
    v: DecimalInput = "0.5",
) -> Result:
    with localcontext(ARITHMETIC):
        strategy = _decimal(v)
        if not ZERO <= strategy <= ONE:
            raise ValueError("v must be in [0, 1]")
        if not criteria:
            raise ValueError("At least one criterion is required")
        _validate_ids(criteria)
        _validate_ids(alternatives)

        directions = tuple(Direction(criterion.direction) for criterion in criteria)
        for criterion in criteria:
            if any(
                not isinstance(weight, Trapezoid) or weight.a < ZERO or weight.d > ONE
                for weight in criterion.weights
            ):
                raise ValueError("Fuzzy weights must be in [0, 1]")
        fuzzy_weights = tuple(aggregate(criterion.weights) for criterion in criteria)
        weights = tuple(defuzzify(weight) for weight in fuzzy_weights)
        if not any(weights):
            raise ValueError("At least one weight must be positive")
        if any(len(row.ratings) != len(criteria) for row in alternatives):
            raise ValueError("Ratings must match the ordered criteria")

        fuzzy_rows = [tuple(aggregate(group) for group in row.ratings) for row in alternatives]
        rows = [tuple(defuzzify(cell) for cell in row) for row in fuzzy_rows]
        extrema = []
        warnings = []
        for index, direction in enumerate(directions):
            column = [row[index] for row in rows]
            low, high = min(column, default=None), max(column, default=None)
            best, worst = (high, low) if direction == Direction.MAX else (low, high)
            extrema.append((best, worst))
            if rows and low == high:
                warnings.append(f"CONSTANT_CRITERION:{criteria[index].id}")

        criterion_trace = tuple(
            CriterionTrace(criterion.id, direction, fuzzy_weight, weight, best, worst)
            for criterion, direction, fuzzy_weight, weight, (best, worst) in zip(
                criteria, directions, fuzzy_weights, weights, extrema, strict=True
            )
        )
        if not rows:
            return Result(
                Outcome.EMPTY, strategy, criterion_trace, (), (), (), (),
                None, None, None, (), (),
            )

        losses = [
            tuple(
                weight * _normalize(rating, best, worst)
                for rating, weight, (best, worst) in zip(row, weights, extrema, strict=True)
            )
            for row in rows
        ]
        sums = [sum(row, ZERO) for row in losses]
        regrets = [max(row) for row in losses]
        min_s, max_s = min(sums), max(sums)
        min_r, max_r = min(regrets), max(regrets)
        if min_s == max_s:
            warnings.append("CONSTANT_S")
        if min_r == max_r:
            warnings.append("CONSTANT_R")

        scores = [
            strategy * _normalize(s, min_s, max_s)
            + (ONE - strategy) * _normalize(r, min_r, max_r)
            for s, r in zip(sums, regrets, strict=True)
        ]
        traces = tuple(
            AlternativeTrace(alternative.id, fuzzy, ratings, loss, s, r, q)
            for alternative, fuzzy, ratings, loss, s, r, q in zip(
                alternatives, fuzzy_rows, rows, losses, sums, regrets, scores, strict=True
            )
        )
        # Apply the same 12-place comparison to ranking and compromise tests.
        keys = {
            row.id: tuple(value.quantize(RANK_QUANTUM) for value in (row.s, row.r, row.q))
            for row in traces
        }
        ranking_s, ranking_r, ranking_q = (
            tuple(sorted(keys, key=lambda identifier: (keys[identifier][column], identifier)))
            for column in range(3)
        )
        if len(rows) == 1:
            return Result(
                Outcome.SINGLE, strategy, criterion_trace, traces, ranking_s, ranking_r,
                ranking_q, None, None, None, ranking_q, tuple(warnings),
            )

        first, second = ranking_q[:2]
        threshold = ONE / (len(rows) - 1)
        comparison_threshold = threshold.quantize(RANK_QUANTUM)
        best_s, best_r, best_q = keys[first]
        advantage = keys[second][2] - best_q >= comparison_threshold
        stability = best_s == keys[ranking_s[0]][0] or best_r == keys[ranking_r[0]][1]
        if not advantage:
            compromise = tuple(
                identifier for identifier in ranking_q
                if keys[identifier][2] - best_q < comparison_threshold
            )
        else:
            compromise = ranking_q[:1] if stability else ranking_q[:2]
        return Result(
            Outcome.RANKED, strategy, criterion_trace, traces, ranking_s, ranking_r,
            ranking_q, threshold, advantage, stability, compromise, tuple(warnings),
        )
