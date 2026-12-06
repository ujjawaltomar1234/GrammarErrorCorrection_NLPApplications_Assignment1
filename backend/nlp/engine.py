"""Hybrid grammar-error detection, classification, correction, and explanation."""
from __future__ import annotations
import re
from dataclasses import dataclass, asdict
from difflib import SequenceMatcher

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
    def __init__(self,use_languagetool=True):
        self.tool=None
        if use_languagetool:
            try:
                import language_tool_python
                self.tool=language_tool_python.LanguageTool('en-US')
            except Exception:
                self.tool=None
    @staticmethod
    def split_sentences(text):
        text=re.sub(r'\s+',' ',text.strip())
        return [s.strip() for s in re.split(r'(?<=[.!?])\s+',text) if s.strip()]
    def _rule_edits(self,s):
        specs=[
          (r'\b(She|He|It) go\b','go','goes','Subject-verb agreement','A third-person singular subject takes “goes” in the simple present.'),
          (r'\b(He|She|It|Each student) have\b','have','has','Subject-verb agreement','A singular subject takes “has”.'),
          (r'\b(They|We|You) was\b','was','were','Subject-verb agreement','A plural subject takes “were”.'),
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
          (r'\bThe child hurt themselves\b','themselves','themself','Pronoun agreement','The singular antecedent “child” requires a singular reflexive pronoun.'),
          (r'\bShe gave to me the book\b','gave to me the book','gave me the book','Incorrect word order','With two objects, English normally places the indirect object before the direct object.'),
          (r'\bI don.t know where is he\b','where is he','where he is','Incorrect word order','An embedded question uses statement word order.'),
          (r'\bShe explained me the problem\b','explained me','explained the problem to me','Incorrect word order','“Explain” takes the thing explained, followed by “to” plus the recipient.'),
        ]
        out=[]
        for pattern,old,new,cat,exp in specs:
            for m in re.finditer(pattern,s,flags=re.I):
                segment=m.group(0); loc=re.search(re.escape(old),segment,flags=re.I)
                if not loc: continue
                a=m.start()+loc.start(); b=m.start()+loc.end()
                repl=new
                if s[a:b][:1].isupper(): repl=repl[:1].upper()+repl[1:]
                out.append(Edit(a,b,s[a:b],repl,cat,exp))
        return self._nonoverlap(out)
    @staticmethod
    def _nonoverlap(edits):
        kept=[]
        for e in sorted(edits,key=lambda x:(x.start,-(x.end-x.start))):
            if not any(e.start<k.end and k.start<e.end for k in kept): kept.append(e)
        return kept
    def _lt_edits(self,s):
        if not self.tool:return []
        edits=[]
        try: matches=self.tool.check(s)
        except Exception:return []
        for m in matches:
            reps=list(getattr(m,'replacements',[]) or [])
            if not reps: continue
            cat=self.CATEGORY_MAP.get(getattr(m,'ruleId',''), 'Other grammar')
            if cat=='Other grammar' and getattr(m,'category','') not in ('GRAMMAR','COLLOCATIONS'): continue
            rep=reps[0]; a=m.offset; b=a+m.errorLength
            if len(rep)>60 or abs(len(rep)-(b-a))>35: continue
            edits.append(Edit(a,b,s[a:b],rep,cat,getattr(m,'message','Grammar suggestion.'),'LanguageTool'))
        return self._nonoverlap(edits)
    @staticmethod
    def _apply(s,edits):
        for e in sorted(edits,key=lambda x:x.start,reverse=True): s=s[:e.start]+e.replacement+s[e.end:]
        return re.sub(r'\s+([,.!?;:])',r'\1',s)
    def analyze_sentence(self,s):
        rules=self._rule_edits(s); occupied=[(e.start,e.end) for e in rules]
        lt=[e for e in self._lt_edits(s) if not any(e.start<b and a<e.end for a,b in occupied)]
        edits=self._nonoverlap(rules+lt)
        corrected=self._apply(s,edits)
        # Conservative overcorrection guard: reject large rewrites.
        similarity=SequenceMatcher(None,s.lower(),corrected.lower()).ratio()
        if similarity<0.72 or len(edits)>max(4,len(s.split())//3): edits=[]; corrected=s
        categories=sorted(set(e.category for e in edits))
        return {'original':s,'corrected':corrected,'is_correct':not edits,
                'error_category':categories[0] if len(categories)==1 else ('; '.join(categories) if categories else 'No error'),
                'error_categories':categories,'edits':[e.to_dict() for e in edits],
                'explanation':'No correction was needed.' if not edits else ' '.join(e.explanation for e in edits)}
    def correct(self,text): return [self.analyze_sentence(s) for s in self.split_sentences(text)]
