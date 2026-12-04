from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import logging
import os
import re

try:
    import spacy
    from spacy.matcher import PhraseMatcher
except ImportError:  # pragma: no cover - optional runtime fallback
    spacy = None
    PhraseMatcher = None

from analytics.db import load_config
from processing.skill_taxonomy import SKILL_TAXONOMY, SkillSpec

logger = logging.getLogger(__name__)

_CONFIG = load_config()
SPACY_MODEL = os.getenv("SPACY_MODEL") or _CONFIG.get(
    "processing", "spacy_model", fallback="en_core_web_sm"
)


@dataclass(frozen=True)
class ExtractedSkill:
    skill_name: str
    skill_category: str
    taxonomy_code: str
    confidence_score: Decimal
    extraction_method: str


class SkillExtractor:
    """Extracts curated ICT skills using regex rules and spaCy NLP tokenization."""

    def __init__(self, taxonomy: tuple[SkillSpec, ...] = SKILL_TAXONOMY) -> None:
        self.taxonomy = taxonomy
        self.spec_by_name: dict[str, SkillSpec] = {spec.skill_name: spec for spec in taxonomy}
        self._compiled_regex: list[tuple[SkillSpec, list[re.Pattern[str]]]] = []
        for spec in taxonomy:
            flags = 0 if spec.case_sensitive_regex else re.IGNORECASE
            compiled = [re.compile(pat, flags) for pat in spec.regex_patterns]
            self._compiled_regex.append((spec, compiled))

        self.nlp = None
        self.phrase_matcher = None
        self._init_spacy()

    def _init_spacy(self) -> None:
        if spacy is None or PhraseMatcher is None:
            logger.warning("spaCy is not installed; falling back to regex-only skill extraction.")
            return

        try:
            self.nlp = spacy.load(SPACY_MODEL, disable=["ner", "parser"])
            logger.info("Loaded spaCy model '%s' for NLP skill extraction.", SPACY_MODEL)
        except OSError:
            self.nlp = spacy.blank("en")
            logger.warning(
                "spaCy model '%s' not found; using spacy.blank('en') tokenizer.",
                SPACY_MODEL,
            )

        self.phrase_matcher = PhraseMatcher(self.nlp.vocab, attr="LOWER")
        for spec in self.taxonomy:
            if not spec.nlp_phrases:
                continue
            patterns = [self.nlp.make_doc(phrase) for phrase in spec.nlp_phrases]
            self.phrase_matcher.add(spec.skill_name, patterns)

    def extract(self, text: str) -> list[ExtractedSkill]:
        """Run both regex and spaCy NLP matchers and merge skill confidences."""
        if not text:
            return []

        regex_hits: set[str] = set()
        for spec, patterns in self._compiled_regex:
            if any(pattern.search(text) for pattern in patterns):
                regex_hits.add(spec.skill_name)

        nlp_hits: set[str] = set()
        if self.nlp is not None and self.phrase_matcher is not None:
            doc = self.nlp(text[:100_000])
            for match_id, _start, _end in self.phrase_matcher(doc):
                skill_name = self.nlp.vocab.strings[match_id]
                nlp_hits.add(skill_name)

            # Secondary lemma pass when a lemmatizer pipeline component is available
            if "lemmatizer" in self.nlp.pipe_names:
                lemmas_text = " ".join(
                    token.lemma_.lower()
                    for token in doc
                    if not token.is_space and token.lemma_
                )
                if lemmas_text:
                    lemma_doc = self.nlp.make_doc(lemmas_text)
                    for match_id, _start, _end in self.phrase_matcher(lemma_doc):
                        skill_name = self.nlp.vocab.strings[match_id]
                        nlp_hits.add(skill_name)

        results: list[ExtractedSkill] = []
        for skill_name in sorted(regex_hits | nlp_hits):
            spec = self.spec_by_name[skill_name]
            in_regex = skill_name in regex_hits
            in_nlp = skill_name in nlp_hits

            if in_regex and in_nlp:
                confidence = Decimal("0.98")
                method = "nlp"
            elif in_regex:
                confidence = Decimal("0.92")
                method = "regex"
            else:
                confidence = Decimal("0.85")
                method = "nlp"

            results.append(
                ExtractedSkill(
                    skill_name=spec.skill_name[:100],
                    skill_category=spec.skill_category[:50],
                    taxonomy_code=spec.taxonomy_code[:30],
                    confidence_score=confidence,
                    extraction_method=method[:20],
                )
            )

        return results
