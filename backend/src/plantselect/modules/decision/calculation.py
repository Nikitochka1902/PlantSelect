from collections import defaultdict
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID

from plantselect.decision_engine.fuzzy_vikor import (
    ENGINE_VERSION, Alternative, Criterion, Direction, Trapezoid, calculate,
)
from plantselect.modules.catalog.domain import CatalogError, Conflict, RecordNotFound
from plantselect.modules.decision.compatibility import (
    hard_constraints, interval, light_level, normal_keys, present, size_level, soil_levels, worst_level,
)
from plantselect.modules.decision.lifecycle import InvalidSensitivityScenario, SnapshotUnavailable


RULES_VERSION = 1
SOIL_FIELDS = ("soil_code", "ph", "moisture_code")
EXPERT_CRITERIA = frozenset({"C3", "C5", "C6"})
RUBRIC_CRITERIA = frozenset({"C7", "C8", "C10"})
CHARACTERISTIC_CRITERIA = {
    "C2": ("winter_low", "winter_high"),
    "C4": ("bloom_days_low", "bloom_days_high"),
    "C9": ("effect_years_low", "effect_years_high"),
}


class InvalidDecisionInput(CatalogError):
    status = 422
    code = "INVALID_DECISION_INPUT"


def _portable(value):
    """JSON snapshot values preserve UUIDs, timestamps, and exact decimals."""
    if isinstance(value, (UUID, Decimal)):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {key: _portable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_portable(item) for item in value]
    return value


def _trapezoid(value):
    return [str(value.a), str(value.b), str(value.c), str(value.d)]


def _select_criteria(configuration, terms, weights, mode, conditions, settings):
    known = {item["code"] for item in configuration}
    if len(known) != len(configuration) or known - {"C1", *CHARACTERISTIC_CRITERIA, *EXPERT_CRITERIA, *RUBRIC_CRITERIA}:
        raise InvalidDecisionInput("Unsupported or duplicate criterion in the configuration")
    if unknown := weights.keys() - known:
        raise InvalidDecisionInput(f"Unknown criteria: {', '.join(sorted(unknown))}")
    available = {
        "C7": present(conditions, ("light_code",)),
        "C8": present(conditions, SOIL_FIELDS),
        "C10": settings.get("desired_height") is not None or settings.get("desired_width") is not None,
    }
    active = []
    disabled = []
    for item in configuration:
        code = item["code"]
        selected = weights.get(code) if mode != "SIMPLE" else None
        default_is_price = code == "C1" and settings.get("desired_price") is not None
        term = selected if selected is not None else "H" if default_is_price else item["default_term_code"]
        if term in (0, "0"):
            disabled.append({"code": code, "reason": "ZERO_WEIGHT"})
            continue
        if term not in terms:
            raise InvalidDecisionInput(f"Unknown weight term for {code}: {term}")
        weight = terms[term]
        if not any(weight):
            disabled.append({"code": code, "reason": "ZERO_WEIGHT"})
            continue
        if not available.get(code, True):
            if selected is not None:
                raise InvalidDecisionInput(f"Missing site inputs for positive weight: {code}")
            disabled.append({"code": code, "reason": "MISSING_USER_INPUT"})
            continue
        active.append({
            "code": code, "id": item["id"], "version": item["version"], "name": item["name"],
            "unit": item["unit"], "direction": item["direction"], "sourceKind": item["source_kind"],
            "weightTerm": term, "weight": weight,
        })
    if not active:
        raise InvalidDecisionInput("At least one applicable criterion must have a positive weight")
    return active, disabled


def _validate_hard_inputs(conditions, settings):
    for option, fields in (
        ("require_winter", ("winter_min",)),
        ("require_light", ("light_code",)),
        ("require_soil", SOIL_FIELDS),
    ):
        if settings.get(option) and not present(conditions, fields):
            raise InvalidDecisionInput(f"Missing inputs for {option}")


def _select_offer(offers, settings):
    if not offers:
        return None, "OFFER_CLASS_UNAVAILABLE"
    if settings.get("require_available", True):
        offers = [offer for offer in offers if offer["available"]]
        if not offers:
            return None, "OUT_OF_STOCK"
    if settings.get("max_budget") is not None:
        budget = Decimal(str(settings["max_budget"]))
        offers = [offer for offer in offers if offer["price"] <= budget]
        if not offers:
            return None, "ABOVE_BUDGET"
    return min(offers, key=lambda offer: (offer["price"], offer["id"])), None


def _rating(code, characteristics, offer, conditions, settings, rating_terms):
    if code == "C1":
        price = offer["price"]
        return [[price] * 4], None
    if code in CHARACTERISTIC_CRITERIA:
        limits = interval(characteristics, *CHARACTERISTIC_CRITERIA[code])
        if limits is None:
            return None, None
        low, high = limits
        if code == "C2":
            low, high = -high, -low
        return [[low, low, high, high]], None
    if code == "C7":
        level = light_level(characteristics, conditions)
        detail = {"light": level}
    elif code == "C8":
        detail = soil_levels(characteristics, conditions)
        level = worst_level(detail.values())
    elif code == "C10":
        level = size_level(characteristics, settings)
        detail = {
            axis: size_level(characteristics, {f"desired_{axis}": settings.get(f"desired_{axis}")})
            for axis in ("height", "width") if settings.get(f"desired_{axis}") is not None
        }
    else:
        raise InvalidDecisionInput(f"Criterion {code} cannot be evaluated")
    if level is None:
        return None, None
    return [rating_terms[level]], {"term": level, "components": detail}


def _expert_rating(rows, expert_ids):
    distinct = {row["expert_id"] for row in rows}
    ordinal_range = [min(x["ordinal"] for x in rows), max(x["ordinal"] for x in rows)] if rows else None
    context = {
        "expected": len(expert_ids), "received": len(distinct),
        "ordinalRange": ordinal_range,
        "disagreement": ordinal_range is not None and ordinal_range[1] - ordinal_range[0] >= 3,
    }
    complete = len(rows) == len(expert_ids) >= 2 and distinct == expert_ids
    ratings = [row["value"] for row in rows] if complete else None
    return ratings, context


def _strategy(mode, strategy):
    if mode == "SIMPLE" or strategy is None:
        return Decimal("0.5")
    try:
        value = Decimal(str(strategy))
    except InvalidOperation as error:
        raise InvalidDecisionInput("v must be a decimal in [0, 1]") from error
    if not value.is_finite() or not 0 <= value <= 1:
        raise InvalidDecisionInput("v must be in [0, 1]")
    return value


def _offer_view(offer):
    return {
        "id": offer["id"], "sku": offer["sku"], "classCode": offer["class_code"],
        "containerL": offer["container_l"], "ageGroup": offer["age_group"],
        "price": offer["price"], "currency": "RUB", "available": offer["available"],
        "observedAt": offer["observed_at"], "source": offer["source"],
    }


def _plant_input(plant, *, expert_ratings, expert_ids, active, conditions, settings, rating_terms):
    plant_id = plant["id"]
    properties = plant["characteristics"] or {}
    offer, offer_rejection = _select_offer(plant["offers"], settings)
    base = {"plantId": plant_id, "plantLabel": plant["trade_name"] or plant["cultivar"]}
    hard_rejections = hard_constraints(properties, conditions, settings)
    if offer_rejection is not None:
        hard_rejections.insert(0, offer_rejection)
    base["offer"] = _offer_view(offer) if offer is not None else None
    if hard_rejections:
        return dict(base, reasons=[{"code": code} for code in hard_rejections]), False
    values = {}
    diagnostics = {}
    reasons = []
    for criterion in active:
        code = criterion["code"]
        if code in EXPERT_CRITERIA:
            ratings, detail = _expert_rating(expert_ratings[plant_id, criterion["id"]], expert_ids)
            missing = "EXPERT_PANEL_INCOMPLETE"
        else:
            ratings, detail = _rating(code, properties, offer, conditions, settings, rating_terms)
            missing = "CRITERION_VALUE_UNKNOWN"
        if detail is not None:
            diagnostics[code] = detail
        if ratings is None:
            reasons.append({"code": missing, "criterion": code})
        else:
            values[code] = ratings
    if reasons:
        return dict(base, reasons=reasons, diagnostics=diagnostics), False
    return dict(base, ratings=values, diagnostics=diagnostics), True


def build_calculation_input(
    uow, *, set_id: UUID, mode: str, offer_class: str, conditions: Mapping,
    settings: Mapping, weights: Mapping, strategy: Decimal | None = None,
):
    """Read the current decision inputs and prepare an immutable, replayable matrix."""
    if mode not in {"SIMPLE", "ADVANCED", "RESEARCH"}:
        raise InvalidDecisionInput("Unsupported recommendation mode")
    strategy = _strategy(mode, strategy)
    conditions, settings = normal_keys(conditions), normal_keys(settings)
    _validate_hard_inputs(conditions, settings)
    assessments = uow.assessments
    config = assessments.get_set(set_id)
    if config is None:
        raise RecordNotFound("Criterion set not found")
    if config["status"] != "PUBLISHED":
        raise Conflict("The criterion set is retired")
    if config["provenance"] == "DEMO" and mode != "RESEARCH":
        raise InvalidDecisionInput("A DEMO configuration requires RESEARCH mode")
    category = uow.catalog.category(config["category_id"])
    if category is None or not category["active"]:
        raise RecordNotFound("Active category not found")

    configuration = assessments.set_criteria(set_id)
    weight_terms = {row["code"]: row["value"] for row in assessments.terms(config["weight_scale_id"])}
    active, disabled = _select_criteria(configuration, weight_terms, weights, mode, conditions, settings)
    rating_scales = {item["assessment_scale_id"] for item in configuration
                     if item["assessment_scale_id"] is not None}
    if len(rating_scales) > 1:
        raise InvalidDecisionInput("The configuration uses inconsistent rating scales")
    rating_scale_id = next(iter(rating_scales), None)
    rating_terms = ({row["code"]: row["value"] for row in assessments.terms(rating_scale_id)}
                    if rating_scale_id is not None else {})
    active_codes = {item["code"] for item in active}
    if active_codes & RUBRIC_CRITERIA and not {"VP", "F", "VG"} <= rating_terms.keys():
        raise InvalidDecisionInput("No complete compatibility rating scale is available")
    if active_codes & EXPERT_CRITERIA and rating_scale_id is None:
        raise InvalidDecisionInput("No rating scale is associated with the expert criteria")
    plants = uow.catalog.decision_candidates(config["category_id"], offer_class)
    offer_classes = {(offer["container_l"], offer["age_group"])
                     for plant in plants for offer in plant["offers"]}
    if len(offer_classes) > 1:
        raise InvalidDecisionInput("Offer class has inconsistent container volume or age group")

    expert_ids = assessments.active_experts(panel_id=config["panel_id"])
    panel_rows = assessments.panel_ratings(
        set_id=set_id, plant_ids=[row["id"] for row in plants], expert_ids=expert_ids,
        provenance=config["provenance"],
    )
    panel_ratings = defaultdict(list)
    for row in panel_rows:
        panel_ratings[row["plant_id"], row["criterion_id"]].append(row)
    included, excluded = [], []
    for plant in plants:
        entry, eligible = _plant_input(
            plant, expert_ratings=panel_ratings, expert_ids=expert_ids,
            active=active, conditions=conditions, settings=settings, rating_terms=rating_terms,
        )
        (included if eligible else excluded).append(entry)
    return _portable({
        "engineVersion": ENGINE_VERSION, "rulesVersion": RULES_VERSION, "mode": mode, "v": strategy,
        "offerClass": offer_class, "conditions": conditions, "settings": settings, "weightTerms": weights,
        "config": {
            "id": config["id"], "version": config["version"], "categoryId": config["category_id"],
            "panelId": config["panel_id"], "provenance": config["provenance"],
            "weightScaleId": config["weight_scale_id"], "ratingScaleId": rating_scale_id,
        },
        "criteria": active, "disabledCriteria": disabled, "scaleValues": {
            "weight": weight_terms, "rating": rating_terms,
        },
        "alternatives": included, "excluded": excluded,
        "catalogEvidence": plants,
        "panelEvidence": {"activeExpertIds": sorted(expert_ids), "reviews": panel_rows},
    })


def _evaluate(calculation_input):
    if calculation_input["engineVersion"] != ENGINE_VERSION:
        raise SnapshotUnavailable("The snapshot was created with an unsupported Fuzzy VIKOR engine version")
    raw_criteria = calculation_input["criteria"]
    criteria = [
        Criterion(row["code"], Direction(row["direction"]), [Trapezoid(*row["weight"])])
        for row in raw_criteria
    ]
    rows = calculation_input["alternatives"]
    raw_by_id = {row["plantId"]: row for row in rows}
    alternatives = [
        Alternative(row["plantId"], [
            [Trapezoid(*rating) for rating in row["ratings"][criterion.id]]
            for criterion in criteria
        ])
        for row in rows
    ]
    calculation = calculate(criteria, alternatives, v=calculation_input["v"])
    scores = {entry.id: entry for entry in calculation.alternatives}
    rank_s = {plant_id: rank for rank, plant_id in enumerate(calculation.ranking_s, 1)}
    rank_r = {plant_id: rank for rank, plant_id in enumerate(calculation.ranking_r, 1)}
    ranking = [
        {"plantId": plant_id, "plantLabel": raw_by_id[plant_id]["plantLabel"], "offer": raw_by_id[plant_id]["offer"],
         "rankQ": rank, "rankS": rank_s[plant_id], "rankR": rank_r[plant_id],
         "s": str(scores[plant_id].s), "r": str(scores[plant_id].r), "q": str(scores[plant_id].q)}
        for rank, plant_id in enumerate(calculation.ranking_q, 1)
    ]
    metadata = {
        "mode": calculation_input["mode"], "setId": calculation_input["config"]["id"],
        "provenance": calculation_input["config"]["provenance"],
    }
    result = {
        **metadata, "outcome": calculation.outcome.value, "ranking": ranking,
        "compromise": list(calculation.compromise), "excluded": calculation_input["excluded"],
        "traceAvailable": True,
    }
    return result, calculation, raw_by_id


def calculate_snapshot(calculation_input):
    """Run Fuzzy VIKOR from a materialized input without reading or mutating storage."""
    result, calculation, raw_by_id = _evaluate(calculation_input)
    matrix = []
    for alternative in calculation.alternatives:
        diagnostics = raw_by_id[alternative.id]["diagnostics"]
        for index, criterion in enumerate(calculation.criteria):
            cell = {
                "plantId": alternative.id, "criterion": criterion.id,
                "aggregated": _trapezoid(alternative.fuzzy_ratings[index]),
                "crisp": alternative.ratings[index], "loss": alternative.losses[index],
            }
            if criterion.id in diagnostics:
                cell["diagnostics"] = diagnostics[criterion.id]
            matrix.append(cell)
    trace = _portable({
        **{key: result[key] for key in ("mode", "setId", "provenance")},
        "engineVersion": ENGINE_VERSION, "rulesVersion": calculation_input["rulesVersion"],
        "config": calculation_input["config"], "v": calculation.v,
        "weights": {row.id: row.weight for row in calculation.criteria},
        "criteria": calculation_input["criteria"], "disabledCriteria": calculation_input["disabledCriteria"],
        "matrix": matrix, "offerClass": calculation_input["offerClass"],
        "extrema": {row.id: {"best": row.best, "worst": row.worst} for row in calculation.criteria},
        "checks": {"acceptableAdvantage": calculation.acceptable_advantage,
                   "acceptableStability": calculation.acceptable_stability, "dq": calculation.dq},
        "rankings": {"s": list(calculation.ranking_s), "r": list(calculation.ranking_r),
                     "q": list(calculation.ranking_q)},
        "warnings": list(calculation.warnings), "excluded": result["excluded"],
    })
    return result, trace


def calculate_sensitivity(calculation_input, *, v, weights):
    """Reweight existing columns while preserving the original alternatives and ratings."""
    criteria = calculation_input["criteria"]
    terms = calculation_input["scaleValues"]["weight"]
    if inactive := weights.keys() - {row["code"] for row in criteria}:
        code = min(inactive)
        raise InvalidSensitivityScenario(f"weights.{code}", "INACTIVE_CRITERION", f"{code} is not active in the snapshot")
    for code, term in weights.items():
        if term != 0 and term not in terms:
            raise InvalidSensitivityScenario(f"weights.{code}", "UNKNOWN_WEIGHT_TERM", f"Unknown weight term for {code}")

    variant_criteria = []
    for row in criteria:
        if row["code"] not in weights:
            variant_criteria.append(row)
            continue
        term = weights[row["code"]]
        weight = ("0", "0", "0", "0") if term == 0 else terms[term]
        variant_criteria.append(dict(row, weightTerm=term, weight=weight))
    if not any(Decimal(value) for row in variant_criteria for value in row["weight"]):
        raise InvalidSensitivityScenario("weights", "ALL_ZERO_WEIGHTS", "At least one weight must be positive")

    strategy = calculation_input["v"] if v is None else v
    result, _, _ = _evaluate(dict(calculation_input, v=strategy, criteria=variant_criteria))
    return {
        "v": str(strategy), "weights": {row["code"]: row["weightTerm"] for row in variant_criteria},
        "ranking": result["ranking"], "compromise": result["compromise"],
    }
