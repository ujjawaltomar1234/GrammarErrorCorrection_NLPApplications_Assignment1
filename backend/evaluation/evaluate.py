import argparse
import csv
import json
import re
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen


BACKEND_DIRECTORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIRECTORY))

from nlp import GrammarEngine


EVALUATION_DIRECTORY = Path(__file__).resolve().parent
TEST_FILE = EVALUATION_DIRECTORY / "test_cases.csv"
RESULT_FILE = EVALUATION_DIRECTORY / "detailed_results.csv"
SUMMARY_FILE = EVALUATION_DIRECTORY / "metrics.json"
COMPARISON_FILE = EVALUATION_DIRECTORY / "results.csv"

CONFIGURATIONS = {
    "Basic rules (no overcorrection prevention)": {
        "use_languagetool": False,
        "prevent_overcorrection": False,
    },
    "Conservative rules (with overcorrection prevention)": {
        "use_languagetool": False,
        "prevent_overcorrection": True,
    },
}
LANGUAGETOOL_CONFIGURATION = {
    "use_languagetool": True,
    "prevent_overcorrection": True,
}
DEFAULT_API_TIMEOUT = 120


def normalize_text(text):
    text = re.sub(r"\s+", " ", text.strip())
    text = text.replace("“", '"').replace("”", '"')
    return text.replace("’", "'")


def safe_divide(numerator, denominator):
    if denominator == 0:
        return 0.0
    return numerator / denominator


def references_for(test_case, original):
    encoded_references = test_case.get("references", "")
    if encoded_references:
        try:
            references = json.loads(encoded_references)
        except (TypeError, json.JSONDecodeError) as error:
            raise ValueError(
                f"Invalid references JSON for test case {test_case['id']}."
            ) from error
        if (
            not isinstance(references, list)
            or not references
            or any(not isinstance(reference, str) for reference in references)
        ):
            raise ValueError(
                f"Test case {test_case['id']} must contain string references."
            )
    else:
        expected = test_case.get("expected")
        if not isinstance(expected, str):
            raise ValueError(
                f"Test case {test_case['id']} has no expected reference."
            )
        references = [expected]

    return list(
        dict.fromkeys(normalize_text(reference) for reference in references)
    )


def _validate_api_url(api_url):
    parsed_url = urlparse(api_url)
    if (
        parsed_url.scheme not in {"http", "https"}
        or not parsed_url.netloc
        or parsed_url.path not in {"", "/"}
        or parsed_url.query
        or parsed_url.fragment
    ):
        raise ValueError(
            "The API URL must be an http(s) service base URL without a "
            "path, query, or fragment."
        )
    return api_url.rstrip("/")


def _request_api_json(
    url,
    payload=None,
    context="API request",
    timeout=DEFAULT_API_TIMEOUT,
):
    body = None
    headers = {}
    method = "GET"
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
        method = "POST"

    request = Request(url, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            response_body = response.read()
    except HTTPError as error:
        raise RuntimeError(
            f"{context} failed with HTTP {error.code}."
        ) from error
    except (URLError, TimeoutError) as error:
        raise RuntimeError(f"{context} failed: {error}") from error

    try:
        decoded_body = response_body.decode("utf-8")
        result = json.loads(decoded_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"{context} returned invalid JSON.") from error

    if not isinstance(result, dict):
        raise RuntimeError(
            f"{context} returned JSON that was not an object."
        )
    return result


def _deployed_prediction(api_url, text, case_id, timeout):
    response = _request_api_json(
        f"{api_url}/correct",
        payload={"text": text},
        context=f"Correction request for test case {case_id}",
        timeout=timeout,
    )
    results = response.get("results")
    if not isinstance(results, list) or not results:
        raise RuntimeError(
            f"Correction response for test case {case_id} has no results."
        )

    corrected_sentences = []
    for result in results:
        if (
            not isinstance(result, dict)
            or not isinstance(result.get("corrected"), str)
        ):
            raise RuntimeError(
                f"Correction response for test case {case_id} has an "
                "invalid result."
            )
        corrected_sentences.append(result["corrected"])

    return " ".join(corrected_sentences)


def evaluate_configuration(
    test_cases,
    use_languagetool,
    prevent_overcorrection,
    api_url=None,
    request_timeout=DEFAULT_API_TIMEOUT,
):
    engine = None
    if api_url is None:
        engine = GrammarEngine(
            use_languagetool=use_languagetool,
            prevent_overcorrection=prevent_overcorrection,
        )
        if use_languagetool and engine.tool is None:
            raise RuntimeError(
                "LanguageTool was requested but could not be initialized. "
                "Check that Java 17 or newer is installed."
            )

    counts = {
        "true_positives": 0,
        "false_positives": 0,
        "false_negatives": 0,
        "true_negatives": 0,
        "exact_matches": 0,
        "correct_controls": 0,
        "overcorrected_controls": 0,
    }
    detailed_results = []

    for test_case in test_cases:
        original = normalize_text(test_case["input"])
        references = references_for(test_case, original)
        correction_references = [
            reference for reference in references if reference != original
        ]
        if api_url is None:
            analysis = engine.correct(original)
            prediction = " ".join(
                sentence["corrected"] for sentence in analysis
            )
        else:
            prediction = _deployed_prediction(
                api_url,
                original,
                test_case["id"],
                request_timeout,
            )
        predicted = normalize_text(prediction)
        needs_correction = bool(correction_references)
        was_changed = predicted != original
        exact_match = predicted in references

        if exact_match:
            counts["exact_matches"] += 1

        if was_changed:
            if predicted in correction_references:
                counts["true_positives"] += 1
                outcome = "TP"
            else:
                counts["false_positives"] += 1
                if needs_correction:
                    counts["false_negatives"] += 1
                    outcome = "FP + FN"
                else:
                    outcome = "FP"
        elif original in references:
            counts["true_negatives"] += 1
            outcome = "TN"
        else:
            counts["false_negatives"] += 1
            outcome = "FN"

        if not needs_correction:
            counts["correct_controls"] += 1
            if was_changed:
                counts["overcorrected_controls"] += 1

        detailed_results.append(
            {
                "configuration": "",
                "id": test_case["id"],
                "category": test_case["category"],
                "input": original,
                "expected": references[0],
                "references": json.dumps(
                    references,
                    ensure_ascii=False,
                ),
                "reference_count": len(references),
                "predicted": predicted,
                "exact_match": exact_match,
                "outcome": outcome,
            }
        )

    precision = safe_divide(
        counts["true_positives"],
        counts["true_positives"] + counts["false_positives"],
    )
    recall = safe_divide(
        counts["true_positives"],
        counts["true_positives"] + counts["false_negatives"],
    )
    beta = 0.5
    f0_5 = safe_divide(
        (1 + beta ** 2) * precision * recall,
        beta ** 2 * precision + recall,
    )
    metrics = {
        **counts,
        "dataset_sentences": len(test_cases),
        "reference_pairs": sum(
            len(
                references_for(
                    test_case,
                    normalize_text(test_case["input"]),
                )
            )
            for test_case in test_cases
        ),
        "sentences_with_alternative_references": sum(
            len(
                references_for(
                    test_case,
                    normalize_text(test_case["input"]),
                )
            )
            > 1
            for test_case in test_cases
        ),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f0.5": round(f0_5, 4),
        "accuracy": round(
            safe_divide(counts["exact_matches"], len(test_cases)),
            4,
        ),
        "exact_match_accuracy": round(
            safe_divide(counts["exact_matches"], len(test_cases)),
            4,
        ),
        "overcorrection_rate": round(
            safe_divide(
                counts["overcorrected_controls"],
                counts["correct_controls"],
            ),
            4,
        ),
    }

    return metrics, detailed_results


def evaluate(
    test_file=TEST_FILE,
    include_languagetool=False,
    output_prefix=None,
    api_url=None,
    request_timeout=DEFAULT_API_TIMEOUT,
):
    if api_url is not None and include_languagetool:
        raise ValueError(
            "Use either a deployed API URL or the local LanguageTool "
            "configuration, not both."
        )
    if request_timeout <= 0:
        raise ValueError("The request timeout must be greater than zero.")

    with test_file.open(encoding="utf-8", newline="") as file:
        test_cases = list(csv.DictReader(file))

    api_language_tool_available = None
    api_health_status = None
    if api_url is not None:
        api_url = _validate_api_url(api_url)
        health = _request_api_json(
            f"{api_url}/health",
            context="Deployed service health check",
            timeout=request_timeout,
        )
        api_health_status = health.get("status")
        api_language_tool_available = health.get(
            "language_tool_available"
        )
        if (
            not isinstance(api_health_status, str)
            or not isinstance(api_language_tool_available, bool)
        ):
            raise RuntimeError(
                "The deployed /health response did not contain valid "
                "status and language_tool_available values."
            )
        configurations = {
            "Deployed API": {
                "use_languagetool": False,
                "prevent_overcorrection": True,
                "api_url": api_url,
                "request_timeout": request_timeout,
            }
        }
    else:
        configurations = dict(CONFIGURATIONS)
        if include_languagetool:
            configurations["Conservative rules + LanguageTool"] = (
                LANGUAGETOOL_CONFIGURATION
            )

    comparison = {}
    all_detailed_results = []

    for configuration, options in configurations.items():
        metrics, detailed_results = evaluate_configuration(
            test_cases,
            **options,
        )
        comparison[configuration] = metrics

        for result in detailed_results:
            result["configuration"] = configuration
            all_detailed_results.append(result)

    summary = {
        "test_sentences": len(test_cases),
        "reference_pairs": sum(
            len(references_for(test_case, normalize_text(test_case["input"])))
            for test_case in test_cases
        ),
        "sentences_with_alternative_references": sum(
            len(references_for(test_case, normalize_text(test_case["input"])))
            > 1
            for test_case in test_cases
        ),
        "dataset": Path(test_file).name,
        "evaluation_note": (
            "Sentence-level scoring. A correction is accepted when it "
            "matches any retained annotator reference. Correct controls are "
            "sentences for which every reference equals the source. A changed "
            "output that matches no correction reference is a false positive; "
            "it is also a false negative when references require a change. "
            "These are not token-level ERRANT or official M2 scores."
        ),
        "language_tool_evaluated": include_languagetool,
        "configurations": comparison,
    }
    if api_url is not None:
        summary["evaluation_target"] = "deployed_api"
        summary["api_base_url"] = api_url
        summary["service_health_status"] = api_health_status
        summary["language_tool_available"] = (
            api_language_tool_available
        )
        summary["language_tool_enabled"] = health.get(
            "language_tool_enabled"
        )
        summary["correction_engine"] = health.get(
            "engine",
            health.get("correction_engine"),
        )
        summary["language_tool_evaluated"] = (
            api_language_tool_available
        )

    if output_prefix is None:
        detailed_file = RESULT_FILE
        summary_file = SUMMARY_FILE
        comparison_file = COMPARISON_FILE
    else:
        prefix = Path(output_prefix)
        if not prefix.is_absolute():
            prefix = EVALUATION_DIRECTORY / prefix
        prefix.parent.mkdir(parents=True, exist_ok=True)
        detailed_file = prefix.with_name(
            f"{prefix.name}_detailed_results.csv"
        )
        summary_file = prefix.with_name(f"{prefix.name}_metrics.json")
        comparison_file = prefix.with_name(
            f"{prefix.name}_results.csv"
        )

    with detailed_file.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:
        fieldnames = [
            "configuration",
            "id",
            "category",
            "input",
            "expected",
            "references",
            "reference_count",
            "predicted",
            "exact_match",
            "outcome",
        ]
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_detailed_results)

    with summary_file.open("w", encoding="utf-8") as file:
        json.dump(summary, file, indent=4)

    with comparison_file.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:
        fieldnames = [
            "Configuration",
            "Precision",
            "Recall",
            "F0.5",
            "Accuracy",
            "Exact match accuracy",
            "Overcorrection rate",
        ]
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for configuration, metrics in comparison.items():
            writer.writerow(
                {
                    "Configuration": configuration,
                    "Precision": metrics["precision"],
                    "Recall": metrics["recall"],
                    "F0.5": metrics["f0.5"],
                    "Accuracy": metrics["accuracy"],
                    "Exact match accuracy": (
                        metrics["exact_match_accuracy"]
                    ),
                    "Overcorrection rate": (
                        metrics["overcorrection_rate"]
                    ),
                }
            )

    print(f"Test sentences: {len(test_cases)}")
    if api_url is not None:
        print(f"Deployed API: {api_url}")
        print(f"Service health: {api_health_status}")
        print(
            "LanguageTool available: "
            f"{api_language_tool_available}"
        )
    for configuration, metrics in comparison.items():
        print(f"\n{configuration}")
        print("-" * len(configuration))
        print(f"Precision:          {metrics['precision']:.4f}")
        print(f"Recall:             {metrics['recall']:.4f}")
        print(f"F0.5:               {metrics['f0.5']:.4f}")
        print(f"Accuracy:           {metrics['accuracy']:.4f}")
        print(
            "Exact-match:        "
            f"{metrics['exact_match_accuracy']:.4f}"
        )
        print(
            "Overcorrection:     "
            f"{metrics['overcorrection_rate']:.4f}"
        )
    print(f"\nMetrics JSON: {summary_file}")
    print(f"Detailed results: {detailed_file}")
    print(f"Comparison CSV: {comparison_file}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Evaluate the grammar correction configurations."
    )
    parser.add_argument(
        "--test-file",
        type=Path,
        default=TEST_FILE,
        help=(
            "CSV with id,input,expected,category columns; defaults to "
            "the 35 curated test sentences."
        ),
    )
    parser.add_argument(
        "--with-languagetool",
        action="store_true",
        help=(
            "Add a conservative LanguageTool configuration; requires "
            "Java 17 or newer."
        ),
    )
    parser.add_argument(
        "--api-url",
        help=(
            "Evaluate the deployed API at this service base URL, for example "
            "'https://grammar-api.onrender.com'."
        ),
    )
    parser.add_argument(
        "--request-timeout",
        type=float,
        default=DEFAULT_API_TIMEOUT,
        help=(
            "Per-request timeout in seconds for deployed API evaluation "
            f"(default: {DEFAULT_API_TIMEOUT})."
        ),
    )
    parser.add_argument(
        "--output-prefix",
        type=Path,
        help=(
            "Write separate output files using this prefix, for example "
            "'conll2014', without overwriting curated evaluation results."
        ),
    )
    arguments = parser.parse_args()
    if arguments.api_url and arguments.with_languagetool:
        parser.error(
            "--api-url and --with-languagetool cannot be used together."
        )
    if arguments.request_timeout <= 0:
        parser.error("--request-timeout must be greater than zero.")
    evaluate(
        arguments.test_file,
        include_languagetool=arguments.with_languagetool,
        output_prefix=arguments.output_prefix,
        api_url=arguments.api_url,
        request_timeout=arguments.request_timeout,
    )
