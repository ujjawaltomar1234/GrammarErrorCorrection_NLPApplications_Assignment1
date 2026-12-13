# Grammar Error Correction Application: Technical Report

## 1. Problem and objectives

The application accepts English sentences or paragraphs, identifies
supported grammatical errors, assigns categories, proposes corrections, and
preserves input when no correction rule applies. A static HTML/CSS/JavaScript
frontend communicates with a Python Flask REST API.

## 2. Dataset source and structure

The supplied `conll14st-test-data.tar.gz` contains SGML documents and
stand-off annotation data. It has canonical annotator M2 files under `noalt/`
and alternative-team material under `alt/`. The archive contains 50 SGML
source documents. Each canonical file, `official-2014.0.m2` and
`official-2014.1.m2`, contains 1,312 source sentence records. The alternative
team's annotations and `official-2014.combined.m2` are not added as extra
references, avoiding duplicate or noncanonical test data.

The M2 source records preserve sentence token boundaries; M2 edits provide
token start/end offsets, error labels, and corrected token sequences.
Preprocessing normalizes whitespace and detokenizes punctuation and common
contractions without lowercasing source text. The M2 files do not include
document identifiers per sentence, so `source_id` is the aligned sentence
ordinal in both canonical files. Duplicate source text at distinct ordinals
would remain separate examples.

## 3. Preprocessing and annotation handling

`evaluation/prepare_conll.py` reads the archive directly and does not extract
the original tarball. For each sentence ordinal it checks that both M2 source
sentences agree, groups edits by annotator, applies each annotator's edits
from right to left, and stores the distinct corrected full-sentence strings
as alternative references. If an annotator provides no edit, the unchanged
source is retained as that annotator's reference. It does not choose one
correction arbitrarily.

The generated CSV includes source ID, input, a compatibility `expected`
field, JSON-encoded `references`, reference/annotator counts, mapped category,
correct-control flag, correction-edit count, and reference provenance. The
sidecar JSON records archive members, document and sentence counts, edit and
reference totals, malformed/empty/duplicate counts, and category
distributions. Malformed annotations, overlapping edits, or empty source
sentences stop conversion rather than silently producing partial evaluation
data.

For the supplied archive, conversion completed with:

| Dataset summary | Count |
|---|---:|
| SGML source documents | 50 |
| Unique source sentences | 1,312 |
| Sentences with any annotator correction | 1,176 |
| Sentences with no correction from either annotator | 136 |
| Valid annotation edit records across both files | 5,708 |
| Unique sentence/reference pairs after deduplication | 2,376 |
| Sentences with two annotator records | 1,312 |
| Sentences with distinct full-sentence references | 1,064 |
| Empty sources / malformed records / duplicate source texts | 0 / 0 / 0 |

The raw archive and generated full prepared CSV are not committed or included
in the project ZIP. The prepared CSV and its summary are generated locally;
the summary and evaluation metrics are retained as reproducible evidence.

## 4. Error categories

The converter maps only labels that align clearly with the application's
categories:

| M2 label(s) | Application category |
|---|---|
| `SVA` | Subject-verb agreement |
| `Vt`, `Vm`, `V0`, `Vform` | Verb tense and aspect |
| `ArtOrDet` | Article and determiner |
| `Prep` | Preposition |
| `Nn` | Singular/plural noun |
| `WOadv` | Incorrect word order |
| Other labels | Other/Unclassified |

The M2 README defines `Pform` as pronoun form, `Pref` as pronoun reference,
and `Trans` as link word/phrase errors; those are not silently labelled as
pronoun agreement or word order. The CoNLL category distribution, including
`Other/Unclassified`, is in `evaluation/conll2014_prepared_summary.json`.

The correction engine contains rules for subject-verb agreement, verb tense
and aspect, articles/determiners, prepositions, pronoun agreement,
singular/plural nouns, and word order. It also checks sentence-initial
capitalization. These categories are rule coverage, not a claim that all
corresponding errors in the corpus are detected.

## 5. Correction engine and LanguageTool

`nlp/engine.py` applies phrase-level hand-written rules, optional
LanguageTool suggestions, non-overlap checks, quoted-text filtering in
conservative mode, and a guard against some large rewrites. A context
dependent example is `"I have seen him yesterday."` → `"I saw him yesterday."`
because the finished-time cue selects simple past. An ambiguous example such
as `"She are many girls."` is flagged but not rewritten to another
meaning-changing sentence.

The project does not train or fine-tune a model and does not use a
Transformer. LanguageTool is an optional inference-time grammar library. The
Render Dockerfile installs Java 17 and downloads LanguageTool at image build
time. If its initialization fails, the engine falls back to the rules and
`/health` reports `degraded`. The deployed backend was checked on
2026-12-13; it returned `status: ok`, but reported
`language_tool_enabled: false` and `language_tool_available: false`. The
deployed endpoint was therefore evaluated as rules-only. Java and Docker are
not available in this workstation's PATH, so the image and LanguageTool
runtime were not tested locally.

## 6. Flask API

`POST /correct` accepts a JSON object with a `text` string. Flask validates
the content type, request shape, text type, empty input, and 10,000-character
limit, and 128 KiB request-body limit, then calls
`GrammarEngine.correct`. The JSON response contains only the fields
displayed by the interface:

```json
{
  "results": [
    {
      "original": "She go to college every day.",
      "identified_error": "go -> goes",
      "error_category": "Subject-verb agreement",
      "corrected": "She goes to college every day.",
      "explanation": "A third-person singular subject takes “goes” in the simple present."
    }
  ]
}
```

`GET /health` reports `status`, `language_tool_available`, and the active
correction engine. It remains HTTP 200 when LanguageTool is unavailable but
the rules are available. Flask's development entry point binds
`0.0.0.0:$PORT`; the Render Docker command starts Gunicorn bound to the same
Render-assigned port.

## 7. Frontend and service architecture

The application is deployed as two separate services: a Docker Flask API
declared in `backend/render.yaml`, and a static frontend that must be created
separately in Render. The backend does not serve the frontend.

`frontend/config.js` selects the local API for localhost and points production
traffic to `https://grammarerrorcorrection-nlpapplications.onrender.com`.
The backend's `ALLOWED_ORIGINS` must contain the exact static frontend origin;
the Blueprint asks for that value manually instead of enabling unrestricted
CORS. The deployed frontend integration has not been verified.

The frontend sends JSON with `fetch()`, validates the response structure,
escapes inserted text, displays one result per sentence, and highlights
changes. Empty input, HTTP failures, network failures, invalid JSON, and
30-second client timeouts produce visible status messages; the submit button
is re-enabled in all request outcomes.

## 8. Evaluation methodology and metrics

The CoNLL evaluation compares the basic rule configuration and conservative
rule configuration on the same 1,312 source sentences and 2,376 unique
references. A prediction is an exact sentence match when it equals any
annotator reference. A control is a source whose every reference is unchanged.
For sentence-level outcome counts, a changed prediction matching a correction
reference is a true positive; a changed output matching no reference is a
false positive and is also a false negative when references require a
correction. An unchanged output is a true negative when the source itself is
a reference, otherwise it is a false negative. Correct-control
overcorrection is the number of controls changed divided by the number of
controls.

Precision is `TP / (TP + FP)`, recall is `TP / (TP + FN)`, and
`F0.5 = (1 + 0.5^2) × precision × recall / (0.5^2 × precision + recall)`.
Accuracy and exact-match accuracy are both the fraction of sentences whose
prediction matches at least one retained reference. They are identical here
because this evaluation unit is a complete sentence. Sentence-level exact
match gives no partial credit; these metrics are not token-level ERRANT,
GLEU, or official M2-scorer results. No ERRANT/GLEU tool was run.

### CoNLL-2014 results

| Configuration | N | References | TP | FP | FN | TN | Precision | Recall | F0.5 | Accuracy / exact match | Overcorrection |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Basic rules | 1,312 | 2,376 | 0 | 2 | 901 | 410 | 0.0000 | 0.0000 | 0.0000 | 0.3125 | 0.0074 |
| Conservative rules | 1,312 | 2,376 | 0 | 2 | 901 | 410 | 0.0000 | 0.0000 | 0.0000 | 0.3125 | 0.0074 |

One of 136 unchanged-by-both-annotators controls was unnecessarily changed
in each configuration, an overcorrection rate of `1/136 = 0.74%`. The
zero true-positive count and low exact-match score show the narrow rule
coverage does not generalize well to this dataset. Rules were not tuned on
these official test references. Per-sentence outputs and machine-readable
metrics are saved in `evaluation/conll2014_detailed_results.csv` and
`evaluation/conll2014_metrics.json`.

### Deployed Render API evaluation

On 2026-12-13, the same 1,312 sentences were sent to
`https://grammarerrorcorrection-nlpapplications.onrender.com/correct`. The
health endpoint returned `status: ok`, but both `language_tool_enabled` and
`language_tool_available` were `false`, so LanguageTool did not contribute.

| Target | N | TP | FP | FN | TN | Precision | Recall | F0.5 | Exact match | Overcorrection |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Deployed Render API (rules fallback) | 1,312 | 0 | 1 | 901 | 410 | 0.0000 | 0.0000 | 0.0000 | 0.3125 | 0.0074 |

The deployed API results are saved in
`evaluation/conll2014_render_metrics.json` and
`evaluation/conll2014_render_results.csv`. These are sentence-level metrics,
not ERRANT or official M2 scores. The detailed output is excluded from
version control because it contains the corpus text.

### Separate curated evaluation

The 35-case curated set includes incorrect examples and correct controls and
is retained as a distinct assignment demonstration.

| Configuration | N | Precision | Recall | F0.5 | Exact match | Control overcorrection |
|---|---:|---:|---:|---:|---:|---:|
| Basic rules | 35 | 0.9200 | 0.9200 | 0.9200 | 0.8857 | 0.2000 |
| Conservative rules | 35 | 1.0000 | 0.9200 | 0.9829 | 0.9429 | 0.0000 |

These are curated-set results, not CoNLL-2014 scores. LanguageTool was not
evaluated locally because Java is not available in this workstation's PATH;
the deployed API check also found LanguageTool disabled.

## 9. Error analysis and limitations

Observed CoNLL cases include:

1. **Missed correction:** “Genetic risk refers more to your chance…” remains
   unchanged, while an annotator reference removes “more”.
2. **Incorrect correction:** “We can not let it go.” is changed to “We can
   not let it goes.” The local `it go` agreement rule does not account for
   the causative construction.
3. **Unnecessary capitalization:** a sentence fragment beginning
   “social games)…” is capitalized even though its capitalization depends on
   preceding discourse. The output matches neither human reference.

The rules miss most CoNLL references; the low score quantifies that gap.
Sentence splitting is punctuation-based and can mishandle abbreviations.
LanguageTool suggestions can vary by version. A broader independent
development set and a validated M2/ERRANT scorer would be appropriate future
work before rule changes are claimed to improve generalization.

## 10. Run and deployment instructions

Installation, local execution, archive preparation/evaluation, Render service
setup, environment variables, and a production verification checklist are
maintained in the root [README](../README.md). The raw archive, prepared
corpus, and model weights are not runtime requirements.

## 11. Analytical questions

### Q1. How does Flask communicate with the NLP engine?

The browser posts a JSON object to `/correct`. Flask validates the request
and passes the text to `GrammarEngine.correct`. The engine splits the text
into sentences, detects applicable edits, and returns corrections and
explanations. Flask serializes only the UI-facing fields to JSON.

### Q2. What is the role of `fetch()` and JSON?

`fetch()` sends the asynchronous HTTP POST request and receives the Flask
response without a page reload. JSON provides a structured representation of
the input and sentence-level corrections, categories, and explanations.

### Q3. How does a pretrained Transformer perform grammar correction?

This application does not run a Transformer. A sequence-to-sequence model
such as T5 encodes input tokens in context and generates an output sequence
conditioned on those representations. Pretrained inference uses existing
weights; this project neither trains nor fine-tunes one.

### Q4. How does the application avoid changing correct sentences?

The engine applies only matching rules. Conservative mode skips double-quoted
text and rejects some risky rewrites. The curated and CoNLL correct-control
sets measure overcorrection. These safeguards reduce but cannot eliminate
false positives; the CoNLL results include one unnecessary change among 136
controls.

### Q5. What are three limitations and improvements?

First, narrow rules miss many corpus errors; develop new rules only against
an independent development set and test on held-out data. Second, local
phrase rules can produce meaning-changing corrections such as “let it
goes”; use broader syntactic context and regression cases. Third,
sentence-level exact match gives no partial credit; validate an M2-compatible
edit scorer such as ERRANT and report its version and settings before
claiming token-level performance.
