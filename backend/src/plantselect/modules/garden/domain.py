class GardenError(Exception):
    status = 400
    code = "GARDEN_ERROR"


class ProfileNotFound(GardenError):
    status = 404
    code = "PROFILE_NOT_FOUND"


class ProfileConflict(GardenError):
    status = 409
    code = "CONFLICT"


class InvalidWeights(GardenError):
    status = 422
    code = "INVALID_WEIGHTS"


def criterion_weights(overrides, criteria, weight_terms):
    """Validate overrides against the selected immutable version and its defaults."""
    criteria_by_code = {row["code"]: row for row in criteria}
    unknown = set(overrides) - criteria_by_code.keys()
    if unknown:
        raise InvalidWeights(f"Unknown criteria: {', '.join(sorted(unknown))}")

    stored = {}
    has_positive_weight = False
    for code, criterion in criteria_by_code.items():
        term = overrides.get(code, criterion["default_term_code"])
        if type(term) is int and term == 0:
            pass
        elif isinstance(term, str) and term in weight_terms:
            has_positive_weight |= weight_terms[term][3] > 0
        else:
            raise InvalidWeights(f"Weight {term!r} is unavailable for criterion {code}")
        if code in overrides:
            stored[criterion["id"]] = term
    if not has_positive_weight:
        raise InvalidWeights("At least one weight must be positive")
    return stored
