const textArea = document.querySelector("#text");
const checkButton = document.querySelector(
    "#check-grammar"
);
const clearButton = document.querySelector("#clear");
const outputSection = document.querySelector(
    "#output-section"
);
const resultsContainer = document.querySelector(
    "#results"
);
const statusElement = document.querySelector("#status");
const characterCount = document.querySelector(
    "#character-count"
);

const apiBaseUrl = (
    window.APP_CONFIG?.API_BASE_URL || ""
).replace(/\/$/, "");


function escapeHtml(value) {
    return String(value).replace(
        /[&<>"']/g,
        character => ({
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        })[character]
    );
}


function normalizeCorrectionResponse(data) {
    if (!data || !Array.isArray(data.results)) {
        return null;
    }

    if (
        data.warning !== undefined &&
        typeof data.warning !== "string"
    ) {
        return null;
    }

    const results = [];

    for (const result of data.results) {
        if (
            !result ||
            typeof result.original !== "string" ||
            typeof result.error_category !== "string" ||
            typeof result.corrected !== "string" ||
            typeof result.explanation !== "string"
        ) {
            return null;
        }

        let identifiedError = result.identified_error;

        if (typeof identifiedError !== "string") {
            if (
                !Array.isArray(result.edits) ||
                !result.edits.every(edit =>
                    edit &&
                    typeof edit.original === "string" &&
                    typeof edit.replacement === "string"
                )
            ) {
                return null;
            }

            identifiedError = result.edits.length
                ? result.edits.map(edit =>
                    `${edit.original} -> ${edit.replacement || "remove"}`
                ).join(", ")
                : "No grammatical error identified";
        }

        results.push({
            original: result.original,
            identified_error: identifiedError,
            error_category: result.error_category,
            corrected: result.corrected,
            explanation: result.explanation
        });
    }

    return {
        results,
        warning: data.warning || ""
    };
}


function findTextDifference(original, corrected) {
    const originalCharacters = Array.from(original);
    const correctedCharacters = Array.from(corrected);
    let start = 0;

    while (
        start < originalCharacters.length &&
        start < correctedCharacters.length &&
        originalCharacters[start] === correctedCharacters[start]
    ) {
        start += 1;
    }

    while (
        start > 0 &&
        /[A-Za-z0-9_]/.test(originalCharacters[start - 1])
    ) {
        start -= 1;
    }

    let originalEnd = originalCharacters.length;
    let correctedEnd = correctedCharacters.length;

    while (
        originalEnd > start &&
        correctedEnd > start &&
        originalCharacters[originalEnd - 1] ===
            correctedCharacters[correctedEnd - 1]
    ) {
        originalEnd -= 1;
        correctedEnd -= 1;
    }

    while (
        originalEnd < originalCharacters.length &&
        /[A-Za-z0-9_]/.test(originalCharacters[originalEnd])
    ) {
        originalEnd += 1;
    }

    while (
        correctedEnd < correctedCharacters.length &&
        /[A-Za-z0-9_]/.test(correctedCharacters[correctedEnd])
    ) {
        correctedEnd += 1;
    }

    return {
        originalStart: start,
        originalEnd,
        correctedStart: start,
        correctedEnd,
    };
}

function findUnresolvedWord(original, identifiedError) {
    const match = identifiedError.match(
        /(?:^|,\s*)([A-Za-z]+) \(agreement issue; no safe correction\)/i
    );

    if (!match) {
        return null;
    }

    const word = match[1];
    const start = original.toLowerCase().indexOf(word.toLowerCase());

    if (start < 0) {
        return null;
    }

    const before = original[start - 1] || "";
    const after = original[start + word.length] || "";

    if (
        /[A-Za-z0-9_]/.test(before) ||
        /[A-Za-z0-9_]/.test(after)
    ) {
        return null;
    }

    return {
        start,
        end: start + word.length
    };
}


function renderHighlightedText(text, start, end, className) {
    const codeUnitStart = Array.from(text)
        .slice(0, start)
        .join("")
        .length;
    const codeUnitEnd = Array.from(text)
        .slice(0, end)
        .join("")
        .length;

    return (
        escapeHtml(text.slice(0, codeUnitStart)) +
        (
            codeUnitEnd > codeUnitStart
                ? `<mark class="${className}">` +
                    `${escapeHtml(text.slice(codeUnitStart, codeUnitEnd))}` +
                    "</mark>"
                : ""
        ) +
        escapeHtml(text.slice(codeUnitEnd))
    );
}


textArea.addEventListener("input", () => {
    characterCount.textContent =
        `${textArea.value.length} / 10,000 characters`;
});


clearButton.addEventListener("click", () => {
    textArea.value = "";
    resultsContainer.innerHTML = "";
    outputSection.classList.add("hidden");
    statusElement.textContent = "";
    characterCount.textContent =
        "0 / 10,000 characters";
    textArea.focus();
});


checkButton.addEventListener("click", async () => {
    const text = textArea.value.trim();

    if (!text) {
        statusElement.textContent =
            "Please enter a sentence or paragraph.";

        textArea.focus();
        return;
    }

    if (
        !apiBaseUrl ||
        apiBaseUrl.includes("YOUR-RENDER")
    ) {
        statusElement.textContent =
            "Configure the Render API URL in config.js.";

        return;
    }

    checkButton.disabled = true;
    checkButton.textContent = "Checking…";
    statusElement.textContent =
        "Analyzing grammar…";
    let requestTimeout;

    try {
        const requestController = new AbortController();
        requestTimeout = window.setTimeout(
            () => requestController.abort(),
            30000
        );
        const response = await fetch(
            `${apiBaseUrl}/correct`,
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({ text }),
                signal: requestController.signal
            }
        );

        let responseData;

        try {
            responseData = await response.json();
        } catch {
            throw new Error(
                "The backend returned an invalid JSON response."
            );
        }

        if (!response.ok) {
            throw new Error(
                responseData.error || "The request failed."
            );
        }

        const data = normalizeCorrectionResponse(responseData);

        if (!data) {
            throw new Error(
                "The backend returned an invalid response."
            );
        }

        resultsContainer.innerHTML =
            data.results.map(
                (result, index) => {
                    const difference = findTextDifference(
                        result.original,
                        result.corrected
                    );
                    const unresolvedWord = (
                        result.corrected === result.original
                    )
                        ? findUnresolvedWord(
                            result.original,
                            result.identified_error
                        )
                        : null;
                    const originalStart = unresolvedWord
                        ? unresolvedWord.start
                        : difference.originalStart;
                    const originalEnd = unresolvedWord
                        ? unresolvedWord.end
                        : difference.originalEnd;
                    const correctedStart = unresolvedWord
                        ? unresolvedWord.start
                        : difference.correctedStart;
                    const correctedEnd = unresolvedWord
                        ? unresolvedWord.end
                        : difference.correctedEnd;

                    return `
                        <article class="result-card${unresolvedWord ? " unresolved-card" : ""}">
                        <h3>
                            Sentence ${index + 1}
                            ${unresolvedWord ? '<span class="clarification-badge">Needs clarification</span>' : ""}
                        </h3>

                        <div class="result-grid">
                            <div class="result-field full-width">
                                <span class="field-label">
                                    Original sentence
                                </span>

                                <p>
                                    ${renderHighlightedText(
                                        result.original,
                                        originalStart,
                                        originalEnd,
                                        unresolvedWord
                                            ? "uncertain-highlight"
                                            : "incorrect-highlight"
                                    )}
                                </p>
                            </div>

                            <div class="result-field ${unresolvedWord ? "unresolved-field" : "error-field"}">
                                <span class="field-label">
                                    Identified grammatical error
                                </span>

                                <p>
                                    ${escapeHtml(
                                        result.identified_error
                                    )}
                                </p>
                            </div>

                            <div class="result-field">
                                <span class="field-label">
                                    Error category
                                </span>

                                <p>
                                    <span class="category-badge">
                                        ${escapeHtml(
                                            result.error_category
                                        )}
                                    </span>
                                </p>
                            </div>

                            <div class="result-field ${unresolvedWord ? "unchanged-field" : "corrected-field"} full-width">
                                <span class="field-label">
                                    ${unresolvedWord ? "Corrected sentence (no safe change applied)" : "Corrected sentence"}
                                </span>

                                <p>
                                    ${renderHighlightedText(
                                        result.corrected,
                                        correctedStart,
                                        correctedEnd,
                                        unresolvedWord
                                            ? "uncertain-highlight"
                                            : "corrected-highlight"
                                    )}
                                </p>
                            </div>

                            <div class="result-field full-width">
                                <span class="field-label">
                                    Correction explanation or suggestion
                                </span>

                                <p>
                                    ${escapeHtml(
                                        result.explanation
                                    )}
                                </p>
                            </div>
                        </div>
                    </article>
                    `;
                }
            ).join("");

        outputSection.classList.remove("hidden");

        const analysisSummary =
            `${data.results.length} sentence` +
            `${data.results.length === 1 ? "" : "s"}` +
            " analyzed.";
        statusElement.textContent = data.warning
            ? `${data.warning} ${analysisSummary}`
            : analysisSummary;

        outputSection.scrollIntoView({
            behavior: "smooth",
            block: "start"
        });
    } catch (error) {
        const message = error.name === "AbortError"
            ? "The request timed out after 30 seconds."
            : error.message;
        statusElement.textContent =
            `Unable to analyze the text: ${message}`;
    } finally {
        if (requestTimeout !== undefined) {
            window.clearTimeout(requestTimeout);
        }
        checkButton.disabled = false;
        checkButton.textContent = "Check Grammar";
    }
});