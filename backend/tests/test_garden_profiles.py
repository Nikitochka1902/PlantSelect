from contextlib import ExitStack
from uuid import UUID, uuid4

from sqlalchemy import select

from plantselect.infrastructure.database import outbox_messages
from test_catalog_assessment import BASE, admin, client_for, hydrangeas, login, register


GARDENS = f"{BASE}/garden-profiles"
PRESETS = f"{BASE}/preference-profiles"


def create_garden(client, headers, name="Входная группа", **conditions):
    response = client.post(GARDENS, json={"name": name, "conditions": conditions}, headers=headers)
    assert response.status_code == 201, response.text
    assert response.headers["etag"] == '"1"'
    return response.json()


def test_garden_crud_validation_ownership_and_event_version(database):
    settings, engine, _ = database
    with client_for(settings) as owner, client_for(settings) as other:
        assert owner.get(GARDENS).status_code == 401
        register(owner, "garden-owner@example.org")
        register(other, "another-garden-owner@example.org")
        headers = login(owner, "garden-owner@example.org")
        other_headers = login(other, "another-garden-owner@example.org")
        body = {"name": "Участок", "conditions": {"ph": "14.1"}}
        assert owner.post(GARDENS, headers=headers, json=body).status_code == 422
        assert owner.post(GARDENS, json={"name": "Участок", "conditions": {}}).status_code == 403
        garden = create_garden(owner, headers, winterMin="-21", ph="6.8", area="3.5")
        second = create_garden(owner, headers, "Второй участок", lightCode="SUN")
        first_page = owner.get(GARDENS, params={"limit": 1}).json()
        next_page = owner.get(GARDENS, params={"cursor": first_page["nextCursor"]}).json()
        assert {first_page["items"][0]["id"], next_page["items"][0]["id"]} == {garden["id"], second["id"]}
        assert next_page["nextCursor"] is None
        assert other.get(GARDENS).json()["items"] == []
        url = f"{GARDENS}/{garden['id']}"
        assert other.get(url).status_code == 404
        assert other.patch(url, headers=other_headers, json={
            "expectedVersion": 1, "name": "Чужой участок",
        }).status_code == 404
        patch = owner.patch(url, headers=headers, json={
            "expectedVersion": 1, "conditions": {"area": None, "lightCode": "PARTIAL_SHADE"},
        })
        assert patch.status_code == 200, patch.text
        assert patch.headers["etag"] == '"2"'
        assert patch.json()["conditions"]["area"] is None
        assert patch.json()["conditions"]["lightCode"] == "PARTIAL_SHADE"
        assert patch.json()["conditions"]["winterMin"] == "-21.00"
        assert owner.delete(url, headers=dict(headers, **{"If-Match": '"1"'})).status_code == 409
        assert owner.delete(url, headers=dict(headers, **{"If-Match": '"2"'})).status_code == 204
        assert owner.get(url).status_code == 404

        with engine.connect() as connection:
            entries = connection.execute(select(
                outbox_messages.c.aggregate_version, outbox_messages.c.payload,
            ).where(
                outbox_messages.c.event_type == "GardenProfileChanged",
                outbox_messages.c.aggregate_id == UUID(garden["id"]),
            ).order_by(outbox_messages.c.aggregate_version)).all()
        assert [(version, data["archived"]) for version, data in entries] == [(1, False), (2, False), (3, True)]


def test_preference_profiles_apply_scale_and_owner_rules(database):
    settings, _, _ = database
    with ExitStack() as stack:
        supervisor = stack.enter_context(client_for(settings))
        buyer = stack.enter_context(client_for(settings))
        other = stack.enter_context(client_for(settings))
        _, supervisor_headers = admin(supervisor, settings)
        expert_ids = []
        for index in range(2):
            user = register(other, f"preset-expert-{index}@example.org")
            expert_ids.append(user["id"])
            patched = supervisor.patch(f"{BASE}/users/{user['id']}/roles", headers=supervisor_headers,
                json={"roles": ["EXPERT"], "expectedVersion": 1})
            assert patched.status_code == 200, patched.text
        panel = supervisor.post(f"{BASE}/criteria/sets", headers=supervisor_headers, json={
            "categoryId": hydrangeas(supervisor), "expertIds": expert_ids, "provenance": "DEMO",
        })
        assert panel.status_code == 201, panel.text
        register(buyer, "preset-owner@example.org")
        register(other, "other-preset-owner@example.org")
        headers = login(buyer, "preset-owner@example.org")
        other_headers = login(other, "other-preset-owner@example.org")

        garden_id = create_garden(buyer, headers, ph="6.0")["id"]
        payload = {
            "name": "Контейнеры",
            "gardenId": garden_id,
            "setId": panel.json()["id"],
            "settings": {"offerClass": "C3-Y2", "maxBudget": "1200.00", "desiredWidth": ["0.5", "1.5"]},
            "weights": {"C1": "0", "C3": "H"},
        }
        assert other.post(PRESETS, json=payload, headers=other_headers).status_code == 404
        assert buyer.post(PRESETS, json=dict(payload, setId=str(uuid4())), headers=headers).status_code == 404
        for weights in ({"C99": "M"}, {"C1": "UNKNOWN"}, {f"C{i}": 0 for i in range(1, 11)}):
            assert buyer.post(PRESETS, json=dict(payload, weights=weights), headers=headers).status_code == 422
        created = buyer.post(PRESETS, json=payload, headers=headers)
        assert created.status_code == 201, created.text
        assert created.json()["weights"] == {"C1": 0, "C3": "H"}
        assert created.json()["settings"]["requireAvailable"] is True
        assert buyer.post(PRESETS, json=payload, headers=headers).status_code == 409
        url = f"{PRESETS}/{created.json()['id']}"
        assert other.get(url).status_code == 404
        assert other.get(PRESETS, params={"gardenId": garden_id}).status_code == 404
        assert other.patch(url, headers=other_headers, json={"expectedVersion": 1, "weights": {}}).status_code == 404
        assert buyer.get(PRESETS, params={"gardenId": garden_id}).json()["items"] == [created.json()]
        updated = buyer.patch(url, headers=headers, json={
            "expectedVersion": 1, "settings": {"maxBudget": None, "requireAvailable": False}, "weights": {},
        })
        assert updated.status_code == 200, updated.text
        assert updated.json()["settings"]["offerClass"] == "C3-Y2"
        assert updated.json()["settings"]["maxBudget"] is None
        assert updated.json()["settings"]["desiredWidth"] == ["0.5", "1.5"]
        assert updated.json()["weights"] == {}
        assert buyer.patch(url, headers=headers, json={"expectedVersion": 1, "weights": {}}).status_code == 409
        assert buyer.delete(url, headers=dict(headers, **{"If-Match": '"2"'})).status_code == 204
        assert buyer.get(url).status_code == 404

        recreated = buyer.post(PRESETS, json=payload, headers=headers)
        assert recreated.status_code == 201
        assert buyer.delete(f"{GARDENS}/{garden_id}", headers=dict(headers, **{"If-Match": '"1"'})).status_code == 204
        assert buyer.get(f"{PRESETS}/{recreated.json()['id']}").status_code == 404
        assert buyer.get(PRESETS).json()["items"] == []
