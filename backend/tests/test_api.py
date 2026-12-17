import os

os.environ["USE_LANGUAGETOOL"] = "false"

import pytest

import app as app_module
from app import app


@pytest.fixture
def client():
    app.config.update(TESTING=True)

    with app.test_client() as test_client:
        yield test_client


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200


def test_health_reports_rules_fallback_if_language_tool_is_unavailable(
    client,
    monkeypatch,
):
    monkeypatch.setattr(app_module, "use_language_tool", True)
    monkeypatch.setattr(app_module.engine, "tool", None)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.get_json() == {
        "status": "degraded",
        "language_tool_available": False,
        "correction_engine": "rules",
    }


def test_correction_uses_rules_when_language_tool_is_unavailable(
    client,
    monkeypatch,
):
    monkeypatch.setattr(app_module, "use_language_tool", True)
    monkeypatch.setattr(app_module.engine, "tool", None)

    response = client.post(
        "/correct",
        json={"text": "She go to college every day."},
    )

    assert response.status_code == 200
    assert response.get_json()["results"][0]["corrected"] == (
        "She goes to college every day."
    )


def test_language_tool_failure_returns_rule_results_with_a_warning(
    client,
    monkeypatch,
):
    class FailingLanguageTool:
        def __init__(self):
            self.calls = 0

        def check(self, _sentence):
            self.calls += 1
            raise TimeoutError("LanguageTool timed out")

    failing_tool = FailingLanguageTool()
    monkeypatch.setattr(app_module.engine, "tool", failing_tool)

    response = client.post(
        "/correct",
        json={
            "text": (
                "She go to college every day. "
                "They was playing cricket."
            )
        },
    )

    payload = response.get_json()
    assert response.status_code == 200
    assert failing_tool.calls == 1
    assert payload["warning"] == (
        "LanguageTool failed or timed out; results use rule-based "
        "corrections only."
    )
    assert [
        result["corrected"]
        for result in payload["results"]
    ] == [
        "She goes to college every day.",
        "They were playing cricket.",
    ]


def test_cors_allows_configured_local_frontend_origin(client):
    response = client.get(
        "/health",
        headers={"Origin": "http://localhost:5500"},
    )

    assert response.headers["Access-Control-Allow-Origin"] == (
        "http://localhost:5500"
    )


def test_cors_rejects_unconfigured_origin(client):
    response = client.get(
        "/health",
        headers={"Origin": "https://unconfigured.example"},
    )

    assert "Access-Control-Allow-Origin" not in response.headers


def test_cors_preflight_allows_json_post_from_configured_origin(client):
    response = client.options(
        "/correct",
        headers={
            "Origin": "http://localhost:5500",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.headers["Access-Control-Allow-Origin"] == (
        "http://localhost:5500"
    )
    assert "POST" in response.headers["Access-Control-Allow-Methods"]


def test_correction_returns_only_fields_used_by_the_ui(client):
    response = client.post(
        "/correct",
        json={"text": "She go to college every day."},
    )

    assert response.status_code == 200
    payload = response.get_json()
    assert set(payload) == {"results"}

    result = payload["results"][0]
    assert set(result) == {
        "original",
        "identified_error",
        "error_category",
        "corrected",
        "explanation",
    }
    assert result["corrected"] == "She goes to college every day."
    assert result["identified_error"] == "go -> goes"


def test_sentences_are_returned_separately(client):
    response = client.post(
        "/correct",
        json={
            "text": (
                "She go to college every day. "
                "They was playing cricket."
            )
        },
    )

    results = response.get_json()["results"]
    assert [result["corrected"] for result in results] == [
        "She goes to college every day.",
        "They were playing cricket.",
    ]


def test_preposition_removal_has_normal_spacing(client):
    response = client.post(
        "/correct",
        json={
            "text": "She discussed about the research proposal."
        },
    )

    result = response.get_json()["results"][0]
    assert result["corrected"] == (
        "She discussed the research proposal."
    )


def test_identified_errors_show_original_and_corrected_text(client):
    response = client.post(
        "/correct",
        json={"text": "she go to college every day."},
    )

    result = response.get_json()["results"][0]
    assert result["identified_error"] == "s -> S, go -> goes"


def test_control_sentence_is_not_modified(client):
    response = client.post(
        "/correct",
        json={"text": "They were waiting outside."},
    )

    result = response.get_json()["results"][0]
    assert result["corrected"] == result["original"]
    assert result["identified_error"] == (
        "No grammatical error identified"
    )


def test_ambiguous_agreement_error_is_reported_without_guessing(client):
    response = client.post(
        "/correct",
        json={"text": "She are many girls."},
    )

    result = response.get_json()["results"][0]
    assert result["corrected"] == "She are many girls."
    assert result["identified_error"] == (
        "are (agreement issue; no safe correction)"
    )
    assert result["error_category"] == "Subject-verb agreement"
    assert "intended meaning is unclear" in result["explanation"]


def test_empty_input(client):
    response = client.post("/correct", json={"text": " "})
    assert response.status_code == 400


def test_non_string_text_is_rejected(client):
    response = client.post("/correct", json={"text": 12})
    assert response.status_code == 400


def test_media_type_is_validated(client):
    response = client.post("/correct", data="x")
    assert response.status_code == 415


def test_too_large_input_is_rejected(client):
    response = client.post(
        "/correct",
        json={"text": "x" * 10001},
    )
    assert response.status_code == 413


def test_oversized_json_request_returns_json_error(client):
    response = client.post(
        "/correct",
        json={"text": "x" * (128 * 1024)},
    )

    assert response.status_code == 413
    assert response.get_json() == {
        "error": "Request body exceeds the allowed size."
    }
