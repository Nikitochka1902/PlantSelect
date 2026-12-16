from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import text

from test_catalog_assessment import BASE, admin, client_for, hydrangeas, login, register


RUNS = f"{BASE}/recommendations"
OFFER_CLASS = "C3-Y2"
SOURCE = "Synthetic integration fixture (DEMO)"
OBSERVED_AT = "2026-01-15T12:00:00Z"


@dataclass(frozen=True)
class DemoCatalog:
    settings: object
    admin_client: object
    admin_headers: dict
    set_id: str
    plant_ids: dict[str, str]
    expert: object
    expert_headers: dict
    beta_assessment_id: str
    expert_ids: tuple[str, str]


def value(response, status):
    assert response.status_code == status, response.text
    return response.json()


def offer(sku, price, *, available=True, offer_class=OFFER_CLASS, liters=3):
    return {
        "sku": sku,
        "classCode": offer_class,
        "containerL": liters,
        "ageGroup": "Y2",
        "price": str(price),
        "available": available,
        "observedAt": OBSERVED_AT,
        "source": SOURCE,
    }


@pytest.fixture
def demo_catalog(database):
    settings, _, _ = database
    with ExitStack() as stack:
        supervisor = stack.enter_context(client_for(settings))
        experts = [stack.enter_context(client_for(settings)) for _ in range(2)]
        _, supervisor_headers = admin(supervisor, settings)
        category_id = hydrangeas(supervisor)
        expert_ids = []
        expert_headers = []
        for index, expert in enumerate(experts):
            email = f"recommendation-expert-{index}@example.org"
            user = register(expert, email)
            expert_ids.append(user["id"])
            value(supervisor.patch(
                f"{BASE}/users/{user['id']}/roles",
                json={"roles": ["EXPERT"], "expectedVersion": 1},
                headers=supervisor_headers,
            ), 200)
            expert_headers.append(login(expert, email))

        panel = value(supervisor.post(
            f"{BASE}/criteria/sets",
            json={"categoryId": category_id, "provenance": "DEMO", "expertIds": expert_ids},
            headers=supervisor_headers,
        ), 201)
        criterion = next(item for item in panel["criteria"] if item["code"] == "C3")

        data = {
            "Alpha": [
                offer("ALPHA-A", 1200), offer("ALPHA-B", 950),
                offer("ALPHA-SOLD", 1, available=False),
                offer("ALPHA-C1", 85, offer_class="C1-Y2", liters=1),
            ],
            "Beta": [offer("BETA-A", 1300)],
            "Over budget": [offer("BUDGET-A", 2400)],
            "Incomplete panel": [offer("PANEL-A", 1100)],
            "Unknown winter limit": [offer("WINTER-A", 1100)],
        }
        plant_ids = {}
        for label, offers in data.items():
            plant = value(supervisor.post(
                f"{BASE}/plants",
                json={"categoryId": category_id, "species": "Hydrangea paniculata",
                      "cultivar": f"Test {label}", "source": SOURCE},
                headers=supervisor_headers,
            ), 201)
            plant_ids[label] = plant["id"]
            characteristics = {"source": SOURCE, "observedAt": OBSERVED_AT}
            if label != "Unknown winter limit":
                characteristics.update(winterLow="-29", winterHigh="-23")
            value(supervisor.patch(
                f"{BASE}/plants/{plant['id']}",
                json={"expectedVersion": plant["version"], "status": "ACTIVE",
                      "characteristics": characteristics, "offers": offers},
                headers=supervisor_headers,
            ), 200)

        beta_assessment_id = None
        for label in ("Alpha", "Beta", "Incomplete panel"):
            for index, expert in enumerate(experts):
                if label == "Incomplete panel" and index == 1:
                    continue
                evaluation = value(expert.post(
                    f"{BASE}/expert-assessments",
                    json={"setId": panel["id"], "plantId": plant_ids[label],
                          "criterionVersionId": criterion["id"],
                          "scaleVersionId": criterion["assessmentScaleId"],
                          "term": "F", "source": SOURCE, "comment": "Reference synthetic score"},
                    headers=expert_headers[index],
                ), 201)
                if label == "Beta" and index == 0:
                    beta_assessment_id = evaluation["id"]

        yield DemoCatalog(
            settings, supervisor, supervisor_headers, panel["id"], plant_ids,
            experts[0], expert_headers[0], beta_assessment_id, tuple(expert_ids),
        )


def run_settings():
    return {"maxBudget": "2000", "requireAvailable": True, "requireWinter": True}


def run_weights():
    weights = {f"C{i}": 0 for i in range(1, 11)}
    return dict(weights, C1="H", C3="M")


def guest_input(catalog):
    return {
        "mode": "RESEARCH",
        "setId": catalog.set_id,
        "offerClass": OFFER_CLASS,
        "inline": {"winterMin": "-20"},
        "overrides": {"settings": run_settings(), "weights": run_weights()},
    }


def matrix(trace):
    return {(entry["plantId"], entry["criterion"]): entry for entry in trace["matrix"]}


def assert_catalog_ranking(result, catalog):
    alpha, beta = catalog.plant_ids["Alpha"], catalog.plant_ids["Beta"]
    assert result["outcome"] == "RANKED"
    assert result["provenance"] == "DEMO"
    assert [(row["plantId"], row["rankQ"]) for row in result["ranking"]] == [(alpha, 1), (beta, 2)]
    assert result["compromise"] == [alpha]
    assert result["traceAvailable"]
    excluded = {item["plantId"]: item["reasons"] for item in result["excluded"]}
    assert {reason["code"] for reason in excluded[catalog.plant_ids["Over budget"]]} == {"ABOVE_BUDGET"}
    assert {reason["code"] for reason in excluded[catalog.plant_ids["Unknown winter limit"]]} == {"WINTER_UNKNOWN"}
    assert excluded[catalog.plant_ids["Incomplete panel"]] == [{"code": "EXPERT_PANEL_INCOMPLETE", "criterion": "C3"}]


def test_guest_token_ranking_privacy_and_expiry(database, demo_catalog):
    settings, engine, _ = database
    with client_for(settings) as guest:
        data = guest_input(demo_catalog)
        assert guest.post(RUNS, json=dict(data, mode="ADVANCED")).status_code == 422
        response = guest.post(RUNS, json=data)
        result = value(response, 201)
        assert_catalog_ranking(result, demo_catalog)
        token = response.headers["X-Recommendation-Token"]
        assert token and token not in response.text
        headers = {"X-Recommendation-Token": token}
        url = f"{RUNS}/{result['id']}"
        assert guest.get(url).status_code == 404
        assert guest.get(f"{url}/trace", headers={"X-Recommendation-Token": "unknown"}).status_code == 404
        assert value(guest.get(url, headers=headers), 200) == result
        trace_response = guest.get(f"{url}/trace", headers=headers)
        trace = value(trace_response, 200)
        assert all(expert_id not in trace_response.text for expert_id in demo_catalog.expert_ids)
        alpha = demo_catalog.plant_ids["Alpha"]
        price = matrix(trace)[alpha, "C1"]
        assert Decimal(price["crisp"]) == Decimal(950)
        assert all(Decimal(item) == Decimal(950) for item in price["aggregated"])
        assert guest.post(RUNS, json=data, headers={"Idempotency-Key": str(uuid4())}).status_code == 422
        another = guest.post(RUNS, json=data)
        fresh = value(another, 201)
        with engine.begin() as connection:
            token_hash, lifetime = connection.execute(text(
                "SELECT guest_token_hash, expires_at - started_at "
                "FROM decision_sessions WHERE id = CAST(:id AS uuid)"
            ), {"id": result["id"]}).one()
            assert token_hash == sha256(token.encode()).hexdigest()
            assert lifetime == timedelta(hours=24)
            connection.execute(text(
                "UPDATE decision_sessions SET started_at = now() - interval '25 hours', "
                "expires_at = now() - interval '1 hour' WHERE id = CAST(:id AS uuid)"
            ), {"id": result["id"]})
        assert guest.get(url, headers=headers).status_code == 404
        assert guest.get(f"{url}/trace", headers=headers).status_code == 404
        assert guest.post(f"{url}/sensitivity", json={"scenarios": [{"v": 0}]}, headers=headers).status_code == 404
        assert guest.get(RUNS).status_code == 401
        guest.app.state.recommendations.purge_expired()
        with engine.connect() as connection:
            assert connection.scalar(text(
                "SELECT count(*) FROM decision_sessions WHERE id = CAST(:id AS uuid)"
            ), {"id": result["id"]}) == 0
        fresh_token = another.headers["X-Recommendation-Token"]
        assert guest.get(f"{RUNS}/{fresh['id']}", headers={"X-Recommendation-Token": fresh_token}).status_code == 200
        stats = f"{BASE}/admin/recommendations/statistics"
        assert guest.get(stats).status_code == 401
        assert value(demo_catalog.admin_client.get(stats), 200)["outcomes"] == {
            "EMPTY": 0, "SINGLE": 0, "RANKED": 1,
        }


def test_sensitivity_guest_batch_is_frozen_and_validates_each_scenario(database, demo_catalog):
    settings, engine, _ = database
    with client_for(settings) as guest:
        response = guest.post(RUNS, json=guest_input(demo_catalog))
        original = value(response, 201)
        url = f"{RUNS}/{original['id']}"
        headers = {"X-Recommendation-Token": response.headers["X-Recommendation-Token"]}
        trace = value(guest.get(f"{url}/trace", headers=headers), 200)
        assert {"L", "M", "H"} <= set(trace["weightTerms"])

        payload = {"scenarios": [
            {"v": trace["v"]}, {"v": 0}, {"v": 1, "weights": {"C1": "0"}},
            {"v": "1.1"}, {"weights": {"C1": 0, "C3": 0}},
            {"weights": {"C2": "L"}}, {"weights": {"C1": "UNKNOWN"}},
        ]}
        assert guest.post(f"{url}/sensitivity", json=payload).status_code == 404
        for scenarios in ([], [{"v": 1}] * 51):
            assert guest.post(f"{url}/sensitivity", json={"scenarios": scenarios}, headers=headers).status_code == 422
        response = guest.post(f"{url}/sensitivity", json=payload, headers=headers)
        batch = value(response, 200)
        assert response.headers["Cache-Control"] == "no-store"
        assert batch["id"] == original["id"] and batch["snapshotHash"] == trace["snapshotHash"]
        scenarios = batch["scenarios"]
        assert [row["index"] for row in scenarios] == list(range(len(payload["scenarios"])))
        baseline, start, modified = scenarios[:3]
        assert baseline["ranking"] == original["ranking"]
        assert baseline["compromise"] == original["compromise"]
        assert baseline["weights"] == {"C1": "H", "C3": "M"}
        assert start["v"] == "0" and modified["v"] == "1"
        assert modified["weights"] == {"C1": 0, "C3": "M"}
        assert all(Decimal(row["s"]) == Decimal(row["q"]) == 0 for row in modified["ranking"])
        assert {row["plantId"] for row in modified["ranking"]} == {row["plantId"] for row in original["ranking"]}
        assert [row["error"]["code"] for row in scenarios[3:]] == [
            "INVALID_SCENARIO", "ALL_ZERO_WEIGHTS", "INACTIVE_CRITERION", "UNKNOWN_WEIGHT_TERM",
        ]
        assert scenarios[3]["error"]["fieldErrors"] == [{"field": "v", "code": "less_than_equal"}]
        assert value(guest.get(url, headers=headers), 200) == original
        assert value(guest.get(f"{url}/trace", headers=headers), 200) == trace
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM decision_sessions")) == 1


def test_owner_profile_idempotency_history_and_frozen_replay(database, demo_catalog):
    _, engine, _ = database
    with client_for(demo_catalog.settings) as owner, client_for(demo_catalog.settings) as outsider:
        owner_email, outsider_email = "recommendation-owner@example.org", "recommendation-outsider@example.org"
        register(owner, owner_email)
        register(outsider, outsider_email)
        owner_headers, outsider_headers = login(owner, owner_email), login(outsider, outsider_email)

        garden = value(owner.post(
            f"{BASE}/garden-profiles",
            json={"name": "Test garden", "conditions": {"winterMin": "-20"}},
            headers=owner_headers,
        ), 201)
        preference = value(owner.post(
            f"{BASE}/preference-profiles",
            json={"name": "Test preferences", "gardenId": garden["id"], "setId": demo_catalog.set_id,
                  "settings": dict(run_settings(), offerClass=OFFER_CLASS), "weights": run_weights()},
            headers=owner_headers,
        ), 201)
        data = {"mode": "RESEARCH", "setId": demo_catalog.set_id, "offerClass": OFFER_CLASS,
                "gardenId": garden["id"], "preferenceId": preference["id"]}
        run_headers = dict(owner_headers, **{"Idempotency-Key": str(uuid4())})
        assert owner.post(RUNS, json=data).status_code == 403
        assert outsider.post(RUNS, json=data, headers=outsider_headers).status_code == 404

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(owner.post, RUNS, json=data, headers=run_headers) for _ in range(2)]
            responses = [job.result() for job in jobs]
        responses.sort(key=lambda result: result.status_code)
        replay, response = responses
        original = value(response, 201)
        assert value(replay, 200) == original
        assert "X-Recommendation-Token" not in response.headers
        assert_catalog_ranking(original, demo_catalog)
        assert value(owner.post(RUNS, json=data, headers=run_headers), 200) == original
        conflict = owner.post(RUNS, json=dict(data, v="0.9"), headers=run_headers)
        assert conflict.status_code == 409
        assert conflict.headers["content-type"].startswith("application/problem+json")

        url = f"{RUNS}/{original['id']}"
        sensitivity_body = {"scenarios": [{"v": "0.5"}]}
        assert outsider.get(url).status_code == 404
        assert outsider.get(f"{url}/trace").status_code == 404
        assert outsider.post(f"{url}/sensitivity", json=sensitivity_body).status_code == 404
        assert outsider.post(f"{url}/rerun", json={"source": "SNAPSHOT"}, headers=outsider_headers).status_code == 404
        assert value(outsider.get(RUNS), 200)["items"] == []
        outsider_run = value(outsider.post(
            RUNS, json=guest_input(demo_catalog),
            headers=dict(outsider_headers, **{"Idempotency-Key": run_headers["Idempotency-Key"]}),
        ), 201)
        assert outsider_run["id"] != original["id"]
        original_trace = value(owner.get(f"{url}/trace"), 200)

        alpha = demo_catalog.plant_ids["Alpha"]
        value(demo_catalog.admin_client.patch(
            f"{BASE}/plants/{alpha}",
            json={"expectedVersion": 2, "offers": [offer("ALPHA-B", 2800)]},
            headers=demo_catalog.admin_headers,
        ), 200)
        value(demo_catalog.expert.patch(
            f"{BASE}/expert-assessments/{demo_catalog.beta_assessment_id}",
            json={"expectedVersion": 1, "term": "VG", "source": SOURCE, "comment": "Revision fixture"},
            headers=demo_catalog.expert_headers,
        ), 200)

        frozen = value(owner.post(f"{url}/rerun", json={"source": "SNAPSHOT"}, headers=owner_headers), 201)
        assert frozen["id"] != original["id"]
        for field in ("outcome", "ranking", "compromise", "excluded"):
            assert frozen[field] == original[field]
        frozen_trace = value(owner.get(f"{RUNS}/{frozen['id']}/trace"), 200)
        assert frozen_trace["snapshotHash"] == original_trace["snapshotHash"]
        assert frozen_trace["matrix"] == original_trace["matrix"]
        assert value(owner.get(f"{url}/trace"), 200) == original_trace
        sensitivity = value(owner.post(f"{url}/sensitivity", json=sensitivity_body), 200)
        assert sensitivity["snapshotHash"] == original_trace["snapshotHash"]
        assert sensitivity["scenarios"][0]["ranking"] == original["ranking"]

        live = value(owner.post(f"{url}/rerun", json={"source": "LIVE"}, headers=owner_headers), 201)
        assert live["id"] not in {original["id"], frozen["id"]}
        assert live["outcome"] == "SINGLE"
        beta = demo_catalog.plant_ids["Beta"]
        assert [row["plantId"] for row in live["ranking"]] == [beta]
        live_trace = value(owner.get(f"{RUNS}/{live['id']}/trace"), 200)
        assert live_trace["snapshotHash"] != original_trace["snapshotHash"]
        assert matrix(live_trace)[beta, "C3"]["aggregated"] != matrix(original_trace)[beta, "C3"]["aggregated"]

        page = value(owner.get(RUNS, params={"limit": 1}), 200)
        assert page["items"][0]["id"] == live["id"] and page["nextCursor"]
        remainder = value(owner.get(RUNS, params={"cursor": page["nextCursor"]}), 200)
        assert {row["id"] for row in remainder["items"]} == {original["id"], frozen["id"]}
        assert [row["id"] for row in value(owner.get(RUNS, params={"outcome": "SINGLE"}), 200)["items"]] == [live["id"]]

        replacement = value(demo_catalog.admin_client.post(
            f"{BASE}/criteria/sets",
            json={"categoryId": hydrangeas(demo_catalog.admin_client), "provenance": "DEMO",
                  "expertIds": demo_catalog.expert_ids},
            headers=demo_catalog.admin_headers,
        ), 201)
        switched = value(owner.post(f"{url}/rerun", json={"source": "LIVE"}, headers=owner_headers), 201)
        assert switched["setId"] == replacement["id"] and switched["outcome"] == "EMPTY"
        assert value(owner.get(url), 200) == original
        with engine.begin() as connection:
            connection.execute(text(
                "UPDATE decision_sessions SET snapshot = '{}'::jsonb WHERE id = CAST(:id AS uuid)"
            ), {"id": original["id"]})
        corrupt = owner.post(f"{url}/rerun", json={"source": "SNAPSHOT"}, headers=owner_headers)
        assert value(corrupt, 409)["code"] == "SNAPSHOT_UNAVAILABLE"
        invalid_sensitivity = owner.post(f"{url}/sensitivity", json=sensitivity_body)
        assert value(invalid_sensitivity, 409)["code"] == "SNAPSHOT_UNAVAILABLE"


def test_empty_selection_and_invalid_setup(demo_catalog):
    data = guest_input(demo_catalog)
    data["overrides"]["settings"]["maxBudget"] = "0"
    with client_for(demo_catalog.settings) as guest:
        response = guest.post(RUNS, json=data)
        result = value(response, 201)
        assert result["outcome"] == "EMPTY"
        assert not result["ranking"] and not result["compromise"] and result["excluded"]
        headers = {"X-Recommendation-Token": response.headers["X-Recommendation-Token"]}
        sensitivity = guest.post(f"{RUNS}/{result['id']}/sensitivity", json={"scenarios": [{"v": 1}]}, headers=headers)
        assert value(sensitivity, 422)["code"] == "SENSITIVITY_REQUIRES_RANKING"
        bad_weights = {criterion: 0 for criterion in run_weights()}
        invalid = guest.post(RUNS, json=dict(data, overrides={"weights": bad_weights}))
        assert invalid.status_code == 422
        missing_light = guest.post(RUNS, json=dict(data, overrides={"weights": dict(run_weights(), C7="M")}))
        assert missing_light.status_code == 422
