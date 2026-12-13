"""Prepare CoNLL-2014 M2 references for sentence-level evaluation."""
import argparse
import csv
import io
import json
import re
import tarfile
from collections import Counter
from pathlib import Path


FIELDNAMES = [
    "id",
    "source_id",
    "input",
    "expected",
    "references",
    "reference_count",
    "annotator_count",
    "category",
    "is_correct",
    "correction_edits",
    "reference_details",
]
OFFICIAL_M2_FILES = {
    "official-2014.0.m2",
    "official-2014.1.m2",
}


def normalize_sentence(text):
    text = re.sub(r"\s+", " ", text.strip())
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    text = re.sub(r"([\(\[\{])\s+", r"\1", text)
    text = re.sub(r"\s+([\)\]\}])", r"\1", text)
    return re.sub(
        r"\s+(n't|'s|'re|'ve|'ll|'d|'m)\b",
        r"\1",
        text,
        flags=re.IGNORECASE,
    )


def category_for(label):
    normalized = label.strip().lower().replace("_", "")

    if normalized in {"sva", "subjectverbagreement"}:
        return "Subject-verb agreement"
    if normalized in {"vt", "vm", "v0", "vform", "vtense", "vtime"}:
        return "Verb tense and aspect"
    if normalized in {"artordet", "det", "article"}:
        return "Article and determiner"
    if normalized == "prep":
        return "Preposition"
    if normalized == "nn" or normalized == "nounnumber":
        return "Singular/plural noun"
    if normalized == "woadv":
        return "Incorrect word order"

    return "Other/Unclassified"


def apply_edits(tokens, edits):
    corrected = list(tokens)
    ordered_edits = sorted(
        edits,
        key=lambda edit: (edit[0], edit[1], edit[2]),
        reverse=True,
    )

    for start, end, replacement in ordered_edits:
        corrected[start:end] = replacement

    return corrected


def _parse_m2_lines(lines, source_file):
    records = []
    stats = {
        "source_sentences": 0,
        "empty_sentences": 0,
        "malformed_records": 0,
        "annotation_records": 0,
        "error_tags": Counter(),
        "error_categories": Counter(),
    }
    sentence_tokens = None
    annotations = []
    source_id = 0

    def flush_sentence():
        nonlocal source_id

        if sentence_tokens is None:
            return

        source_id += 1
        stats["source_sentences"] += 1
        original = normalize_sentence(" ".join(sentence_tokens))

        if not original:
            stats["empty_sentences"] += 1
            return

        by_annotator = {}
        for start, end, label, replacement, annotator in annotations:
            by_annotator.setdefault(annotator, []).append(
                (start, end, label, replacement)
            )

        if not by_annotator:
            by_annotator[source_file] = []

        reference_details = []
        for annotator, annotator_edits in sorted(by_annotator.items()):
            ordered = sorted(annotator_edits, key=lambda edit: (edit[0], edit[1]))
            overlaps = any(
                current[0] < previous[1]
                for previous, current in zip(ordered, ordered[1:])
            )
            if overlaps:
                stats["malformed_records"] += 1
                continue

            token_edits = [
                (start, end, replacement)
                for start, end, _, replacement in annotator_edits
            ]
            expected = normalize_sentence(
                " ".join(apply_edits(sentence_tokens, token_edits))
            )
            categories = sorted(
                {
                    category_for(label)
                    for _, _, label, _ in annotator_edits
                }
            )
            reference_details.append(
                {
                    "source_file": source_file,
                    "annotator": annotator,
                    "expected": expected,
                    "categories": categories,
                    "correction_edits": len(annotator_edits),
                }
            )

        if not reference_details:
            return

        references = list(
            dict.fromkeys(
                detail["expected"] for detail in reference_details
            )
        )
        categories = sorted(
            {
                category
                for detail in reference_details
                for category in detail["categories"]
            }
        )
        correction_edits = sum(
            detail["correction_edits"]
            for detail in reference_details
        )
        records.append(
            {
                "source_id": source_id,
                "input": original,
                "expected": references[0],
                "references": references,
                "reference_count": len(references),
                "annotator_count": len(reference_details),
                "category": (
                    "; ".join(categories)
                    if categories
                    else "Correct control"
                ),
                "is_correct": int(all(ref == original for ref in references)),
                "correction_edits": correction_edits,
                "reference_details": reference_details,
            }
        )

    for line_number, raw_line in enumerate(lines, start=1):
        line = raw_line.rstrip("\r\n")

        if not line:
            flush_sentence()
            sentence_tokens = None
            annotations = []
            continue

        if line.startswith("S "):
            flush_sentence()
            sentence_tokens = line[2:].split()
            annotations = []
            continue

        if line.startswith("S"):
            flush_sentence()
            sentence_tokens = None
            annotations = []
            stats["malformed_records"] += 1
            continue

        if not line.startswith("A "):
            if line.startswith("A"):
                stats["malformed_records"] += 1
            continue

        if sentence_tokens is None:
            stats["malformed_records"] += 1
            continue

        fields = line.split("|||")
        header = fields[0].split()

        if len(header) < 3 or len(fields) < 6:
            stats["malformed_records"] += 1
            continue

        try:
            start = int(header[1])
            end = int(header[2])
        except ValueError:
            stats["malformed_records"] += 1
            continue

        label = fields[1].strip()
        replacement_text = fields[2].strip()
        annotator = fields[-1].strip()

        if (
            not label
            or not annotator
            or start < 0
            or end < start
            or end > len(sentence_tokens)
        ):
            stats["malformed_records"] += 1
            continue

        if label.lower() == "noop" or replacement_text == "-NONE-":
            continue

        replacement = replacement_text.split() if replacement_text else []
        annotations.append(
            (start, end, label, replacement, annotator)
        )
        stats["annotation_records"] += 1
        stats["error_tags"][label] += 1
        stats["error_categories"][category_for(label)] += 1

    flush_sentence()
    return records, stats


def parse_m2_lines(lines):
    """Parse one M2 reference file into source sentences and references."""
    records, _ = _parse_m2_lines(lines, "<input>")
    return records


def _merge_documents(documents):
    if not documents:
        raise ValueError("No CoNLL-2014 M2 files were selected.")

    indexed_documents = []
    for source_file, records, stats in documents:
        indexed_documents.append(
            (source_file, {row["source_id"]: row for row in records}, stats)
        )

    source_ids = sorted(indexed_documents[0][1])
    for source_file, rows_by_id, _ in indexed_documents[1:]:
        if sorted(rows_by_id) != source_ids:
            raise ValueError(
                f"Source sentence records in {source_file} do not align "
                "with the first M2 reference file."
            )

    merged = []
    for source_id in source_ids:
        source_rows = [
            rows_by_id[source_id]
            for _, rows_by_id, _ in indexed_documents
        ]
        original = source_rows[0]["input"]
        if any(row["input"] != original for row in source_rows[1:]):
            raise ValueError(
                f"M2 reference files disagree on source sentence {source_id}."
            )

        details = [
            detail
            for row in source_rows
            for detail in row["reference_details"]
        ]
        references = list(
            dict.fromkeys(detail["expected"] for detail in details)
        )
        categories = sorted(
            {
                category
                for detail in details
                for category in detail["categories"]
            }
        )
        merged.append(
            {
                "source_id": source_id,
                "input": original,
                "expected": references[0],
                "references": references,
                "reference_count": len(references),
                "annotator_count": len(details),
                "category": (
                    "; ".join(categories)
                    if categories
                    else "Correct control"
                ),
                "is_correct": int(all(ref == original for ref in references)),
                "correction_edits": sum(
                    detail["correction_edits"] for detail in details
                ),
                "reference_details": details,
            }
        )

    return merged


def _summary_for(rows, documents, source_document_count=0):
    error_tags = Counter()
    error_categories = Counter()
    malformed_records = 0
    empty_sentences = 0
    annotation_records = 0

    for _, _, stats in documents:
        error_tags.update(stats["error_tags"])
        error_categories.update(stats["error_categories"])
        malformed_records += stats["malformed_records"]
        empty_sentences += stats["empty_sentences"]
        annotation_records += stats["annotation_records"]

    source_text_counts = Counter(row["input"] for row in rows)
    return {
        "source_files": [source_file for source_file, _, _ in documents],
        "source_documents": source_document_count,
        "source_sentences": len(rows),
        "annotated_sentences": sum(
            row["correction_edits"] > 0 for row in rows
        ),
        "annotation_records": annotation_records,
        "sentences_with_multiple_annotators": sum(
            row["annotator_count"] > 1 for row in rows
        ),
        "sentences_with_multiple_references": sum(
            row["reference_count"] > 1 for row in rows
        ),
        "sentences_without_corrections": sum(
            row["is_correct"] == 1 for row in rows
        ),
        "reference_pairs": sum(row["reference_count"] for row in rows),
        "empty_sentences": empty_sentences,
        "malformed_records": malformed_records,
        "duplicate_source_texts": sum(
            count > 1 for count in source_text_counts.values()
        ),
        "error_tag_distribution": dict(sorted(error_tags.items())),
        "error_category_distribution": dict(
            sorted(error_categories.items())
        ),
        "reference_policy": (
            "Unique full-sentence corrections from each canonical noalt "
            "annotator file are retained as alternative references."
        ),
    }


def _write_rows(rows, output_file):
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with output_file.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:
        writer = csv.DictWriter(file, fieldnames=FIELDNAMES)
        writer.writeheader()
        for row_id, source_row in enumerate(rows, start=1):
            row = dict(source_row)
            row["id"] = row_id
            row["references"] = json.dumps(
                row["references"],
                ensure_ascii=False,
            )
            row["reference_details"] = json.dumps(
                row["reference_details"],
                ensure_ascii=False,
            )
            writer.writerow(row)


def _write_summary(summary, output_file):
    summary_file = output_file.with_name(
        f"{output_file.stem}_summary.json"
    )
    with summary_file.open("w", encoding="utf-8") as file:
        json.dump(summary, file, ensure_ascii=False, indent=2)
    return summary_file


def convert_files(input_files, output_file):
    documents = []
    for input_file in input_files:
        with input_file.open(encoding="utf-8") as file:
            records, stats = _parse_m2_lines(file, input_file.name)
        documents.append((str(input_file), records, stats))

    malformed = sum(stats["malformed_records"] for _, _, stats in documents)
    empty = sum(stats["empty_sentences"] for _, _, stats in documents)
    if malformed or empty:
        raise ValueError(
            "M2 input contains malformed records or empty source sentences "
            f"(malformed={malformed}, empty={empty}); no CSV was written."
        )

    rows = _merge_documents(documents)
    _write_rows(rows, output_file)
    _write_summary(_summary_for(rows, documents), output_file)
    return len(rows)


def convert_archive(archive_file, output_file):
    """Read canonical noalt M2 references without extracting the archive."""
    documents = []
    source_files = []

    try:
        archive = tarfile.open(archive_file, mode="r:gz")
    except (OSError, tarfile.TarError) as error:
        raise ValueError(
            f"Could not open CoNLL-2014 archive: {archive_file}"
        ) from error

    with archive:
        members = [
            member
            for member in archive.getmembers()
            if member.isfile()
            and Path(member.name).name in OFFICIAL_M2_FILES
            and "/noalt/" in f"/{member.name}/"
        ]
        members.sort(key=lambda member: member.name)
        if not members:
            raise ValueError(
                "No canonical official-2014.0.m2 or "
                "official-2014.1.m2 files were found under noalt/."
            )

        for member in members:
            stream = archive.extractfile(member)
            if stream is None:
                raise ValueError(
                    f"Could not read archive member: {member.name}"
                )
            with stream, io.TextIOWrapper(
                stream,
                encoding="utf-8",
            ) as text_stream:
                records, stats = _parse_m2_lines(
                    text_stream,
                    Path(member.name).name,
                )
            documents.append((member.name, records, stats))
            source_files.append(member.name)

        malformed = sum(
            stats["malformed_records"]
            for _, _, stats in documents
        )
        empty = sum(
            stats["empty_sentences"]
            for _, _, stats in documents
        )
        if malformed or empty:
            raise ValueError(
                "The archive contains malformed annotations or empty "
                f"source sentences (malformed={malformed}, empty={empty}); "
                "no CSV was written."
            )

        rows = _merge_documents(documents)
        sgml_member = next(
            (
                member
                for member in archive.getmembers()
                if member.isfile()
                and member.name.endswith(
                    "noalt/official-2014.0.sgml"
                )
            ),
            None,
        )
        source_document_count = 0
        if sgml_member is not None:
            sgml_stream = archive.extractfile(sgml_member)
            if sgml_stream is not None:
                sgml_text = sgml_stream.read().decode(
                    "utf-8",
                    errors="replace",
                )
                source_document_count = len(
                    re.findall(r"<DOC(?:\s|>)", sgml_text, re.IGNORECASE)
                )

    summary = _summary_for(
        rows,
        documents,
        source_document_count=source_document_count,
    )
    summary["archive"] = Path(archive_file).name
    _write_rows(rows, output_file)
    summary_file = _write_summary(summary, output_file)
    return len(rows), source_files, summary, summary_file


def main():
    parser = argparse.ArgumentParser(
        description=(
            "Prepare CoNLL-2014 M2 annotations as multi-reference "
            "sentence-level CSV."
        )
    )
    parser.add_argument(
        "m2_files",
        nargs="*",
        type=Path,
        help="One or more aligned official CoNLL-2014 M2 files.",
    )
    parser.add_argument(
        "--archive",
        type=Path,
        help="Official conll14st-test-data.tar.gz archive.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name(
            "conll2014_prepared.csv"
        ),
        help="Path for the prepared CSV output.",
    )
    args = parser.parse_args()
    if bool(args.archive) == bool(args.m2_files):
        parser.error("provide either --archive OR one or more M2 files")

    if args.archive:
        count, source_files, summary, summary_file = convert_archive(
            args.archive,
            args.output,
        )
        print("Processed canonical CoNLL-2014 files:")
        for source_file in source_files:
            print(f"  - {source_file}")
    else:
        count = convert_files(args.m2_files, args.output)
        summary_file = args.output.with_name(
            f"{args.output.stem}_summary.json"
        )
        with summary_file.open(encoding="utf-8") as file:
            summary = json.load(file)

    print(f"Wrote {count} source sentences to {args.output}")
    print(f"Summary: {summary_file}")
    for key in (
        "source_documents",
        "source_sentences",
        "annotated_sentences",
        "annotation_records",
        "sentences_with_multiple_annotators",
        "sentences_with_multiple_references",
        "sentences_without_corrections",
    ):
        print(f"{key.replace('_', ' ').title()}: {summary[key]}")
    print(
        "Error categories: "
        + json.dumps(
            summary["error_category_distribution"],
            ensure_ascii=False,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
