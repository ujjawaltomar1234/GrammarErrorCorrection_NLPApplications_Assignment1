"""Hybrid grammar-error detection, classification, correction, and explanation."""
from __future__ import annotations
import logging
import re
from dataclasses import dataclass, asdict
from difflib import SequenceMatcher

logger = logging.getLogger(__name__)

LANGUAGETOOL_REQUEST_TIMEOUT_SECONDS = 10

@dataclass
class Edit:
    start:int; end:int; original:str; replacement:str; category:str; explanation:str; source:str='Rule-based'
    def to_dict(self): return asdict(self)

class GrammarEngine:
    CATEGORY_MAP={
      'SUBJECT_VERB_AGREEMENT':'Subject-verb agreement','VERB_AGREEMENT':'Subject-verb agreement',
      'EN_A_VS_AN':'Article and determiner','MISSING_ARTICLE':'Article and determiner',
      'WRONG_PREPOSITION':'Preposition','PREP_PHRASE':'Preposition',
      'VERB_TENSE':'Verb tense and aspect','IRREGULAR_VERB':'Verb tense and aspect',
      'PRONOUN_AGREEMENT':'Pronoun agreement','NOUN_NUMBER':'Singular/plural noun',
      'WORD_ORDER':'Incorrect word order'}
    def __init__(self, use_languagetool=True, prevent_overcorrection=True):
        self.tool=None
        self.prevent_overcorrection = prevent_overcorrection
        if use_languagetool:
            try:
                import language_tool_python

                class BoundedLanguageTool(
                    language_tool_python.LanguageTool
                ):
                    _TIMEOUT = LANGUAGETOOL_REQUEST_TIMEOUT_SECONDS

                self.tool=BoundedLanguageTool('en-US')
            except Exception as error:
                logger.warning(
                    "LanguageTool could not be initialized; using rule-based "
                    "correction only: %s",
                    error,
                )
                self.tool=None
    @staticmethod
    def split_sentences(text):
        text=re.sub(r'\s+',' ',text.strip())
        return [s.strip() for s in re.split(r'(?<=[.!?])\s+',text) if s.strip()]
    def _rule_edits(self,s):
        specs=[
          (r'\b(She|He|It) go\b','go','goes','Subject-verb agreement','A third-person singular subject takes “goes” in the simple present.'),
          (r'\b(He|She|It|Each student) have\b','have','has','Subject-verb agreement','A singular subject takes “has”.'),
          (r'\b(has|have) finish\b','finish','finished','Verb tense and aspect','Use the past participle “finished” after “has” or “have”.'),
          (r'\bI goes\b','goes','go','Subject-verb agreement','The first-person subject “I” takes the base verb “go”.'),
          (r'\b(They|We|You) was\b','was','were','Subject-verb agreement','A plural subject takes “were”.'),
          (r'\b(They|We|You) is\b', 'is', 'are', 'Subject-verb agreement', 'The subject requires the plural present-tense verb “are”.'),
          (r'\b(I) is\b', 'is', 'am', 'Subject-verb agreement', 'The first-person singular pronoun “I” takes the verb “am”.'),
          (r'\b(He|She|It) are\b', 'are', 'is', 'Subject-verb agreement', 'A third-person singular subject takes the verb “is”.'),
          (r'\b(They|We|You) has\b', 'has', 'have', 'Subject-verb agreement', 'The subject requires the plural verb “have”.'),
          (r'\bresults of the experiment is\b','is','are','Subject-verb agreement','The head noun “results” is plural, so the verb must be “are”.'),
          (r'\binterested on\b','on','in','Preposition','The adjective “interested” conventionally selects the preposition “in”.'),
          (r'\bdiscussed about\b','about','','Preposition','“Discuss” is transitive here; “about” is unnecessary.'),
          (r'\ban university\b','an','a','Article and determiner','“University” begins with the consonant sound /j/, so use “a”.'),
          (r'\ba (apple|engineer|hour)\b','a','an','Article and determiner','Use “an” before an initial vowel sound.'),
          (r'\ban (European|one-time)\b','an','a','Article and determiner','Use “a” before an initial consonant sound.'),
          (r'\bI have seen him yesterday\b','have seen','saw','Verb tense and aspect','A finished past-time marker (“yesterday”) normally takes the simple past.'),
          (r'\b(He|She) did not went\b','went','go','Verb tense and aspect','After “did not”, use the base form of the verb.'),
          (r'\b(He|She) is working here since\b','is working','has been working','Verb tense and aspect','An action continuing from a past starting point uses the present perfect progressive.'),
          (r'\b(These|Those) book\b','book','books','Singular/plural noun','A plural demonstrative requires a plural noun.'),
          (r'\b(There are) many student\b','student','students','Singular/plural noun','“Many” requires a plural count noun.'),
          (r'\bThe boy hurt themselves\b','themselves','himself','Pronoun agreement','The masculine singular antecedent “boy” requires “himself”.'),
          (r'\bThe girl hurt themselves\b','themselves','herself','Pronoun agreement','The feminine singular antecedent “girl” requires “herself”.'),
          (r'\bShe gave to me the book\b','gave to me the book','gave me the book','Incorrect word order','With two objects, English normally places the indirect object before the direct object.'),
          (r'\bI don.t know where is he\b','where is he','where he is','Incorrect word order','An embedded question uses statement word order.'),
          (r'\bShe explained me the problem\b','explained me','explained the problem to me','Incorrect word order','“Explain” takes the thing explained, followed by “to” plus the recipient.'),
        ]
        out=[]
        for pattern,old,new,cat,exp in specs:
            for m in re.finditer(pattern,s,flags=re.I):
                if (
                    old.lower() == "are"
                    and self._is_ambiguous_plural_predicate(s, m.end())
                ):
                    continue

                if (
                    self.prevent_overcorrection
                    and self._inside_double_quotes(s, m.start(), m.end())
                ):
                    continue

                segment=m.group(0); loc=re.search(re.escape(old),segment,flags=re.I)
                if not loc: continue

                a=m.start()+loc.start(); b=m.start()+loc.end()
                repl=new
                if s[a:b][:1].isupper(): repl=repl[:1].upper()+repl[1:]
                out.append(Edit(a,b,s[a:b],repl,cat,exp))
        return self._nonoverlap(out)

    @staticmethod
    def _is_ambiguous_plural_predicate(sentence, start):
        return bool(
            re.match(
                r"\s+(?:many|several|few|numerous)\s+\w+s\b",
                sentence[start:],
                flags=re.I,
            )
        )

    def _unresolved_agreement_issues(self, sentence):
        issues = []
        pattern = r"\b(?:He|She|It)\s+(?P<verb>are)\b"
        explanation = (
            "The singular subject does not agree with “are”, but the "
            "intended meaning is unclear, so no correction was applied."
        )

        for match in re.finditer(pattern, sentence, flags=re.I):
            if not self._is_ambiguous_plural_predicate(
                sentence,
                match.end(),
            ):
                continue

            start, end = match.span("verb")
            issues.append(
                Edit(
                    start,
                    end,
                    sentence[start:end],
                    "",
                    "Subject-verb agreement",
                    explanation,
                    source="Unresolved",
                )
            )

        return issues

    @staticmethod
    def _inside_double_quotes(text, start, end):
        quotes_before_start = text[:start].count('"')
        quotes_before_end = text[:end].count('"')
        return (
            quotes_before_start % 2 == 1
            and quotes_before_end % 2 == 1
        )
    @staticmethod
    def _nonoverlap(edits):
        kept=[]
        for e in sorted(edits,key=lambda x:(x.start,-(x.end-x.start))):
            if not any(e.start<k.end and k.start<e.end for k in kept): kept.append(e)
        return kept
    def _lt_edits(self,s):
        if not self.tool:return [], False
        edits=[]
        try:
            matches=self.tool.check(s)
        except Exception:
            logger.exception("LanguageTool analysis failed")
            return [], True
        for m in matches:
            reps=list(getattr(m,'replacements',[]) or [])
            if not reps: continue
            cat=self.CATEGORY_MAP.get(getattr(m,'ruleId',''), 'Other grammar')
            if cat=='Other grammar' and getattr(m,'category','') not in ('GRAMMAR','COLLOCATIONS'): continue
            rep=reps[0]; a=m.offset; b=a+m.errorLength
            if (
                self.prevent_overcorrection
                and self._inside_double_quotes(s, a, b)
            ):
                continue
            if len(rep)>60 or abs(len(rep)-(b-a))>35: continue
            edits.append(Edit(a,b,s[a:b],rep,cat,getattr(m,'message','Grammar suggestion.'),'LanguageTool'))
        return self._nonoverlap(edits), False
    @staticmethod
    def _apply(s,edits):
        for e in sorted(edits,key=lambda x:x.start,reverse=True): s=s[:e.start]+e.replacement+s[e.end:]
        s = re.sub(r'\s+', ' ', s).strip()
        return re.sub(r'\s+([,.!?;:])',r'\1',s)
    def _capitalization_edit(self, sentence):
        """
        Detect a lowercase alphabetic character at the beginning
        of a sentence and return a capitalization correction.
        """

        match = re.search(r'[A-Za-z]', sentence)

        if not match:
            return []

        index = match.start()
        character = sentence[index]

        if character.isupper():
            return []

        return [
            Edit(
                start=index,
                end=index + 1,
                original=character,
                replacement=character.upper(),
                category='Capitalization',
                explanation=(
                    'The first word of a sentence should begin '
                    'with a capital letter.'
                ),
                source='Rule-based'
            )
        ]
    def analyze_sentence(self,s, use_language_tool=True):
        unresolved = self._unresolved_agreement_issues(s)
        rules = (
            self._capitalization_edit(s)
            + self._rule_edits(s)
        )

        rules = self._nonoverlap(rules)
        occupied=[(e.start,e.end) for e in rules]
        if use_language_tool:
            lt, language_tool_failed = self._lt_edits(s)
        else:
            lt, language_tool_failed = [], False
        lt=[e for e in lt if not any(e.start<b and a<e.end for a,b in occupied)]
        edits=self._nonoverlap(rules+lt)
        corrected=self._apply(s,edits)
        # Conservative overcorrection guard: reject large rewrites.
        similarity=SequenceMatcher(None,s.lower(),corrected.lower()).ratio()
        if self.prevent_overcorrection and (
            similarity < 0.72
            or len(edits) > max(4, len(s.split()) // 3)
        ):
            edits=[]
            corrected=s
        all_issues = sorted(edits + unresolved, key=lambda edit: edit.start)
        categories=sorted(set(e.category for e in all_issues))
        identified_errors = []
        for issue in all_issues:
            if issue.source == "Unresolved":
                identified_errors.append(
                    f"{issue.original} (agreement issue; no safe correction)"
                )
            else:
                identified_errors.append(
                    f"{issue.original} -> {issue.replacement or 'remove'}"
                )
        return {'original':s,'corrected':corrected,'is_correct':not all_issues,
                'error_category':categories[0] if len(categories)==1 else ('; '.join(categories) if categories else 'No error'),
                'error_categories':categories,'edits':[e.to_dict() for e in edits],
                'identified_error':', '.join(identified_errors) if identified_errors else 'No grammatical error identified',
                'explanation':'No correction was needed.' if not all_issues else ' '.join(e.explanation for e in all_issues),
                'language_tool_failed':language_tool_failed}
    def correct(self,text):
        results = []
        language_tool_failed = False

        for sentence in self.split_sentences(text):
            result = self.analyze_sentence(
                sentence,
                use_language_tool=not language_tool_failed,
            )
            language_tool_failed = (
                language_tool_failed
                or result["language_tool_failed"]
            )
            results.append(result)

        return results
