import csv
import io
import json
import tarfile

import pytest

import evaluation.evaluate as evaluator
from evaluation.prepare_conll import (
    convert_archive,
    convert_files,
    category_for,
    parse_m2_lines,
)


def test_m2_annotations_are_converted_to_input_reference_pairs():
    rows = parse_m2_lines(
        [
            "S She go to class .\n",
            "A 1 2|||SVA|||goes|||REQUIRED|||-NONE-|||0\n",
            "\n",
            "S They play outside .\n",
            "\n",
        ]
    )

    assert rows[0]["input"] == "She go to class."
    assert rows[0]["references"] == ["She goes to class."]
    assert rows[0]["category"] == "Subject-verb agreement"
    assert rows[0]["is_correct"] == 0
    assert rows[1]["input"] == "They play outside."
    assert rows[1]["references"] == ["They play outside."]
    assert rows[1]["category"] == "Correct control"
    assert rows[1]["is_correct"] == 1


def test_m2_tokens_are_detokenized_without_losing_contractions():
    rows = parse_m2_lines(
        [
            "S I do n't know .\n",
            "\n",
        ]
    )

    assert rows[0]["input"] == "I don't know."
    assert rows[0]["expected"] == "I don't know."



def test_official_archive_conversion_keeps_alternative_references(tmp_path):
    archive_path = tmp_path / "conll14-test.tar.gz"
    output_path = tmp_path / "prepared" / "conll2014_prepared.csv"
    corrected_reference = (
        "S She go to class .\n"
        "A 1 2|||SVA|||goes|||REQUIRED|||-NONE-|||0\n"
        "\n"
        "S They play outside .\n"
        "\n"
    ).encode("utf-8")
    unchanged_reference = (
        "S She go to class .\n"
        "\n"
        "S They play outside .\n"
        "\n"
    ).encode("utf-8")

    with tarfile.open(archive_path, "w:gz") as archive:
        for name, content in (
            (
                "conll14st-test-data/noalt/official-2014.0.m2",
                corrected_reference,
            ),
            (
                "conll14st-test-data/noalt/official-2014.1.m2",
                unchanged_reference,
            ),
            (
                "conll14st-test-data/alt/official-2014.0.m2",
                corrected_reference,
            ),
        ):
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))

    count, source_files, summary, _ = convert_archive(
        archive_path,
        output_path,
    )

    with output_path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))

    assert count == 2
    assert len(source_files) == 2
    assert all("/noalt/" in name for name in source_files)
    assert [row["id"] for row in rows] == ["1", "2"]
    assert rows[0]["expected"] == "She goes to class."
    assert json.loads(rows[0]["references"]) == [
        "She goes to class.",
        "She go to class.",
    ]
    assert rows[0]["reference_count"] == "2"
    assert rows[1]["is_correct"] == "1"
    assert summary["source_sentences"] == 2
    assert summary["sentences_with_multiple_annotators"] == 2
    assert summary["sentences_with_multiple_references"] == 1


def test_multi_reference_evaluation_accepts_any_annotator_reference(
    tmp_path,
    monkeypatch,
):
    archive_path = tmp_path / "sample.tar.gz"
    output = tmp_path / "prepared.csv"
    corrected = (
        "S She go to class .\n"
        "A 1 2|||SVA|||goes|||REQUIRED|||-NONE-|||0\n"
        "\n"
        "S They play outside .\n"
        "\n"
    ).encode("utf-8")
    unchanged = (
        "S She go to class .\n"
        "\n"
        "S They play outside .\n"
        "\n"
    ).encode("utf-8")

    with tarfile.open(archive_path, "w:gz") as archive:
        for name, content in (
            ("noalt/official-2014.0.m2", corrected),
            ("noalt/official-2014.1.m2", unchanged),
        ):
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))

    convert_archive(archive_path, output)

    monkeypatch.setattr(evaluator, "RESULT_FILE", tmp_path / "details.csv")
    monkeypatch.setattr(evaluator, "SUMMARY_FILE", tmp_path / "metrics.json")
    monkeypatch.setattr(
        evaluator,
        "COMPARISON_FILE",
        tmp_path / "comparison.csv",
    )

    summary = evaluator.evaluate(output)

    assert summary["test_sentences"] == 2
    assert summary["reference_pairs"] == 3
    with output.open(encoding="utf-8", newline="") as file:
        prepared_rows = list(csv.DictReader(file))
    assert json.loads(prepared_rows[0]["references"]) == [
        "She goes to class.",
        "She go to class.",
    ]
    for metrics in summary["configurations"].values():
        assert metrics["true_positives"] == 1
        assert metrics["true_negatives"] == 1
        assert metrics["exact_match_accuracy"] == 1.0


def test_unreliable_m2_categories_are_not_forced():
    assert category_for("SVA") == "Subject-verb agreement"
    assert category_for("Nn") == "Singular/plural noun"
    assert category_for("Trans") == "Other/Unclassified"
    assert category_for("Pref") == "Other/Unclassified"


def test_malformed_m2_annotation_fails_without_creating_output(tmp_path):
    source = tmp_path / "malformed.m2"
    source.write_text(
        "S She go to class .\n"
        "A invalid 2|||SVA|||goes|||REQUIRED|||-NONE-|||0\n",
        encoding="utf-8",
    )
    output = tmp_path / "prepared.csv"

    with pytest.raises(ValueError, match="malformed"):
        convert_files([source], output)

    assert not output.exists()
