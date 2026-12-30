from conftest import Client


def cards(client: Client) -> dict[str, dict]:
    return {card["id"]: card for card in client.http.get("/v1/models").json()["data"]}


def test_prices_are_strings_and_can_be_unknown_in_two_ways(client: Client) -> None:
    listed = cards(client)
    assert listed["mock/plain"]["pricing"] == {"prompt": "0.000001", "completion": "0.000004"}
    assert listed["mock/router"]["pricing"]["prompt"] == "-1"
    assert "pricing" not in listed["mock/unpriced"]
    assert listed["relay/small"]["pricing"]["prompt"] == "0.0000003"


def test_capabilities_differ_between_models(client: Client) -> None:
    listed = cards(client)
    assert "tools" not in listed["mock/no-tools"]["supported_parameters"]
    assert "structured_outputs" not in listed["mock/no-schema"]["supported_parameters"]
    assert "reasoning" in listed["mock/needs-responses"]
    assert listed["mock/plain"]["architecture"]["input_modalities"] == ["text", "image"]


def test_unknown_model_is_rejected(client: Client) -> None:
    for model in ("nobody/nothing", "relay/../../etc", "relay/"):
        response = client.chat({"model": model, "messages": [{"role": "user", "content": "x"}]})
        assert response.status_code == 400
        assert "not a valid model ID" in response.json()["error"]["message"]


def test_key_reports_what_was_spent(client: Client) -> None:
    before = client.http.get("/v1/key").json()["data"]["usage"]
    cost = client.chat(
        {"model": "mock/plain", "messages": [{"role": "user", "content": "spend"}]}
    ).json()["usage"]["cost"]
    after = client.http.get("/v1/key").json()["data"]["usage"]
    assert cost > 0
    assert round(after - before, 9) == round(cost, 9)


def test_bad_key_is_refused(client: Client) -> None:
    response = client.http.get("/v1/key", headers={"Authorization": "Bearer invalid"})
    assert response.status_code == 401
