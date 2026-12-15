from decimal import Decimal as D, localcontext
from fractions import Fraction

import pytest

from plantselect.decision_engine.fuzzy_vikor import (
    Alternative,
    Criterion,
    Direction,
    Outcome,
    Trapezoid,
    aggregate,
    calculate,
    defuzzify,
)


def point(value):
    return Trapezoid(value, value, value, value)


def choices(rows):
    return [Alternative(name, tuple((point(x),) for x in values)) for name, values in rows]


def criteria(weights, directions):
    return [
        Criterion(str(index), direction, (point(weight),))
        for index, (weight, direction) in enumerate(zip(weights, directions, strict=True))
    ]


SCALE = tuple(
    Trapezoid(*row.split())
    for row in (
        "0 0 .1 .2", ".1 .2 .2 .3", ".2 .3 .4 .5", ".4 .5 .5 .6",
        ".5 .6 .7 .8", ".7 .8 .8 .9", ".8 .9 1 1",
    )
)
WEIGHTS = dict(zip("VL L ML M MH H VH".split(), SCALE, strict=True))
RATINGS = dict(zip("VP P MP F MG G VG".split(), SCALE, strict=True))
BOOK_WEIGHTS = ("H VH VH", "M H VH", "M MH ML", "H VH MH")
BOOK_RATINGS = (
    ("VG G MG", "F MG MG", "P P MP", "G VG G"),
    ("MP F F", "F VG G", "MG VG G", "MG F MP"),
    ("MG MP F", "MG MG VG", "MP F F", "MP P P"),
    ("MG VG VG", "G G VG", "MG VG G", "VP F P"),
    ("VP P G", "P VP MP", "G G VG", "G MG MG"),
    ("F G G", "F MP MG", "VG MG F", "P MP F"),
)
PUBLISHED_AGGREGATES = (
    (".500 .767 .833 1", ".400 .567 .633 .800", ".100 .233 .267 .500", ".700 .833 .867 1"),
    (".200 .433 .467 .600", ".400 .733 .767 1", ".500 .767 .833 1", ".200 .467 .533 .800"),
    (".200 .467 .533 .800", ".500 .700 .800 1", ".200 .433 .467 .600", ".100 .233 .267 .500"),
    (".500 .800 .900 1", ".700 .833 .867 1", ".500 .767 .833 1", "0 .233 .267 .600"),
    ("0 .333 .367 .900", "0 .167 .233 .500", ".700 .833 .867 1", ".500 .667 .733 .900"),
    (".400 .700 .700 .900", ".200 .467 .533 .800", ".400 .667 .733 1", ".100 .333 .367 .600"),
)
PUBLISHED_WEIGHTS = (
    ".700 .867 .933 1", ".400 .733 .767 1", ".200 .467 .533 .800", ".500 .767 .833 1",
)


def unpack(trapezoid):
    return trapezoid.a, trapezoid.b, trapezoid.c, trapezoid.d


def group(labels, scale):
    return tuple(scale[label] for label in labels.split())


def rational_centroid(values):
    # Independent reference: sum the moments of two triangles and a rectangle.
    a, b, c, d = zip(*(tuple(map(Fraction, unpack(value))) for value in values), strict=True)
    left, start, end, right = min(a), sum(b) / len(b), sum(c) / len(c), max(d)
    if left == right:
        return left
    areas = (start - left) / 2, end - start, (right - end) / 2
    centers = (left + 2 * start) / 3, (start + end) / 2, (2 * end + right) / 3
    return sum(area * center for area, center in zip(areas, centers)) / sum(areas)


def close_to_fraction(decimal, fraction):
    return abs(Fraction(decimal) - fraction) < Fraction(1, 10**30)


def test_book_ratings_and_independent_reference():
    config = [Criterion(str(i), Direction.MAX, group(r, WEIGHTS)) for i, r in enumerate(BOOK_WEIGHTS)]
    sites = [
        Alternative(str(i), tuple(group(r, RATINGS) for r in site))
        for i, site in enumerate(BOOK_RATINGS, 1)
    ]
    result = calculate(config, sites, v=".625")
    for computed, expected in zip(result.criteria, PUBLISHED_WEIGHTS, strict=True):
        assert tuple(round(x, 3) for x in unpack(computed.fuzzy_weight)) == tuple(map(D, expected.split()))
    for site, expected in zip(result.alternatives, PUBLISHED_AGGREGATES, strict=True):
        assert [tuple(round(x, 3) for x in unpack(t)) for t in site.fuzzy_ratings] == [
            tuple(map(D, cell.split())) for cell in expected
        ]

    weights = [rational_centroid(c.weights) for c in config]
    ratings = [[rational_centroid(cell) for cell in site.ratings] for site in sites]
    best = [max(col) for col in zip(*ratings)]
    worst = [min(col) for col in zip(*ratings)]
    losses = [
        [w * (hi - x) / (hi - lo) for w, hi, lo, x in zip(weights, best, worst, row)]
        for row in ratings
    ]
    sums, regrets = list(map(sum, losses)), list(map(max, losses))
    for computed, row, s, r in zip(result.alternatives, ratings, sums, regrets):
        q = Fraction(5, 8) * (s - min(sums)) / (max(sums) - min(sums))
        q += Fraction(3, 8) * (r - min(regrets)) / (max(regrets) - min(regrets))
        assert all(close_to_fraction(x, y) for x, y in zip(computed.ratings, row))
        assert all(close_to_fraction(x, y) for x, y in zip(
            (computed.s, computed.r, computed.q), (s, r, q)
        ))
    assert result.ranking_q == ("1", "4", "6", "2", "3", "5")
    assert result.compromise == ("1",)


def test_book_published_crisp_matrix_replication():
    # Table 2.13 already contains the listing's reordered crisp inputs.
    matrix = (
        ".769 .769 .789 .850", ".600 .500 .850 .700", ".282 .500 .769 .667",
        ".850 .750 .282 .500", ".418 .418 .415 .700", ".718 .282 .231 .350",
    )
    config = criteria(".870 .718 .500 .769".split(), [Direction.MAX] * 4)
    result = calculate(config, choices([(str(i), row.split()) for i, row in enumerate(matrix, 1)]), v=".625")
    assert [round(row.s, 3) for row in result.alternatives] == list(map(D, ".173 1.010 1.613 1.025 1.761 2.189".split()))
    assert [round(row.r, 3) for row in result.alternatives] == list(map(D, ".124 .397 .870 .538 .662 .769".split()))
    sums = [round(row.s, 3) for row in result.alternatives]
    regrets = [round(row.r, 3) for row in result.alternatives]
    # The listing rounds S/R before computing Q.
    q_book = [
        round(D(".625") * (s - min(sums)) / (max(sums) - min(sums))
              + D(".375") * (r - min(regrets)) / (max(regrets) - min(regrets)), 3)
        for s, r in zip(sums, regrets)
    ]
    assert q_book == list(map(D, "0 .397 .821 .472 .763 .949".split()))
    assert result.ranking_q == ("1", "2", "4", "5", "3", "6")
    assert result.dq == D(".2")
    assert result.acceptable_advantage and result.acceptable_stability
    assert result.compromise == ("1",)


@pytest.mark.parametrize("value", [(0, 0, 0, 3), (0, 3, 3, 3), (0, 2, 4, 9), (-4, -4, -2, 0), (3, 3, 3, 3)])
def test_centroid(value):
    trapezoid = Trapezoid(*value)
    assert close_to_fraction(defuzzify(trapezoid), rational_centroid([trapezoid]))


def test_min_max_constant_and_single():
    config = criteria((".5", "1", "1"), (Direction.MIN, Direction.MAX, Direction.MAX))
    sites = choices([("a", (0, 0, 3)), ("b", (2, 2, 3)), ("c", (2, 0, 3))])
    result = calculate(config, sites)
    assert [row.losses for row in result.alternatives] == [(0, 1, 0), (D(".5"), 0, 0), (D(".5"), 1, 0)]
    assert result.compromise == ("b",)
    assert "CONSTANT_CRITERION:2" in result.warnings
    single = calculate(config, sites[:1])
    assert single.outcome == Outcome.SINGLE
    assert single.acceptable_advantage is single.acceptable_stability is single.dq is None
    assert single.alternatives[0].s == single.alternatives[0].r == single.alternatives[0].q == 0
    assert single.compromise == ("a",)
    empty = calculate(config, [])
    assert empty.outcome == Outcome.EMPTY and not empty.compromise


def test_v_endpoints_stability_and_threshold():
    config = criteria((1, 1), (Direction.MIN, Direction.MIN))
    sites = choices([("a", (0, 8)), ("b", (5, 5)), ("c", (10, 10)), ("d", (10, 0))])
    assert calculate(config, sites, v=0).ranking_q[0] == "b"
    assert calculate(config, sites, v=1).ranking_q[0] == "a"

    # Three rows, midpoint exactly at DQ and excluded from the compromise.
    result = calculate(config[:1], choices([("a", (0,)), ("b", (1,)), ("c", (2,))]))
    assert result.dq == D(".5") and result.acceptable_advantage
    assert result.compromise == ("a",)


def test_advantage_without_stability():
    config = criteria((1, 1, 1), (Direction.MIN,) * 3)
    rows = [("a", (0, 0, 9)), ("b", (4, 4, 4)), ("c", (0, 5, 5)), ("d", (10, 10, 0))]
    rows.extend((str(i), (10, 10, 10)) for i in range(35))
    result = calculate(config, choices(rows), v=".75")
    assert result.ranking_q[:2] == ("c", "b")
    assert result.acceptable_advantage and not result.acceptable_stability
    assert result.compromise == ("c", "b")

    small_sample = calculate(config, choices(rows[:4] + rows[-1:]), v=".75")
    assert not small_sample.acceptable_advantage and not small_sample.acceptable_stability
    assert small_sample.compromise == ("c", "b", "a")


def test_ties_permutation_and_context_independence():
    config = criteria((1, 0), (Direction.MIN, Direction.MAX))
    sites = choices([("b", (2, 0)), ("a", (2, 1))])
    initial = calculate(config, sites)
    with localcontext(prec=4):
        reversed_result = calculate(config, sites[::-1])
    assert initial.compromise == reversed_result.compromise == ("a", "b")
    assert not initial.acceptable_advantage and initial.acceptable_stability
    assert initial.alternatives == reversed_result.alternatives[::-1]
    varied_weights = criteria((0, 1), (Direction.MIN, Direction.MAX))
    assert calculate(varied_weights, sites).compromise == ("a",)


@pytest.mark.parametrize("v", ["-0.1", "1.1", "NaN", "Infinity", "invalid"])
def test_invalid_strategy(v):
    with pytest.raises(ValueError):
        calculate(criteria((1,), (Direction.MAX,)), [], v=v)


def test_invalid_trapezoid_and_configuration():
    with pytest.raises(ValueError):
        Trapezoid(0, 2, 1, 3)
    with pytest.raises(ValueError):
        point("NaN")
    with pytest.raises(ValueError):
        aggregate([])
    with pytest.raises(ValueError):
        calculate([], [])
    for weight in (0, -1, 2):
        with pytest.raises(ValueError):
            calculate(criteria((weight,), (Direction.MAX,)), [])
    config = criteria((1,), (Direction.MAX,))
    with pytest.raises(ValueError):
        calculate(config * 2, [])
    with pytest.raises(ValueError):
        calculate(config, choices([("a", (1,)), ("a", (2,))]))
    with pytest.raises(ValueError):
        calculate(config, [Alternative("a", ())])
    with pytest.raises(ValueError):
        calculate(config, [Alternative("a", ((),))])
