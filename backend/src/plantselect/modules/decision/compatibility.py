from collections.abc import Mapping
from decimal import Decimal
import re


PI = Decimal("3.141592653589793238462643383279503")


def normal_keys(values):
    """Normalize external camelCase object fields while preserving their values."""
    return {re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower(): value for key, value in values.items()}


def present(values, fields):
    return all(values.get(field) is not None for field in fields)


def interval(values, lower, upper):
    if not present(values, (lower, upper)):
        return None
    return Decimal(str(values[lower])), Decimal(str(values[upper]))


def site_level(value, preferred, allowed, *, numeric=False):
    """Return a rubric term or None when compatibility cannot be established."""
    if value is None or preferred is None or allowed is None:
        return None
    if numeric:
        value = Decimal(str(value))

        def contains(bounds):
            return Decimal(str(bounds[0])) <= value <= Decimal(str(bounds[1]))
    else:
        value = str(value).casefold()

        def contains(values):
            return value in {str(item).casefold() for item in values}
    return "VG" if contains(preferred) else "F" if contains(allowed) else "VP"


def light_level(characteristics, conditions):
    rules = normal_keys(characteristics.get("site_constraints") or {})
    return site_level(conditions.get("light_code"), rules.get("light_preferred"), rules.get("light_allowed"))


def soil_levels(characteristics, conditions):
    rules = normal_keys(characteristics.get("site_constraints") or {})
    return {
        factor: site_level(conditions.get(field), rules.get(f"{factor}_preferred"),
                           rules.get(f"{factor}_allowed"), numeric=factor == "ph")
        for factor, field in (("soil", "soil_code"), ("ph", "ph"), ("moisture", "moisture_code"))
    }


def worst_level(levels):
    values = tuple(levels)
    if not values or None in values:
        return None
    return min(values, key=("VP", "F", "VG").index)


def size_level(characteristics, desired):
    levels = []
    for axis in ("height", "width"):
        expected = desired.get(f"desired_{axis}")
        if expected is None:
            continue
        actual = interval(characteristics, f"{axis}_min", f"{axis}_max")
        if actual is None:
            levels.append(None)
            continue
        low, high = map(lambda value: Decimal(str(value)), expected)
        if low <= actual[0] <= actual[1] <= high:
            levels.append("VG")
        elif actual[1] >= low and actual[0] <= high:
            levels.append("F")
        else:
            levels.append("VP")
    return worst_level(levels)


def hard_constraints(characteristics: Mapping, conditions: Mapping, settings: Mapping):
    reasons = []
    if settings.get("require_winter"):
        winter = interval(characteristics, "winter_low", "winter_high")
        if winter is None:
            reasons.append("WINTER_UNKNOWN")
        elif Decimal(str(conditions["winter_min"])) < winter[1]:
            reasons.append("WINTER_LIMIT")
    for axis in ("height", "width"):
        limit = conditions.get(f"{axis}_limit")
        if limit is None:
            continue
        bounds = interval(characteristics, f"{axis}_min", f"{axis}_max")
        if bounds is None:
            reasons.append(f"{axis.upper()}_UNKNOWN")
        elif bounds[1] > Decimal(str(limit)):
            reasons.append(f"{axis.upper()}_LIMIT")
    if conditions.get("area") is not None:
        width = interval(characteristics, "width_min", "width_max")
        if width is None:
            reasons.append("AREA_UNKNOWN")
        elif PI * (width[1] / 2) ** 2 > Decimal(str(conditions["area"])):
            reasons.append("AREA_LIMIT")
    if settings.get("require_light"):
        level = light_level(characteristics, conditions)
        if level is None:
            reasons.append("LIGHT_UNKNOWN")
        elif level == "VP":
            reasons.append("LIGHT_INCOMPATIBLE")
    if settings.get("require_soil"):
        levels = soil_levels(characteristics, conditions).values()
        if "VP" in levels:
            reasons.append("SOIL_INCOMPATIBLE")
        elif None in levels:
            reasons.append("SOIL_UNKNOWN")
    if settings.get("purpose") is not None:
        purposes = (characteristics.get("site_constraints") or {}).get("purposes")
        if not purposes:
            reasons.append("PURPOSE_UNKNOWN")
        elif str(settings["purpose"]).casefold() not in {str(value).casefold() for value in purposes}:
            reasons.append("PURPOSE_INCOMPATIBLE")
    return reasons
