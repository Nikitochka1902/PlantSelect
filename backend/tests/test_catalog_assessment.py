import json
from contextlib import contextmanager
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from plantselect.bootstrap import compose, create_app
from plantselect.infrastructure.database import outbox_messages
from plantselect.modules.assessment.schema import revisions


BASE = "/api/v1"
PASSWORD = "a catalog test password 2026"


@contextmanager
def client_for(settings):
    with TestClient(create_app(settings), base_url="https://testserver") as client:
        yield client


def register(client, email):
    response = client.post(f"{BASE}/auth/register", json={"email": email, "password": PASSWORD})
    assert response.status_code == 201, response.text
    return response.json()


def login(client, email):
    response = client.post(f"{BASE}/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"X-CSRF-Token": response.headers["X-CSRF-Token"]}


def admin(client, settings):
    from plantselect.modules.identity.application import BootstrapAdmin

    email = "catalog-admin@example.org"
    user = register(client, email)
    services = compose(settings)
    try:
        services.bus.execute(BootstrapAdmin(email))
    finally:
        services.engine.dispose()
    return user, login(client, email)


def hydrangeas(client):
    return client.get(f"{BASE}/categories").json()["items"][0]["id"]


def test_seeded_public_catalog_has_36_distinct_cultivars_and_sources(database):
    settings, _, _ = database
    with client_for(settings) as client:
        category = hydrangeas(client)
        page = client.get(f"{BASE}/plants", params={"categoryId": category, "limit": 10}).json()
        all_rows = list(page["items"])
        while page["nextCursor"]:
            page = client.get(f"{BASE}/plants", params={
                "categoryId": category, "cursor": page["nextCursor"], "limit": 10,
            }).json()
            all_rows.extend(page["items"])
        assert len(all_rows) == len({row["cultivar"].casefold() for row in all_rows}) == 36
        assert {row["species"] for row in all_rows} == {"Hydrangea paniculata"}
        assert all(row["source"].startswith("https://www.rhs.org.uk/") for row in all_rows)
        aliases = {row["tradeName"]: row["cultivar"] for row in all_rows if row["tradeName"]}
        assert aliases["Bobo"] == "Ilvobo"
        assert aliases["Little Lime"] == "Jane"
        assert aliases["Vanille Fraise"] == "Renhy"
        limelight = next(row for row in all_rows if row["cultivar"] == "Limelight")
        detail = client.get(f"{BASE}/plants/{limelight['id']}").json()
        assert detail["characteristics"]["heightMin"] == "1.500"
        assert not detail["offers"]
        assert client.get(f"{BASE}/plants", params={"available": True}).json()["items"] == []
        assert client.get(f"{BASE}/plants/{uuid4()}").status_code == 404


def test_catalog_write_versions_offer_visibility_and_events(database):
    settings, engine, _ = database
    with client_for(settings) as client:
        _, headers = admin(client, settings)
        category = client.post(f"{BASE}/categories", json={"code": "TEST", "name": "Test"}, headers=headers)
        assert category.status_code == 201, category.text
        category_id = category.json()["id"]
        plant_data = {"categoryId": category_id, "species": "Test species", "cultivar": "Fixture",
                      "source": "Synthetic integration test"}
        assert client.post(f"{BASE}/plants", json=plant_data).status_code == 403
        created = client.post(f"{BASE}/plants", json=plant_data, headers=headers)
        assert created.status_code == 201, created.text
        plant_id = created.json()["id"]
        assert client.get(f"{BASE}/plants/{plant_id}").status_code == 404
        assert client.get(f"{BASE}/admin/plants/{plant_id}").status_code == 200
        duplicate = client.post(f"{BASE}/plants", json=dict(plant_data, cultivar=" fixture "), headers=headers)
        assert duplicate.status_code == 409

        offer = {"sku": "FIX-01", "classCode": "C3-Y2", "containerL": "3", "ageGroup": "Y2",
                 "price": "499.00", "available": True, "observedAt": "2026-01-01T10:00:00Z",
                 "source": "Synthetic integration test"}
        url = f"{BASE}/plants/{plant_id}"
        invalid = client.patch(url, json={
            "expectedVersion": 1, "characteristics": {
                "source": "Synthetic", "observedAt": "2026-01-01T10:00:00Z", "heightMin": "2",
            },
        }, headers=headers)
        assert invalid.status_code == 422
        result = client.patch(url, json={
            "expectedVersion": 1, "status": "ACTIVE", "offers": [offer],
            "images": [{"url": "https://example.org/fixture.png", "alt": "Test image"}],
        }, headers=headers)
        assert result.status_code == 200, result.text
        first_offer = result.json()["offers"][0]["id"]
        assert result.json()["images"][0]["position"] == 0
        assert result.json()["version"] == 2
        assert client.patch(url, json={"expectedVersion": 1, "status": "DRAFT"}, headers=headers).status_code == 409
        card, = client.get(
            f"{BASE}/plants", params={"available": True, "q": "fIXtURE"}
        ).json()["items"]
        assert card["id"] == plant_id
        assert card["offer"]["id"] == first_offer and card["offer"]["price"] == "499.00"
        assert not client.get(f"{BASE}/plants", params={"q": "%"}).json()["items"]
        class_url = f"{BASE}/plants/offer-classes"
        assert client.get(class_url, params={"categoryId": category_id}).json()["items"] == [
            {"code": "C3-Y2", "containerL": "3.000", "ageGroup": "Y2"}
        ]
        revised = client.patch(url, json={
            "expectedVersion": 2, "offers": [
                dict(offer, price="599.00"),
                dict(offer, sku="FIX-SOLD", price="1.00", available=False),
            ],
        }, headers=headers)
        assert revised.json()["offers"][0]["id"] == first_offer
        assert revised.json()["offers"][0]["price"] == "599.00"
        card, = client.get(f"{BASE}/plants", params={"q": "Fixture"}).json()["items"]
        assert card["offer"]["id"] == first_offer
        assert client.patch(f"{BASE}/categories/{category_id}", json={
            "expectedVersion": 1, "name": "Test", "active": False,
        }, headers=headers).status_code == 200
        assert client.get(url).status_code == 404
        assert client.get(class_url, params={"categoryId": category_id}).status_code == 404
        with engine.connect() as connection:
            events = connection.scalars(select(outbox_messages.c.event_type).where(
                outbox_messages.c.aggregate_id == plant_id
            )).all()
        assert sorted(events) == ["PlantAdded", "PlantChanged", "PlantChanged"]


def test_transfer_dry_run_atomic_preflight_and_csv_round_trip(database):
    settings, _, _ = database
    with client_for(settings) as client:
        _, headers = admin(client, settings)
        category_id = hydrangeas(client)
        record = {"categoryId": category_id, "species": "Test species", "cultivar": "Transfer Fixture",
                  "source": "Synthetic integration test"}
        route = f"{BASE}/plants/transfer"
        invalid = client.post(route, json={"records": [record, record], "dryRun": False}, headers=headers)
        assert [x["status"] for x in invalid.json()["items"]] == ["VALID", "INVALID"]
        preview = client.post(route, json={"records": [record]}, headers=headers)
        assert preview.json()["items"] == [{"row": 1, "status": "VALID"}]
        csv = "record\r\n" + '"' + json.dumps(record).replace('"', '""') + '"\r\n'
        applied = client.post(route, json={"csv": csv, "dryRun": False}, headers=headers)
        assert applied.json()["items"][0]["status"] == "IMPORTED"
        exported = client.get(route, params={"format": "json"}).json()
        assert any(row["cultivar"] == record["cultivar"] for row in exported["records"])
        assert client.get(route, params={"format": "csv"}).text.startswith("record\r\n")


def test_expert_panels_revisions_coverage_and_provenance(database):
    settings, engine, _ = database
    route = f"{BASE}/expert-assessments"
    with client_for(settings) as supervisor, client_for(settings) as first, client_for(settings) as second:
        _, admin_headers = admin(supervisor, settings)
        users = [register(first, "one@example.org"), register(second, "two@example.org")]
        first_buyer = login(first, users[0]["email"])
        assert first.get(route).status_code == 403
        genre = hydrangeas(supervisor)
        config = {"categoryId": genre, "provenance": "REAL", "expertIds": [x["id"] for x in users]}
        assert supervisor.post(f"{BASE}/criteria/sets", json=config, headers=admin_headers).status_code == 422
        for user in users:
            response = supervisor.patch(f"{BASE}/users/{user['id']}/roles", json={
                "roles": ["EXPERT"], "expectedVersion": 1,
            }, headers=admin_headers)
            assert response.status_code == 200
        second_headers = login(second, users[1]["email"])
        response = supervisor.post(f"{BASE}/criteria/sets", json=config, headers=admin_headers)
        assert response.status_code == 201, response.text
        real = response.json()
        assert len(real["criteria"]) == 10
        demo_response = supervisor.post(f"{BASE}/criteria/sets", json=dict(config, provenance="DEMO"),
                                        headers=admin_headers)
        assert demo_response.status_code == 201, demo_response.text
        demo = demo_response.json()
        scale = first.get(f"{BASE}/linguistic-scales", params={"purpose": "RATING"}).json()["items"][0]
        assert [t["code"] for t in scale["terms"]] == ["VP", "P", "MP", "F", "MG", "G", "VG"]
        criteria = {row["code"]: row for row in real["criteria"]}
        plant = supervisor.get(f"{BASE}/plants", params={"limit": 1}).json()["items"][0]
        payload = {"setId": real["id"], "plantId": plant["id"], "criterionVersionId": criteria["C3"]["id"],
                   "scaleVersionId": scale["id"], "term": "VP",
                   "source": "Synthetic integration fixture", "comment": "Coverage test"}
        assert first.post(route, json=dict(payload, criterionVersionId=criteria["C2"]["id"]),
                          headers=first_buyer).status_code == 422
        response = first.post(route, json=payload, headers=first_buyer)
        assert response.status_code == 201, response.text
        assessment_id = response.json()["id"]
        assert first.post(route, json=payload, headers=first_buyer).status_code == 409

        def cell(set_id):
            report = supervisor.get(f"{route}/coverage", params={"setId": set_id, "limit": 1})
            assert report.status_code == 200, report.text
            return report.json()["items"][0]["criteria"][0]

        assert cell(real["id"])["received"] == 1
        assert cell(real["id"])["aggregated"] is None
        assert second.post(route, json=dict(payload, setId=demo["id"], term="VG"), headers=second_headers).status_code == 201
        assert cell(demo["id"])["received"] == 1
        assert cell(real["id"])["received"] == 1

        assert second.post(route, json=dict(payload, term="VG"), headers=second_headers).status_code == 201
        result = cell(real["id"])
        assert result["complete"] and result["disagreement"]
        assert result["aggregated"] == ["0.000000", "0.450000", "0.550000", "1.000000"]
        revision_url = f"{route}/{assessment_id}"
        patch = {"expectedVersion": 1, "term": "G", "source": "Updated fixture", "comment": "Second observation"}
        assert second.patch(revision_url, json=patch, headers=second_headers).status_code == 404
        assert first.patch(revision_url, json=patch, headers=first_buyer).status_code == 200
        assert first.patch(revision_url, json=patch, headers=first_buyer).status_code == 409
        history = supervisor.get(f"{revision_url}/revisions").json()
        assert [row["termCode"] for row in history] == ["VP", "G"]
        assert second.get(f"{revision_url}/revisions").status_code == 404
        assert len(first.get(route).json()["items"]) == 1
        assert len(supervisor.get(route).json()["items"]) == 3
        assert not cell(real["id"])["disagreement"]

        entries = [{"code": term["code"], "value": term["value"]} for term in scale["terms"]]
        scaled = {"code": "VIKOR_RATING", "purpose": "RATING", "terms": entries}
        malformed = dict(scaled, terms=list(reversed(entries)))
        assert supervisor.post(f"{BASE}/linguistic-scales", json=malformed, headers=admin_headers).status_code == 422
        new_scale = supervisor.post(f"{BASE}/linguistic-scales", json=scaled, headers=admin_headers)
        assert new_scale.status_code == 201, new_scale.text
        assert new_scale.json()["version"] == 2
        newer = supervisor.post(f"{BASE}/criteria/sets", json=dict(
            config, ratingScaleId=new_scale.json()["id"],
        ), headers=admin_headers).json()
        new_criterion = next(row for row in newer["criteria"] if row["code"] == "C3")
        assert new_criterion["id"] != criteria["C3"]["id"] and new_criterion["version"] == 2
        assert first.post(route, json=dict(payload, setId=newer["id"], criterionVersionId=new_criterion["id"]),
                          headers=first_buyer).status_code == 422
        assert newer["version"] == 2
        assert first.patch(revision_url, json=dict(patch, expectedVersion=2), headers=first_buyer).status_code == 409
        assert cell(newer["id"])["received"] == 0
        assert supervisor.patch(f"{BASE}/users/{users[1]['id']}/roles", json={
            "roles": ["BUYER"], "expectedVersion": 2,
        }, headers=admin_headers).status_code == 200
        result = cell(real["id"])
        assert result["expected"] == 1 and not result["complete"]
        with engine.connect() as connection:
            assert sorted(connection.scalars(select(revisions.c.provenance))) == ["DEMO", "REAL", "REAL", "REAL"]
