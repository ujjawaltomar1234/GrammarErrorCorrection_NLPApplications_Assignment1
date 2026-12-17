import sys
from types import SimpleNamespace

from nlp import GrammarEngine


def test_supported_error_categories_are_corrected():
    engine = GrammarEngine(use_languagetool=False)
    examples = [
        (
            "She go to college every day.",
            "She goes to college every day.",
            "Subject-verb agreement",
        ),
        (
            "I have seen him yesterday.",
            "I saw him yesterday.",
            "Verb tense and aspect",
        ),
        (
            "He bought an university book.",
            "He bought a university book.",
            "Article and determiner",
        ),
        (
            "I am interested on NLP.",
            "I am interested in NLP.",
            "Preposition",
        ),
        (
            "These book are expensive.",
            "These books are expensive.",
            "Singular/plural noun",
        ),
        (
            "The boy hurt themselves.",
            "The boy hurt himself.",
            "Pronoun agreement",
        ),
    ]

    for original, expected, category in examples:
        result = engine.analyze_sentence(original)
        assert result["corrected"] == expected
        assert category in result["error_categories"]


def test_context_dependent_past_tense_correction():
    engine = GrammarEngine(use_languagetool=False)

    result = engine.analyze_sentence(
        "I have seen him yesterday."
    )

    assert result["corrected"] == "I saw him yesterday."
    assert result["error_category"] == "Verb tense and aspect"


def test_have_takes_past_participle():
    engine = GrammarEngine(use_languagetool=False)

    result = engine.analyze_sentence(
        "She has finish the assignment."
    )

    assert result["corrected"] == (
        "She has finished the assignment."
    )
    assert result["error_category"] == "Verb tense and aspect"


def test_first_person_subject_takes_base_verb():
    engine = GrammarEngine(use_languagetool=False)

    result = engine.analyze_sentence(
        "I goes to school every day."
    )

    assert result["corrected"] == (
        "I go to school every day."
    )
    assert result["error_category"] == "Subject-verb agreement"


def test_removing_unnecessary_preposition_preserves_spacing():
    engine = GrammarEngine(use_languagetool=False)

    result = engine.analyze_sentence(
        "She discussed about the research proposal."
    )

    assert result["corrected"] == (
        "She discussed the research proposal."
    )
    assert result["error_category"] == "Preposition"


def test_ambiguous_plural_predicate_is_not_rewritten_as_singular():
    engine = GrammarEngine(use_languagetool=False)
    sentence = "She are many girls."

    result = engine.analyze_sentence(sentence)

    assert result["corrected"] == sentence
    assert result["is_correct"] is False
    assert result["error_category"] == "Subject-verb agreement"
    assert result["identified_error"] == (
        "are (agreement issue; no safe correction)"
    )
    assert "intended meaning is unclear" in result["explanation"]


def test_languagetool_corrections_inside_quotes_are_skipped():
    class FakeLanguageTool:
        def check(self, sentence):
            start = sentence.index("Go")
            return [
                SimpleNamespace(
                    replacements=["Goes"],
                    ruleId="SUBJECT_VERB_AGREEMENT",
                    category="GRAMMAR",
                    offset=start,
                    errorLength=2,
                    message="Subject-verb agreement",
                )
            ]

    engine = GrammarEngine(use_languagetool=False)
    engine.tool = FakeLanguageTool()
    sentence = 'The article is titled "She Go to College".'

    result = engine.analyze_sentence(sentence)

    assert result["corrected"] == sentence


def test_languagetool_client_uses_a_bounded_request_timeout(monkeypatch):
    class FakeLanguageTool:
        _TIMEOUT = 300

        def __init__(self, _language):
            self.timeout = self._TIMEOUT

    monkeypatch.setitem(
        sys.modules,
        "language_tool_python",
        SimpleNamespace(LanguageTool=FakeLanguageTool),
    )

    engine = GrammarEngine(use_languagetool=True)

    assert engine.tool.timeout == 10


def test_language_tool_failure_skips_remaining_sentences_and_keeps_rules():
    class FailingLanguageTool:
        def __init__(self):
            self.calls = 0

        def check(self, _sentence):
            self.calls += 1
            raise TimeoutError("LanguageTool timed out")

    engine = GrammarEngine(use_languagetool=False)
    failing_tool = FailingLanguageTool()
    engine.tool = failing_tool

    results = engine.correct(
        "She go to college every day. They was playing cricket."
    )

    assert failing_tool.calls == 1
    assert [result["corrected"] for result in results] == [
        "She goes to college every day.",
        "They were playing cricket.",
    ]
    assert results[0]["language_tool_failed"] is True
    assert results[1]["language_tool_failed"] is False


def test_conservative_mode_preserves_quoted_titles_and_singular_they():
    engine = GrammarEngine(use_languagetool=False)

    title = engine.analyze_sentence(
        'The article is titled "She Go to College".'
    )
    pronoun = engine.analyze_sentence(
        "The child hurt themselves."
    )

    assert title["corrected"] == title["original"]
    assert pronoun["corrected"] == pronoun["original"]


def test_basic_mode_demonstrates_overcorrection():
    engine = GrammarEngine(
        use_languagetool=False,
        prevent_overcorrection=False,
    )

    title = engine.analyze_sentence(
        'The article is titled "She Go to College".'
    )
    song_title = engine.analyze_sentence(
        'The song is titled "They Was Alone".'
    )

    assert title["corrected"] == (
        'The article is titled "She Goes to College".'
    )
    assert song_title["corrected"] == (
        'The song is titled "They Were Alone".'
    )


def test_uncovered_error_remains_unchanged():
    engine = GrammarEngine(use_languagetool=False)
    sentence = "They arrived to the airport early."

    result = engine.analyze_sentence(sentence)

    assert result["corrected"] == sentence
