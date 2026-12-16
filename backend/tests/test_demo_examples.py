from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.schema import DropSchema

from plantselect.bootstrap import Settings, create_app
from plantselect.demo_data import provision_demo, scoped_demo_url


EXAMPLES = "/api/v1/criteria/examples"
RECOMMENDATIONS = "/api/v1/recommendations"
SITE_FIELDS = {
    "winterMin", "lightCode", "soilCode", "ph", "moistureCode", "area", "heightLimit", "widthLimit",
}


def test_examples_match_the_demo_configuration_and_run_without_manual_inputs(database):
    settings, engine, _ = database
    with TestClient(create_app(settings)) as normal:
        assert normal.get(EXAMPLES).json() == {"items": []}

    schema = f"plantselect_demo_{uuid4().hex}"
    try:
        demo = provision_demo(settings.database_url, schema=schema)
        demo_settings = Settings(scoped_demo_url(settings.database_url, schema).render_as_string(hide_password=False))
        with TestClient(create_app(demo_settings)) as client:
            response = client.get(EXAMPLES)
            assert response.status_code == 200, response.text
            examples = response.json()["items"]
            assert [item["id"] for item in examples] == ["example-1", "example-2", "example-3"]
            assert [item["title"] for item in examples] == ["Пример 1", "Пример 2", "Пример 3"]
            assert len({tuple(item["conditions"].items()) for item in examples}) == 3
            assert len({tuple(item["weights"].items()) for item in examples}) == 3
            ranked_counts = []
            for example in examples:
                assert example["setId"] == demo["request"]["setId"]
                assert set(example["conditions"]) == SITE_FIELDS and all(example["conditions"].values())
                request = {
                    "mode": "RESEARCH", "setId": example["setId"], "inline": example["conditions"],
                    "offerClass": example["offerClass"], "v": example["v"],
                    "overrides": {"settings": example["settings"], "weights": example["weights"]},
                }
                recommendation = client.post(RECOMMENDATIONS, json=request)
                assert recommendation.status_code == 201, recommendation.text
                result = recommendation.json()
                assert result["outcome"] == "RANKED"
                ranked_counts.append(len(result["ranking"]))
                trace = client.get(f"{RECOMMENDATIONS}/{result['id']}/trace", headers={
                    "X-Recommendation-Token": recommendation.headers["X-Recommendation-Token"],
                }).json()
                assert trace["v"] == example["v"]
                terms = {item["code"]: item["weightTerm"] for item in trace["criteria"]}
                assert all(terms[code] == term for code, term in example["weights"].items())
            assert 2 <= ranked_counts[1] < ranked_counts[0] < ranked_counts[2] == 20
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True, if_exists=True))
