import asyncio
import math
import re
import time
from typing import List, Any, AsyncGenerator, Dict, Set, Tuple
from .base import BaseLLMProvider
from .citations import GroundedAnswer, CitationValidator

STOP_WORDS: Set[str] = {
    "the", "is", "at", "which", "on", "a", "an", "and", "or", "in", "to",
    "of", "for", "with", "as", "by", "that", "this", "it", "from", "are",
    "was", "were", "be", "been", "being", "have", "has", "had", "do", "does",
    "did", "what", "how", "why", "when", "where", "who", "whom", "will",
    "can", "could", "would", "should", "about", "according", "mentioned",
    "into", "than", "then", "also", "more", "most", "other", "both", "each",
    "all", "any", "such", "only", "one", "two", "three", "not", "their", "its",
}

# Structural / question-framing words that do not assert subject entities
FRAMING_WORDS: Set[str] = {
    "exact", "typical", "recommended", "primary", "main", "range", "following",
    "paper", "papers", "document", "documents", "documentation", "specification",
    "spec", "section", "chapter", "described", "discussed", "stated", "compare",
    "contrast", "explain", "describe", "between", "versus", "conditions", "during",
    "regarding", "across", "within", "among", "using", "combining", "cause",
    "work", "together", "happen", "happens", "affect", "allow", "must", "many",
    "make", "become", "subsequently", "initial", "configure", "handle",
}

OVERVIEW_INTENT_RE = re.compile(
    r"\b(?:"
    r"summari[sz](?:e|es|ed|ing|ation)?|summary|overview|tl;?dr|"
    r"takeaways?|highlights?|key\s+points?|main\s+points?|"
    r"executive\s+summary|synopsis|recap|outline|"
    r"(?:explain|describe|tell\s+me\s+about)\s+(?:(?:this|the)\s+(?:doc|document|paper|pdf|file|report|article|text)|this|it)\b|"
    r"what\s+(?:is|does)\s+(?:(?:this|the)\s+(?:doc|document|paper|pdf|file|report|article|text)|this|it)\s+(?:about|cover|contain|say|talk\s+about)"
    r")\b",
    re.IGNORECASE,
)

OVERVIEW_META_WORDS: Set[str] = {
    "summarize", "summarise", "summarized", "summarised", "summarizing", "summarising",
    "summary", "summarization", "summarisation", "overview", "tldr", "ldr",
    "highlights", "highlight", "takeaways", "takeaway", "points", "point", "bullet",
    "bullets", "key", "main", "major", "core", "brief", "short", "quick", "concise",
    "executive", "recap", "gist", "outline", "synopsis", "abstract", "detail",
    "details", "topics", "topic", "contents", "content", "file", "files", "pdf",
    "text", "report", "notes", "slide", "slides", "article", "tell", "give", "list",
    "show", "read", "covers", "cover", "contain", "contains", "talk", "talks",
    "say", "says", "written", "entire", "whole", "full", "complete", "page", "pages",
    "lines", "line", "words", "paragraph", "paragraphs",
}

_PAGE_STUB_RE = re.compile(r"^(?:page\s*\d+(?:\s*(?:of|/)\s*\d+)?|\d+\s*/\s*\d+)$", re.IGNORECASE)


def _stem_prefix(token: str) -> str:
    """Normalizes English inflections cleanly via bounded prefix matching."""
    t = token.lower()
    if len(t) <= 4:
        return t
    for suffix in ("ingly", "edly", "ment", "tion", "sion", "ness", "ing", "ies", "es", "ed", "ly", "s"):
        if t.endswith(suffix) and len(t) - len(suffix) >= 3:
            stem = t[: len(t) - len(suffix)]
            # Collapse doubled final consonant from inflections (e.g. logging -> log, running -> run)
            if suffix in ("ing", "ed") and len(stem) >= 4 and stem[-1] == stem[-2]:
                stem = stem[:-1]
            return stem
    return t[:6] if len(t) > 6 else t


def _tokenize_content(text: str, remove_framing: bool = False) -> Set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    filtered = set()
    for w in words:
        if len(w) <= 1 and not w.isdigit():
            continue
        if len(w) == 2 and not any(ch.isdigit() for ch in w) and w not in {"ml", "l0", "l1", "l2"}:
            continue
        if w in STOP_WORDS:
            continue
        if remove_framing and w in FRAMING_WORDS:
            continue
        filtered.add(w)
    return filtered


def _term_matches_vocab(term: str, vocab: Set[str], vocab_stems: Set[str]) -> bool:
    if term in vocab:
        return True
    stem = _stem_prefix(term)
    return stem in vocab_stems or any(v.startswith(stem) or stem.startswith(v) for v in vocab if len(v) >= 4)


def has_overview_intent(question: str) -> bool:
    """Detects whether the query asks to summarize or describe uploaded documents."""
    return bool(OVERVIEW_INTENT_RE.search(question or ""))


def _remaining_overview_terms(question: str) -> Set[str]:
    tokens = _tokenize_content(question, remove_framing=True) - OVERVIEW_META_WORDS
    return {t for t in tokens if not t.isdigit()}


def is_overview_only_query(question: str) -> bool:
    """
    Returns True for general document summary/overview queries without external topic constraints
    (e.g. 'SUMMARISE IT', 'Summarize this PDF in 5 bullets', 'What is this document about?').
    """
    return has_overview_intent(question) and len(_remaining_overview_terms(question)) == 0


class MockLLMProvider(BaseLLMProvider):
    """
    Deterministic grounded generation provider for zero-cost local execution and benchmarks.
    Uses IDF-weighted sentence scoring, cross-document passage diversity, and DF-aware
    adversarial abstention checks to prevent false confidence on unsupported queries.
    """
    def __init__(self, model_name: str = "mock-grounded-v1") -> None:
        self._model_name = model_name

    @property
    def model_name(self) -> str:
        return self._model_name

    @staticmethod
    def _abstention_response(input_tokens: int, start_time: float, model_name: str) -> GroundedAnswer:
        return GroundedAnswer(
            answer="I do not have sufficient evidence from the provided documents to answer this question.",
            citations=[],
            insufficient_evidence=True,
            model_name=model_name,
            input_tokens=input_tokens,
            output_tokens=15,
            latency_ms=max(1, int((time.perf_counter() - start_time) * 1000)),
        )

    def _extractive_overview(
        self,
        context_chunks: List[Any],
        total_input_tokens: int,
        start_time: float,
    ) -> GroundedAnswer:
        """Builds a multi-passage cited extractive summary for general overview/summarize queries."""
        per_chunk_candidates: List[Tuple[Any, List[str]]] = []
        for chunk in context_chunks:
            content = getattr(chunk, "content", "")
            raw_segments = re.split(r"(?<=[.!?])\s+|\n+", content)
            substantive = [
                s.strip()
                for s in raw_segments
                if len(s.strip()) >= 32 and not _PAGE_STUB_RE.match(s.strip())
            ]
            if not substantive:
                substantive = [
                    s.strip()
                    for s in raw_segments
                    if len(s.strip()) >= 18 and not _PAGE_STUB_RE.match(s.strip())
                ]
            if substantive:
                per_chunk_candidates.append((chunk, substantive))

        if not per_chunk_candidates:
            return self._abstention_response(total_input_tokens, start_time, self._model_name)

        picked: List[Tuple[str, Any]] = []
        seen_quotes: Set[str] = set()

        # Pass 1: One lead substantive passage from each retrieved chunk/page
        for chunk, sents in per_chunk_candidates:
            for sent in sents:
                if sent not in seen_quotes:
                    picked.append((sent, chunk))
                    seen_quotes.add(sent)
                    break
            if len(picked) >= 5:
                break

        # Pass 2: Top off up to 5 points if fewer than 5 chunks contributed
        if len(picked) < 5:
            for chunk, sents in per_chunk_candidates:
                for sent in sents:
                    if len(picked) >= 5:
                        break
                    if sent not in seen_quotes:
                        picked.append((sent, chunk))
                        seen_quotes.add(sent)

        answer_text = "Summary from the retrieved document passages:\n" + "\n".join(
            f"- {quote}" for quote, _ in picked
        )
        raw_citations = [
            {
                "source_id": str(getattr(chunk, "chunk_id", None) or getattr(chunk, "id", None)),
                "quote": quote,
            }
            for quote, chunk in picked
        ]
        validated_citations = CitationValidator.validate_citations(
            raw_citations=raw_citations,
            context_chunks=context_chunks,
            answer_text=answer_text,
        )
        latency_ms = max(1, int((time.perf_counter() - start_time) * 1000))
        return GroundedAnswer(
            answer=answer_text,
            citations=validated_citations,
            insufficient_evidence=False,
            model_name=self._model_name,
            input_tokens=total_input_tokens,
            output_tokens=len(answer_text.split()),
            latency_ms=latency_ms,
        )

    def generate(
        self,
        question: str,
        context_chunks: List[Any],
    ) -> GroundedAnswer:
        start_time = time.perf_counter()

        if not context_chunks:
            return self._abstention_response(len(question.split()), start_time, self._model_name)

        total_input_tokens = sum(len(getattr(c, "content", "").split()) for c in context_chunks)
        overview_requested = has_overview_intent(question)
        content_terms = (
            _remaining_overview_terms(question)
            if overview_requested
            else _tokenize_content(question, remove_framing=True)
        )

        if not content_terms:
            if overview_requested:
                return self._extractive_overview(context_chunks, total_input_tokens, start_time)
            return self._abstention_response(len(question.split()), start_time, self._model_name)

        # Build sentence corpus across retrieved chunks for DF/IDF calculation
        sentences_info: List[Tuple[Any, str, Set[str], Set[str], int]] = []
        chunk_sentences_map: Dict[int, List[str]] = {}
        for chunk in context_chunks:
            content = getattr(chunk, "content", "")
            raw_sentences = re.split(r"(?<=[.!?])\s+|\n+", content)
            cleaned_list: List[str] = []
            for s in raw_sentences:
                s_clean = s.strip()
                if len(s_clean) >= 18:
                    cleaned_list.append(s_clean)
            chunk_key = id(chunk)
            chunk_sentences_map[chunk_key] = cleaned_list
            for local_idx, s_clean in enumerate(cleaned_list):
                s_words = _tokenize_content(s_clean, remove_framing=False)
                if not s_words:
                    continue
                s_stems = {_stem_prefix(w) for w in s_words}
                sentences_info.append((chunk, s_clean, s_words, s_stems, local_idx))

        if not sentences_info:
            return self._abstention_response(total_input_tokens, start_time, self._model_name)

        num_sentences = len(sentences_info)
        # Document frequency per query content term across retrieved sentences
        term_df: Dict[str, int] = {}
        for term in content_terms:
            df = sum(1 for _, _, sw, ss, _ in sentences_info if _term_matches_vocab(term, sw, ss))
            term_df[term] = df

        # Honest abstention gate: detect queries whose core entities/predicates lack evidence across context
        missing_terms = [t for t, df in term_df.items() if df == 0]
        missing_ratio = len(missing_terms) / max(1, len(content_terms))
        if len(missing_terms) >= 2 and missing_ratio >= 0.35:
            return self._abstention_response(total_input_tokens, start_time, self._model_name)

        # Score sentences via IDF-weighted overlap
        matched_sentences: List[Tuple[float, str, str, Any]] = []
        for chunk, s_clean, s_words, s_stems, local_idx in sentences_info:
            score = 0.0
            matched_count = 0
            for term in content_terms:
                if _term_matches_vocab(term, s_words, s_stems):
                    df = max(1, term_df[term])
                    idf = math.log((num_sentences + 1.0) / (df + 0.5)) + 0.25
                    score += idf
                    matched_count += 1

            # Require meaningful informative overlap
            min_match = 1 if (len(content_terms) <= 2) else max(2, int(len(content_terms) * 0.30))
            if matched_count >= min_match and score > 0.0:
                excerpt = s_clean
                cite_quote = s_clean
                siblings = chunk_sentences_map.get(id(chunk), [])
                if local_idx + 1 < len(siblings):
                    nxt = siblings[local_idx + 1]
                    if re.match(r"^(Typical|This|It|These|Specifically|For example|In contrast)\b", nxt) or (
                        len(s_clean) < 160 and any(ch.isdigit() for ch in nxt)
                    ):
                        combined = f"{s_clean} {nxt}"
                        excerpt = combined
                        # Keep citation quote strictly verbatim-supported inside raw chunk content
                        if CitationValidator.validate_citation_quote(combined, getattr(chunk, "content", "")):
                            cite_quote = combined
                matched_sentences.append((score, excerpt, cite_quote, chunk))

        if not matched_sentences:
            return self._abstention_response(total_input_tokens, start_time, self._model_name)

        matched_sentences.sort(key=lambda x: x[0], reverse=True)

        # Select up to 4 non-duplicate sentences ensuring multi-document coverage when present
        selected: List[Tuple[float, str, str, Any]] = []
        seen_texts: Set[str] = set()
        seen_docs: Set[str] = set()

        # Pass 1: Highest-scoring sentence from each distinct document represented
        for item in matched_sentences:
            _, s_text, _, chunk = item
            doc_id = str(getattr(chunk, "document_id", getattr(chunk, "document_filename", "")))
            if doc_id not in seen_docs and s_text not in seen_texts:
                selected.append(item)
                seen_texts.add(s_text)
                seen_docs.add(doc_id)
                if len(selected) >= 4:
                    break

        # Pass 2: Fill up to 4 total highest-scoring sentences (preferring multi-chunk richness)
        for item in matched_sentences:
            if len(selected) >= 4:
                break
            _, s_text, _, _ = item
            if s_text not in seen_texts:
                selected.append(item)
                seen_texts.add(s_text)

        answer_parts: List[str] = []
        raw_citations: List[Dict[str, str]] = []
        for _, s_text, cite_quote, chunk in selected:
            chunk_id = getattr(chunk, "chunk_id", None) or getattr(chunk, "id", None)
            answer_parts.append(s_text)
            raw_citations.append({
                "source_id": str(chunk_id),
                "quote": cite_quote,
            })

        answer_text = " ".join(answer_parts)
        validated_citations = CitationValidator.validate_citations(
            raw_citations=raw_citations,
            context_chunks=context_chunks,
            answer_text=answer_text,
        )

        latency_ms = int((time.perf_counter() - start_time) * 1000)
        return GroundedAnswer(
            answer=answer_text,
            citations=validated_citations,
            insufficient_evidence=False,
            model_name=self._model_name,
            input_tokens=total_input_tokens,
            output_tokens=len(answer_text.split()),
            latency_ms=max(1, latency_ms),
        )

    async def stream_generate(
        self,
        question: str,
        context_chunks: List[Any],
    ) -> AsyncGenerator[Dict[str, Any], None]:
        res = self.generate(question, context_chunks)
        words = res.answer.split(" ")

        for i, word in enumerate(words):
            yield {"type": "token", "text": word + (" " if i < len(words) - 1 else "")}
            await asyncio.sleep(0.01)

        yield {
            "type": "citations",
            "citations": [c.model_dump() for c in res.citations],
            "insufficient_evidence": res.insufficient_evidence,
        }

        yield {
            "type": "done",
            "model_name": res.model_name,
            "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens,
            "latency_ms": res.latency_ms,
        }
