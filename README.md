# Grammar Error Detection and Correction

This project is a browser-based grammar checker with a Python Flask API. The
frontend submits sentences or paragraphs; the backend splits the text and
returns a correction, category, identified error, and explanation for each
sentence.

## Project structure

- `frontend/`: HTML, CSS, JavaScript, and API URL configuration.
- `backend/app.py`: Flask API (`POST /correct` and `GET /health`).
- `backend/nlp/engine.py`: hand-written correction rules and optional
  LanguageTool integration.
- `backend/evaluation/`: CoNLL-2014 preparation, curated test cases, metrics,
  and evaluation outputs.
- `backend/tests/`: API, correction-engine, and preprocessing tests.
- `backend/TECHNICAL_REPORT.md`: assignment analysis, dataset method, results,
  failures, and answers to the analytical questions.

## Correction method

The default rules cover subject-verb agreement, verb tense and aspect,
articles and determiners, prepositions, pronoun agreement, singular/plural
nouns, and word order. They use context-dependent patterns such as changing
“I have seen him yesterday” to “I saw him yesterday.” Conservative mode skips
corrections inside double-quoted text and rejects some risky rewrites.

The project does not train or fine-tune a model. LanguageTool can be enabled
for inference; the Render Docker image installs Java 17 and downloads
LanguageTool. The deployed backend has been checked and evaluated, but its
`/health` response reported LanguageTool disabled and unavailable during that
run. The deployed frontend integration has not been verified from this
workspace.

## Install and run locally

Prerequisites: Python 3.11 or newer and pip. Java 17 or newer is only required
for local LanguageTool use.

From the project root, create the backend environment and install its
dependencies:

```powershell
Set-Location .\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

In the first PowerShell terminal, start Flask:

```powershell
$env:USE_LANGUAGETOOL = "false"
.\.venv\Scripts\python.exe app.py
```

In a second terminal from the repository root, serve the frontend:

```powershell
Set-Location .\frontend
python -m http.server 5500
```

Open `http://127.0.0.1:5500`. The local frontend configuration uses
`http://127.0.0.1:5000`; the local Flask API allows the documented localhost
origins.

Run backend tests and the curated evaluation from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe evaluation\evaluate.py
```

`POST /correct` accepts `{"text":"..."}` as JSON. It rejects invalid JSON,
non-string or empty text, text over 10,000 characters, and request bodies
over 128 KiB. The response
contains the five UI fields: `original`, `identified_error`,
`error_category`, `corrected`, and `explanation`. The frontend sends JSON
using `fetch()`, renders results without reloading, highlights changes, and
handles backend errors and 30-second request timeouts.

## CoNLL-2014 preparation

The supplied CoNLL archive contains SGML source documents, canonical M2
annotations under `noalt/`, and alternative-team data under `alt/`. The
preprocessor uses only `noalt/official-2014.0.m2` and
`noalt/official-2014.1.m2` as the two canonical annotator references. It does
not mix the alternative-team M2 file into the evaluation. The M2 source
records preserve sentence boundaries and token edits; preprocessing
detokenizes punctuation and common contractions without lowercasing text.

The archive itself is not part of this repository or the submission ZIP.
Place the provided `conll14st-test-data.tar.gz` in Downloads, then run from
the repository root:

```powershell
Set-Location .\backend
.\.venv\Scripts\python.exe evaluation\prepare_conll.py `
  --archive "$env:USERPROFILE\Downloads\conll14st-test-data.tar.gz" `
  --output evaluation\conll2014_prepared.csv
```

The converter writes the prepared CSV and
`evaluation\conll2014_prepared_summary.json`. It retains distinct
annotator-produced full-sentence references for each source sentence,
preserves repeated source text as separate records, maps only recognizable
M2 labels, reports unclassified labels, and stops rather than evaluating
malformed annotations or empty source sentences.

For the archive supplied with this revision, preprocessing completed with:

- 50 SGML source documents and 1,312 source sentences.
- 1,176 sentences with at least one correction and 136 with no correction
  from either canonical annotator.
- 5,708 valid annotation edit records and 2,376 unique sentence/reference
  pairs.
- 1,312 sentences with both annotator records; 1,064 have distinct
  full-sentence references.
- No empty source sentences, malformed annotation records, or duplicate
  source texts.

The category distribution is recorded in
`backend/evaluation/conll2014_prepared_summary.json`. Labels that do not map
reliably to the application's categories are reported as
`Other/Unclassified`; for example, CoNLL's `Trans` label means link
words/phrases, not word order.

## Evaluation

Evaluate the prepared CoNLL data from `backend/` using:

```powershell
.\.venv\Scripts\python.exe evaluation\evaluate.py `
  --test-file evaluation\conll2014_prepared.csv `
  --output-prefix conll2014
```

The output prefix keeps this run separate from the curated results and writes
`conll2014_metrics.json`, `conll2014_results.csv`, and
`conll2014_detailed_results.csv`. The aggregate JSON metrics are retained.
The comparison and per-sentence CSVs are generated reports, ignored by Git,
and can be recreated by rerunning this command. The original archive and
prepared corpus CSV are also excluded from version control and the project
ZIP.

The evaluator tests each source against **any** unique annotator reference,
so a valid alternative is not rejected for differing from an arbitrarily
chosen correction. Accuracy and exact-match accuracy are sentence-level
reference-set match rates. Precision, recall, and F0.5 use sentence-level
correction outcomes; a changed output that matches no valid reference is a
false positive and, when the references require a change, also a false
negative. These are not token-level ERRANT or official M2-scorer metrics.
GLEU/ERRANT was not run; no edit-level score is claimed.

### Evaluate the deployed Render API

After deploying the backend, evaluate the actual hosted correction service
from your computer. Keep the prepared CoNLL CSV local; the evaluator sends
each sentence to the backend and does not upload the dataset as a file.

```powershell
.\.venv\Scripts\python.exe evaluation\evaluate.py `
  --test-file evaluation\conll2014_prepared.csv `
  --api-url "https://grammarerrorcorrection-nlpapplications.onrender.com" `
  --output-prefix conll2014_render
```

Use the backend service's base URL without `/health` or `/correct`. The
evaluator checks `/health`, records whether LanguageTool is available, then
sends each test sentence to `/correct`. It writes `conll2014_render_metrics.json` and two CSV reports:
`conll2014_render_results.csv` and
`conll2014_render_detailed_results.csv`. The aggregate JSON is retained; the
CSV reports are ignored by Git and can be regenerated. This run measures the
service as deployed at evaluation time; it does not change or tune the
correction engine. It uses the same sentence-level metrics described above,
not ERRANT or official M2 scoring. The requests run sequentially and may take
several minutes for the full corpus. Increase `--request-timeout` if the
hosted service takes longer than the default 120 seconds to respond to a
request. Do not combine `--api-url` with `--with-languagetool`; the deployed
service uses its own Render configuration.

### Results on the supplied CoNLL archive

Both rule configurations were evaluated on the same 1,312 sentences and
2,376 references. The full machine-readable results are in
`backend/evaluation/conll2014_metrics.json`.

| Configuration | TP | FP | FN | TN | Precision | Recall | F0.5 | Accuracy / exact match | Overcorrection |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Basic rules | 0 | 2 | 901 | 410 | 0.0000 | 0.0000 | 0.0000 | 0.3125 | 0.0074 |
| Conservative rules | 0 | 2 | 901 | 410 | 0.0000 | 0.0000 | 0.0000 | 0.3125 | 0.0074 |

There are 136 CoNLL controls, and each configuration unnecessarily changed
one of them (1/136, or 0.74%). The low exact-match score and zero true
positives show that the current narrow rules do not generalize well to this
corpus. The official CoNLL references were used only for evaluation; rules
were not tuned against this test set.

The separate 35-sentence curated evaluation includes correct controls and
is retained for assignment demonstrations:

| Configuration | Precision | Recall | F0.5 | Exact match | Control overcorrection |
|---|---:|---:|---:|---:|---:|
| Basic rules | 0.9200 | 0.9200 | 0.9200 | 0.8857 | 0.2000 |
| Conservative rules | 1.0000 | 0.9200 | 0.9829 | 0.9429 | 0.0000 |

These curated results are not CoNLL results. LanguageTool metrics are not
included: Java is not available in this workstation's PATH, and the deployed
backend reported LanguageTool disabled during its CoNLL evaluation.

## Render deployment

The current architecture uses **two separate services**:

1. `backend/render.yaml` declares a Docker-based Flask API service with
   `rootDir: backend`. The Dockerfile provides Java 17, pre-downloads
   LanguageTool, and starts Gunicorn bound to Render's `$PORT`.
2. The frontend is static HTML/CSS/JavaScript in `frontend/`; no frontend
   service is declared in the Blueprint. It must be created separately in
   the Render dashboard.

### Backend setup

1. Push the project source (not the archive or prepared corpus) to the Git
   repository connected to Render.
2. In Render, create or sync a Blueprint using `backend/render.yaml`.
3. Set the Blueprint's `ALLOWED_ORIGINS` environment variable in the Render
   dashboard to the exact deployed frontend origin, such as
   `https://<your-frontend-service>.onrender.com` with no trailing slash.
   The Blueprint marks this value as manual because the service URL is not
   known in the source. Do not set it to `*`.
4. `USE_LANGUAGETOOL=true` is in the Blueprint. The Docker image installs
   Java and downloads LanguageTool at build time. `/health` reports whether
   it is available; if not, the rules remain available and health is
   `degraded` rather than failing the correction API.

Backend environment variables:

| Variable | Value/source |
|---|---|
| `USE_LANGUAGETOOL` | `true` in the Blueprint; Docker includes Java 17 and LanguageTool. |
| `ALLOWED_ORIGINS` | Manually set in Render to the exact frontend origin. |
| `PORT` | Assigned by Render; do not set a fixed production port. |

The backend uses only application code and runtime dependencies; it does not
need the CoNLL archive, prepared CSV, or evaluation scripts to serve
correction requests. Docker and Java are not available in this workstation's
PATH, so the production image was not built here. The deployed backend at
`https://grammarerrorcorrection-nlpapplications.onrender.com` responded to
health and correction requests. Its `/health` response was `ok`, but reported
`language_tool_enabled: false` and `language_tool_available: false`.

### Frontend setup and API connection

1. In Render, create a **Static Site** connected to this repository. Set the
   root directory to `frontend/`, leave the build command empty, and set the
   publish directory to `.` (relative to that root); no build step is needed.
2. `frontend/config.js` currently points to
   `https://grammarerrorcorrection-nlpapplications.onrender.com`. If the
   backend URL changes, update `productionApiBaseUrl` and redeploy the static
   site.
3. Add that same frontend origin to the backend's `ALLOWED_ORIGINS` value
   and redeploy/restart the backend if needed.

The setting currently has this form:

```javascript
const productionApiBaseUrl =
    "https://grammarerrorcorrection-nlpapplications.onrender.com";
```

### Production verification checklist

Set `$Frontend` to the frontend Static Site URL. The deployed backend URL is:

```powershell
$Backend = "https://grammarerrorcorrection-nlpapplications.onrender.com"
$Frontend = "https://<your-frontend-service>.onrender.com"
Invoke-RestMethod "$Backend/health"

$Body = @{ text = "She go to college every day. They were playing cricket." } |
    ConvertTo-Json
Invoke-RestMethod -Uri "$Backend/correct" `
  -Method Post `
  -ContentType "application/json" `
  -Body $Body
```

After deployment:

1. Confirm the backend service starts successfully in Render logs.
2. Open `$Backend/health`; expect HTTP 200 and inspect `status` and
   `language_tool_enabled` and `language_tool_available`. In the check
   performed for this revision, both LanguageTool fields were `false`, so the
   deployed service used the rules fallback.
3. Send the sample `/correct` POST above and check the JSON fields.
4. Open the deployed frontend and submit an incorrect sentence; confirm the
   correction, category, and explanation appear.
5. Submit a correct sentence and confirm it is unchanged.
6. Submit multiple sentences and verify a result per sentence.
7. Submit empty input and confirm the frontend shows validation without a
   request.
8. Temporarily stop the backend or use an invalid backend URL and confirm the
   UI displays a network error and re-enables the button.
9. Inspect browser developer-console and network tabs for JavaScript, CORS,
   or API errors.
10. Refresh the frontend and repeat a request.

## Known failure cases and limitations

The rule set is intentionally limited. On the supplied CoNLL data, it missed
most annotated corrections. The detailed CSV gives every input, reference,
and prediction. Examples include:

- It leaves “Genetic risk refers more to your chance…” unchanged even though
  the annotated reference removes “more”.
- It changes the correct phrase “We can not let it go” to “We can not let it
  goes” because a local subject-verb pattern does not recognize the
  causative construction.
- It capitalizes the fragment “social games)…” even though capitalization
  may be inherited from its preceding context; the changed output matches
  neither human reference.

Sentence-level exact match gives no partial credit and is sensitive to
annotator choices. A future study should use a validated M2/ERRANT scorer and
an independent development set before changing rules. No training was
performed on the CoNLL test references.
