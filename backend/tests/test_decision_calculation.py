from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
import json
from types import SimpleNamespace
from uuid import UUID

import pytest

from plantselect.modules.decision.calculation import (
    InvalidDecisionInput, build_calculation_input, calculate_snapshot,
)
from plantselect.modules.decision.compatibility import hard_constraints, size_level, soil_levels, worst_level


def identifier(value):
    return UUID(int=value)


PROPERTY_SOURCE = "Synthetic integration evidence"
ATTRIBUTES = {
    "source": PROPERTY_SOURCE,
    "observed_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
    "height_min": Decimal("0.8"), "height_max": Decimal("1.2"),
    "width_min": Decimal("1"), "width_max": Decimal("1.5"),
    "winter_low": Decimal("-35"), "winter_high": Decimal("-30"),
    "bloom_days_low": 50, "bloom_days_high": 70,
    "effect_years_low": Decimal("1.5"), "effect_years_high": Decimal("2.5"),
    "site_constraints": {
        "light_preferred": ["SUN"], "light_allowed": ["SUN", "PARTIAL_SHADE"],
        "soil_preferred": ["LOAM"], "soil_allowed": ["LOAM", "CLAY"],
        "ph_preferred": ["5", "6"], "ph_allowed": ["4", "7"],
        "moisture_preferred": ["NORMAL"], "moisture_allowed": ["NORMAL", "WET"],
        "purposes": ["HEDGE"],
    },
}
CONDITIONS = {
    "lightCode": "PARTIAL_SHADE", "soilCode": "LOAM", "ph": "7", "moistureCode": "NORMAL",
    "winterMin": "-30", "heightLimit": "1.2", "widthLimit": "1.5", "area": "2",
}


def test_site_rubrics_use_closed_intervals_and_worst_supplied_axis():
    attributes = deepcopy(ATTRIBUTES)
    conditions = {"light_code": "PARTIAL_SHADE", "soil_code": "LOAM", "ph": "7", "moisture_code": "NORMAL"}
    levels = soil_levels(attributes, conditions)
    assert levels == {"soil": "VG", "ph": "F", "moisture": "VG"}
    assert worst_level(levels.values()) == "F"
    assert size_level(attributes, {"desired_width": ["1.5", "2"]}) == "F"
    assert size_level(attributes, {"desired_width": ["0", "2"], "desired_height": ["0", "0.5"]}) == "VP"
    attributes["width_max"] = None
    assert size_level(attributes, {"desired_width": ["1", "2"]}) is None
    assert worst_level(["VG", None]) is None


def test_hard_filters_distinguish_unknown_from_confirmed_mismatch():
    conditions = {
        "winter_min": "-31", "height_limit": "1.2", "area": "1.75", "light_code": "SHADE",
        "soil_code": "CLAY", "ph": "7", "moisture_code": "NORMAL",
    }
    settings = {"require_winter": True, "require_light": True, "require_soil": True, "purpose": "hedge"}
    assert hard_constraints(ATTRIBUTES, conditions, settings) == [
        "WINTER_LIMIT", "AREA_LIMIT", "LIGHT_INCOMPATIBLE",
    ]
    assert hard_constraints({}, conditions, settings) == [
        "WINTER_UNKNOWN", "HEIGHT_UNKNOWN", "AREA_UNKNOWN", "LIGHT_UNKNOWN", "SOIL_UNKNOWN", "PURPOSE_UNKNOWN",
    ]


def _offer(identity, price, available=True):
    return {
        "id": identifier(identity), "sku": str(identity), "price": Decimal(price),
        "class_code": "C3-Y2", "container_l": Decimal(3), "age_group": "Y2",
        "available": available, "observed_at": ATTRIBUTES["observed_at"], "source": PROPERTY_SOURCE,
    }


def _plant(identity, offers, *, characteristics=None):
    return {
        "id": identifier(identity), "trade_name": None, "cultivar": f"Test {identity}",
        "offers": offers, "characteristics": ATTRIBUTES if characteristics is None else characteristics,
    }


def _input(plants, *, mode="ADVANCED", provenance="REAL", weights=None, reviews=None,
           conditions=None, settings=None):
    criterion_rows = [
        {"code": f"C{i}", "id": identifier(100 + i), "version": 1, "name": f"C{i}",
         "direction": "MIN" if i in (1, 5, 9) else "MAX", "unit": None,
         "source_kind": "EXPERT" if i in (3, 5, 6) else "EXACT", "default_term_code": "M",
         "assessment_scale_id": identifier(302) if i in (3, 5, 6) else None}
        for i in range(1, 11)
    ]
    term_rows = {
        "M": ["0.4", "0.5", "0.5", "0.6"], "H": ["0.7", "0.8", "0.8", "0.9"],
        "VP": ["0", "0", "0.1", "0.2"], "F": ["0.4", "0.5", "0.5", "0.6"],
        "VG": ["0.8", "0.9", "1", "1"],
    }
    fake_catalog = SimpleNamespace(
        category=lambda _: {"active": True},
        decision_candidates=lambda _category, _offer_class: plants,
    )
    fake_assessments = SimpleNamespace(
        get_set=lambda _: {
            "id": identifier(300), "version": 1, "category_id": identifier(301),
            "status": "PUBLISHED", "provenance": provenance,
            "panel_id": identifier(303), "weight_scale_id": identifier(304),
        },
        set_criteria=lambda _: criterion_rows,
        terms=lambda _: [{"code": key, "value": list(map(Decimal, values))}
                         for key, values in term_rows.items()],
        active_experts=lambda **_: {identifier(401), identifier(402)},
        panel_ratings=lambda **_: reviews or [],
    )
    return build_calculation_input(
        SimpleNamespace(catalog=fake_catalog, assessments=fake_assessments),
        set_id=identifier(300), mode=mode, offer_class="C3-Y2", conditions=conditions or {},
        settings=settings or {}, weights=weights or {}, strategy=Decimal("0.65"),
    )


def test_budget_stock_eligibility_and_criterion_values_are_frozen_in_snapshot():
    weighted = {"C3": 0, "C5": "0", "C6": 0}
    plants = [
        _plant(1, [_offer(12, "600"), _offer(11, "600"), _offer(10, "500", False)]),
        _plant(2, [_offer(13, "800")]),
        _plant(3, [_offer(14, "300", False)]),
        _plant(4, [_offer(15, "450")], characteristics={}),
        _plant(5, [_offer(16, "550")]),
    ]
    snapshot = _input(
        plants, conditions=CONDITIONS, weights=weighted,
        settings={"maxBudget": "700", "desiredWidth": ["0.5", "1.5"], "requireWinter": True},
    )
    mapped = {row["plantId"]: row for row in snapshot["alternatives"]}
    first = mapped[str(identifier(1))]
    assert first["offer"]["id"] == str(identifier(11))
    assert first["ratings"]["C2"] == [["30", "30", "35", "35"]]
    assert first["diagnostics"]["C7"]["term"] == first["diagnostics"]["C8"]["term"] == "F"
    assert first["diagnostics"]["C10"]["term"] == "VG"
    result, trace = calculate_snapshot(json.loads(json.dumps(snapshot, allow_nan=False)))
    assert result["ranking"][0]["plantId"] == str(identifier(5))
    assert [row["reasons"][0]["code"] for row in result["excluded"]] == [
        "ABOVE_BUDGET", "OUT_OF_STOCK", "WINTER_UNKNOWN",
    ]
    assert trace["v"] == "0.65"
    assert len(trace["matrix"]) == 2 * 7
    canonical = json.dumps((result, trace), sort_keys=True, ensure_ascii=False)
    for _ in range(100):
        assert json.dumps(calculate_snapshot(snapshot), sort_keys=True, ensure_ascii=False) == canonical


def test_expert_completeness_disagreement_and_public_redaction():
    weights = {f"C{i}": "0" for i in range(1, 11) if i != 3}
    first = {
        "plant_id": identifier(1), "criterion_id": identifier(103),
        "expert_id": identifier(401), "ordinal": 0, "value": [Decimal(0)] * 4,
        "comment": "private link to researcher",
    }
    reviews = [first, dict(first, expert_id=identifier(402), ordinal=6, value=[Decimal(1)] * 4),
               dict(first, plant_id=identifier(2))]
    snapshot = _input([_plant(1, [_offer(11, "500")]), _plant(2, [_offer(12, "500")])],
                      mode="RESEARCH", provenance="DEMO", weights=weights, reviews=reviews)
    result, trace = calculate_snapshot(snapshot)
    assert result["outcome"] == "SINGLE"
    assert result["provenance"] == "DEMO"
    assert result["excluded"][0]["reasons"] == [{"code": "EXPERT_PANEL_INCOMPLETE", "criterion": "C3"}]
    assert trace["matrix"][0]["diagnostics"]["disagreement"] is True
    assert trace["matrix"][0]["diagnostics"]["ordinalRange"] == [0, 6]
    assert "private link" not in json.dumps((result, trace))
    assert "private link" in json.dumps(snapshot)


def test_modes_and_input_errors():
    with pytest.raises(InvalidDecisionInput, match="Missing site inputs"):
        _input([], weights={"C7": "H"})
    with pytest.raises(InvalidDecisionInput, match="positive weight"):
        _input([], weights={f"C{i}": 0 for i in range(1, 11)})
    with pytest.raises(InvalidDecisionInput, match="RESEARCH"):
        _input([], provenance="DEMO")
    with pytest.raises(InvalidDecisionInput, match="require_winter"):
        _input([], settings={"requireWinter": True})
    inconsistent = dict(_offer(12, "500"), container_l=Decimal(5))
    with pytest.raises(InvalidDecisionInput, match="inconsistent"):
        _input([_plant(1, [_offer(11, "500"), inconsistent])])
    snapshot = _input([], mode="SIMPLE", weights={"C7": "H"}, settings={"desiredPrice": "500"})
    result, trace = calculate_snapshot(snapshot)
    assert result["outcome"] == "EMPTY" and trace["v"] == "0.5"
    assert {row["code"] for row in trace["disabledCriteria"]} == {"C7", "C8", "C10"}
    assert trace["criteria"][0]["weightTerm"] == "H"
