import os

from flask import Flask, jsonify, request
from flask_cors import CORS

from nlp import GrammarEngine


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 128 * 1024

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS",
        (
            "http://127.0.0.1:5500,http://localhost:5500,"
            "http://127.0.0.1:8000,http://localhost:8000"
        ),
    ).split(",")
    if origin.strip()
]

CORS(
    app,
    resources={
        r"/*": {"origins": allowed_origins}
    },
)

use_language_tool = (
    os.getenv("USE_LANGUAGETOOL", "false").lower()
    == "true"
)

engine = GrammarEngine(
    use_languagetool=use_language_tool
)


@app.get("/")
def home():
    return jsonify(
        service="Grammar Correction API",
        status="online"
    )


@app.get("/health")
def health():
    language_tool_available = engine.tool is not None
    status = "ok"

    if use_language_tool and not language_tool_available:
        status = "degraded"

    return jsonify(
        status=status,
        language_tool_available=language_tool_available,
        correction_engine=(
            "LanguageTool and rules"
            if language_tool_available
            else "rules"
        ),
    )


@app.post("/correct")
def correct():
    if not request.is_json:
        return jsonify(
            error="Content-Type must be application/json."
        ), 415

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify(
            error="Request body must be a JSON object."
        ), 400

    text = data.get("text", "")

    if not isinstance(text, str):
        return jsonify(
            error="The text field must be a string."
        ), 400

    text = text.strip()

    if not text:
        return jsonify(
            error="Please enter text to check."
        ), 400

    if len(text) > 10000:
        return jsonify(
            error="Text exceeds the 10,000-character limit."
        ), 413

    try:
        analysis = engine.correct(text)
    except Exception:
        app.logger.exception("Grammar analysis failed")

        return jsonify(
            error="The grammar engine could not process the request."
        ), 500

    results = []
    language_tool_failed = any(
        sentence["language_tool_failed"]
        for sentence in analysis
    )

    for sentence in analysis:
        results.append(
            {
                "original": sentence["original"],
                "identified_error": sentence["identified_error"],
                "error_category": sentence[
                    "error_category"
                ],
                "corrected": sentence["corrected"],
                "explanation": sentence["explanation"],
            }
        )

    response = {"results": results}

    if language_tool_failed:
        response["warning"] = (
            "LanguageTool failed or timed out; results use rule-based "
            "corrections only."
        )

    return jsonify(response)


@app.errorhandler(404)
def endpoint_not_found(_error):
    return jsonify(
        error="Endpoint not found."
    ), 404


@app.errorhandler(405)
def method_not_allowed(_error):
    return jsonify(
        error="Method not allowed."
    ), 405


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify(
        error="Request body exceeds the allowed size."
    ), 413


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
    )