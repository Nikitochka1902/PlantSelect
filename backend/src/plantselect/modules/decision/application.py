from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from hmac import compare_digest
import json
from secrets import token_urlsafe
from uuid import UUID, uuid4

from plantselect.decision_engine.fuzzy_vikor import ENGINE_VERSION
from plantselect.demo_examples import published_examples
from plantselect.messaging import Command, Event
from plantselect.modules.decision.calculation import build_calculation_input, calculate_sensitivity, calculate_snapshot
from plantselect.modules.decision.lifecycle import (
    DecisionOutput, GUEST_TTL, IdempotencyConflict, InvalidRecommendation, InvalidSensitivityScenario, Outcome,
    RecommendationNotFound, RerunSource, SNAPSHOT_VERSION, SensitivityRequiresRanking, SnapshotUnavailable,
)
from plantselect.modules.identity.application import token_hash


CONDITION_FIELDS = frozenset({
    "region_code", "climate_zone", "winter_min", "light_code", "soil_code", "ph",
    "moisture_code", "area", "height_limit", "width_limit",
})


def canonical_hash(document: dict) -> str:
    payload = json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CalculateRecommendation(Command):
    owner_id: UUID | None
    request: dict
    key: str | None = None


@dataclass(frozen=True)
class RerunRecommendation(Command):
    owner_id: UUID
    recommendation_id: UUID
    source: RerunSource
    key: str | None = None


class RecommendationService:
    def __init__(self, unit_of_work, snapshot_unit_of_work):
        self.unit_of_work = unit_of_work
        self.snapshot_unit_of_work = snapshot_unit_of_work

    def examples(self):
        with self.snapshot_unit_of_work() as uow:
            return published_examples(uow)

    def calculate(self, cmd, uow):
        if cmd.key is not None and cmd.owner_id is None:
            raise InvalidRecommendation("Idempotency-Key requires an authenticated buyer")
        request_hash = self._request_hash(cmd.key, {"type": "CALCULATE", "request": cmd.request})
        with self.unit_of_work() as lookup:
            existing = self._existing(lookup, cmd.owner_id, cmd.key, request_hash)
        if existing is not None:
            return existing
        snapshot = self._fresh_snapshot(cmd.request, cmd.owner_id)
        return self._persist(cmd, uow, snapshot, request_hash)

    def rerun(self, cmd, uow):
        request_hash = self._request_hash(cmd.key, {
            "type": "RERUN", "id": str(cmd.recommendation_id), "source": cmd.source.value,
        })
        with self.unit_of_work() as lookup:
            existing = self._existing(lookup, cmd.owner_id, cmd.key, request_hash)
        if existing is not None:
            return existing
        with self.unit_of_work() as lookup:
            previous = self._require(lookup.recommendations.get(cmd.recommendation_id, owner_id=cmd.owner_id))
        snapshot = self._verified_snapshot(previous)
        if cmd.source == RerunSource.SNAPSHOT:
            if previous["engine_version"] != ENGINE_VERSION:
                raise SnapshotUnavailable("Saved engine version is unavailable")
        else:
            snapshot = self._fresh_snapshot(snapshot["request"], cmd.owner_id, live=True)
        return self._persist(cmd, uow, snapshot, request_hash, previous_id=previous["id"], source=cmd.source)

    def get(self, recommendation_id, *, owner_id, token):
        with self.unit_of_work() as uow:
            row = self._find(uow, recommendation_id, owner_id, token)
            return self._view(row)

    def trace(self, recommendation_id, *, owner_id, token):
        with self.unit_of_work() as uow:
            row = self._find(uow, recommendation_id, owner_id, token)
        terms = row["snapshot"].get("input", {}).get("scaleValues", {}).get("weight", {})
        return dict(
            row["result"]["trace"], id=row["id"], snapshotHash=row["snapshot_hash"],
            snapshotVersion=row["snapshot_version"],
            weightTerms=sorted(terms, key=lambda code: (tuple(map(Decimal, terms[code])), code)),
        )

    def sensitivity(self, recommendation_id, *, owner_id, token, scenarios):
        with self.unit_of_work() as uow:
            row = self._find(uow, recommendation_id, owner_id, token)
        if row["outcome"] != Outcome.RANKED:
            raise SensitivityRequiresRanking("Sensitivity analysis requires at least two ranked alternatives")
        snapshot = self._verified_snapshot(row)
        if row["engine_version"] != ENGINE_VERSION:
            raise SnapshotUnavailable("Saved engine version is unavailable")
        results = {}
        for index, (v, weights) in scenarios.items():
            try:
                results[index] = calculate_sensitivity(snapshot["input"], v=v, weights=weights)
            except InvalidSensitivityScenario as error:
                results[index] = {"error": {
                    "code": error.code, "detail": str(error),
                    "fieldErrors": [{"field": error.field, "code": error.code}],
                }}
        return row["snapshot_hash"], results

    def history(self, owner_id, cursor, outcome, limit):
        with self.unit_of_work() as uow:
            repository = uow.recommendations
            position = self._require(repository.history_cursor(owner_id, cursor)) if cursor else None
            rows = repository.history(owner_id, position, outcome, limit + 1)
        return {
            "items": [
                {"id": row["id"], "startedAt": row["started_at"], "outcome": row["outcome"],
                 "provenance": row["provenance"], "setId": row["set_id"],
                 "replayedFrom": row["replayed_from"], "replaySource": row["replay_source"]}
                for row in rows[:limit]
            ],
            "nextCursor": rows[limit - 1]["id"] if len(rows) > limit else None,
        }

    def statistics(self):
        with self.unit_of_work() as uow:
            counts = uow.recommendations.statistics()
        return {"outcomes": {outcome: counts.get(outcome, 0) for outcome in Outcome}}

    def purge_expired(self):
        with self.unit_of_work() as uow:
            removed = uow.recommendations.purge_expired(limit=500)
            uow.commit()
            return removed

    def _fresh_snapshot(self, request, owner_id, *, live=False):
        with self.snapshot_unit_of_work() as uow:
            original = uow.assessments.get_set(UUID(request["setId"]))
            if original is None:
                raise RecommendationNotFound("Criterion set not found")
            selected = original
            if live and original["status"] != "PUBLISHED":
                published = uow.assessments.sets(original["category_id"], original["provenance"], None, 1)
                if not published:
                    raise SnapshotUnavailable("No current criterion set for this category and provenance")
                selected = published[0]
            conditions, settings, weights = self._effective_profile(uow, request, owner_id, original, live=live)
            offer_class = request.get("offerClass") or settings.get("offer_class")
            if not offer_class:
                raise InvalidRecommendation("An offer class is required")
            input_data = build_calculation_input(
                uow, set_id=selected["id"], mode=request["mode"], offer_class=offer_class,
                conditions=conditions, settings=settings, weights=weights, strategy=request.get("v"),
            )
        return {"request": request, "input": input_data}

    @staticmethod
    def _effective_profile(uow, request, owner_id, original, *, live):
        conditions = request.get("inline") or {}
        garden_id = UUID(request["gardenId"]) if request.get("gardenId") else None
        settings = {}
        weights = {}
        if request.get("preferenceId"):
            if owner_id is None:
                raise RecommendationNotFound("Preference profile not found")
            profile = uow.garden.preference(UUID(request["preferenceId"]), owner_id)
            if profile is None:
                raise RecommendationNotFound("Preference profile not found")
            if profile["set_id"] != original["id"]:
                preset_set = uow.assessments.get_set(profile["set_id"]) if live else None
                if preset_set is None or any(
                    preset_set[key] != original[key] for key in ("category_id", "provenance")
                ):
                    raise InvalidRecommendation("Preference profile uses a different criterion set")
            if garden_id is not None and garden_id != profile["garden_id"]:
                raise InvalidRecommendation("Preference profile belongs to a different garden")
            garden_id = profile["garden_id"]
            settings = dict(profile["settings"])
            weights.update(uow.garden.weights(profile["id"]))
        if garden_id is not None:
            garden = uow.garden.garden(garden_id, owner_id) if owner_id else None
            if garden is None:
                raise RecommendationNotFound("Garden profile not found")
            conditions = {name: garden[name] for name in CONDITION_FIELDS if name in garden}
        overrides = request.get("overrides") or {}
        settings.update(overrides.get("settings") or {})
        weights.update(overrides.get("weights") or {})
        return conditions, settings, weights

    def _persist(self, cmd, uow, snapshot, request_hash, *, previous_id=None, source=None):
        recommendation, trace = calculate_snapshot(snapshot["input"])
        config = snapshot["input"]["config"]
        public = dict(recommendation, setId=config["id"], provenance=config["provenance"])
        now = datetime.now(timezone.utc)
        token = token_urlsafe(32) if cmd.owner_id is None else None
        values = {
            "id": uuid4(), "owner_id": cmd.owner_id,
            "guest_token_hash": token_hash(token) if token is not None else None,
            "started_at": now, "expires_at": now + GUEST_TTL if token is not None else None,
            "outcome": public["outcome"], "engine_version": ENGINE_VERSION,
            "snapshot_version": SNAPSHOT_VERSION, "snapshot": snapshot,
            "snapshot_hash": canonical_hash(snapshot),
            "result": {"recommendation": public, "trace": trace},
            "client_request_key": cmd.key, "request_hash": request_hash,
            "replayed_from": previous_id, "replay_source": source,
        }
        row = uow.recommendations.add(values)
        if row is None:
            return self._existing(uow, cmd.owner_id, cmd.key, request_hash)
        uow.add_event(Event(
            "RecommendationCalculated", row["id"], 1,
            {"id": str(row["id"]), "outcome": row["outcome"], "engineVersion": ENGINE_VERSION,
             "alternatives": len(public["ranking"])},
            cmd.correlation_id, cmd.command_id,
        ))
        return DecisionOutput(self._view(row), guest_token=token)

    @staticmethod
    def _request_hash(key, request):
        return canonical_hash(request) if key is not None else None

    @staticmethod
    def _verified_snapshot(row):
        snapshot = row["snapshot"]
        if not compare_digest(canonical_hash(snapshot), row["snapshot_hash"]):
            raise SnapshotUnavailable("Saved calculation input failed its integrity check")
        if row["snapshot_version"] != SNAPSHOT_VERSION:
            raise SnapshotUnavailable("Saved calculation format is unavailable")
        return snapshot

    def _existing(self, uow, owner_id, key, request_hash):
        if key is None:
            return None
        row = uow.recommendations.by_key(owner_id, key)
        if row is None:
            return None
        if not compare_digest(row["request_hash"], request_hash):
            raise IdempotencyConflict("Idempotency-Key has already been used for another request")
        return DecisionOutput(self._view(row), created=False)

    def _find(self, uow, recommendation_id, owner_id, token):
        return self._require(uow.recommendations.get(
            recommendation_id, owner_id=owner_id,
            guest_token_hash=token_hash(token) if token else None,
        ))

    @staticmethod
    def _require(row):
        if row is None:
            raise RecommendationNotFound("Recommendation not found")
        return row

    @staticmethod
    def _view(row):
        return dict(
            row["result"]["recommendation"], id=row["id"], startedAt=row["started_at"],
            expiresAt=row["expires_at"], replayedFrom=row["replayed_from"],
            replaySource=row["replay_source"],
        )
