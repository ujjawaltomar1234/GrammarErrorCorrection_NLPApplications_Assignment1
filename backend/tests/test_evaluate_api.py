import csv
import json

import pytest

import evaluation.evaluate as evaluator


class FakeResponse:
    def __init__(self, value):
        self.body = json.dumps(value).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return self.body


def write_test_cases(path):
    rows = [
        {
            "id": "incorrect",
            "input": "She go to school.",
            "expected": "She goes to school.",
            "category": "Subject-verb agreement",
            "references": json.dumps(
                ["She goes to school.", "She go to school."]
            ),
        },
        {
            "id": "control",
            "input": "They are ready.",
            "expected": "They are ready.",
            "category": "Correct control",
            "references": json.dumps(["They are ready."]),
        },
    ]
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def test_evaluate_uses_deployed_api_and_saves_separate_metrics(
    tmp_path,
    monkeypatch,
):
    test_file = tmp_path / "cases.csv"
    write_test_cases(test_file)
    responses = iter(
        [
            {"status": "ok", "language_tool_available": True},
            {"results": [{"corrected": "She goes to school."}]},
            {"results": [{"corrected": "They are ready."}]},
        ]
    )
    requests = []

    def fake_urlopen(request, timeout):
        requests.append(request)
        assert timeout == 120
        return FakeResponse(next(responses))

    monkeypatch.setattr(evaluator, "urlopen", fake_urlopen)

    summary = evaluator.evaluate(
        test_file=test_file,
        output_prefix=tmp_path / "render_results",
        api_url="https://grammar-api.example/",
    )

    assert [request.full_url for request in requests] == [
        "https://grammar-api.example/health",
        "https://grammar-api.example/correct",
        "https://grammar-api.example/correct",
    ]
    assert requests[1].get_method() == "POST"
    assert requests[1].get_header("Content-type") == "application/json"
    assert json.loads(requests[1].data) == {
        "text": "She go to school."
    }

    metrics = summary["configurations"]["Deployed API"]
    assert metrics["true_positives"] == 1
    assert metrics["true_negatives"] == 1
    assert metrics["precision"] == 1.0
    assert metrics["recall"] == 1.0
    assert metrics["exact_match_accuracy"] == 1.0
    assert metrics["overcorrection_rate"] == 0.0
    assert summary["evaluation_target"] == "deployed_api"
    assert summary["language_tool_available"] is True
    assert (tmp_path / "render_results_metrics.json").exists()
    assert (tmp_path / "render_results_detailed_results.csv").exists()
    assert (tmp_path / "render_results_results.csv").exists()


def test_evaluate_rejects_malformed_deployed_result(tmp_path, monkeypatch):
    test_file = tmp_path / "cases.csv"
    write_test_cases(test_file)
    responses = iter(
        [
            {"status": "degraded", "language_tool_available": False},
            {"results": [{"original": "She go to school."}]},
        ]
    )

    monkeypatch.setattr(
        evaluator,
        "urlopen",
        lambda request, timeout: FakeResponse(next(responses)),
    )

    with pytest.raises(RuntimeError, match="test case incorrect"):
        evaluator.evaluate(
            test_file=test_file,
            output_prefix=tmp_path / "render_results",
            api_url="https://grammar-api.example",
        )

