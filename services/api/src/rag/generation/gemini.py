import asyncio
import json
import time
import logging
from typing import List, Any, AsyncGenerator, Dict, Optional
import httpx
from .base import BaseLLMProvider
from .citations import GroundedAnswer, CitationValidator
from .openai import SYSTEM_PROMPT, build_context_prompt
from ...config import settings

logger = logging.getLogger(__name__)


class GeminiLLMProvider(BaseLLMProvider):
    """
    Google Gemini REST API provider with structured JSON grounding,
    configurable timeouts, and bounded exponential backoff retries.
    """
    API_URL_TEMPLATE = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: str = "gemini-2.5-flash",
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
        max_retries: Optional[int] = None,
    ) -> None:
        self._api_key = api_key or settings.LLM_API_KEY
        self._model_name = model_name or settings.LLM_MODEL
        self._temperature = temperature if temperature is not None else settings.LLM_TEMPERATURE
        self._max_tokens = max_tokens if max_tokens is not None else settings.LLM_MAX_TOKENS
        self._timeout = timeout_seconds if timeout_seconds is not None else settings.LLM_TIMEOUT_SECONDS
        self._max_retries = max_retries if max_retries is not None else settings.LLM_MAX_RETRIES

    @property
    def model_name(self) -> str:
        return self._model_name

    def _build_context_prompt(self, question: str, context_chunks: List[Any]) -> str:
        return build_context_prompt(question, context_chunks)

    def generate(
        self,
        question: str,
        context_chunks: List[Any],
    ) -> GroundedAnswer:
        if not self._api_key:
            raise ValueError("Gemini API key missing. Set LLM_API_KEY in environment.")

        start_time = time.perf_counter()
        prompt = self._build_context_prompt(question, context_chunks)
        url = self.API_URL_TEMPLATE.format(model=self._model_name)

        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": self._temperature,
                "maxOutputTokens": self._max_tokens,
                "responseMimeType": "application/json",
            },
        }

        last_error: Optional[str] = None
        for attempt in range(self._max_retries + 1):
            try:
                with httpx.Client(timeout=self._timeout) as client:
                    # Send API key in header rather than URL query params to avoid URL/log leakage
                    resp = client.post(
                        url,
                        headers={"x-goog-api-key": self._api_key},
                        json=payload,
                    )
                    resp.raise_for_status()
                    data = resp.json()

                candidates = data.get("candidates", [])
                content_text = "{}"
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if parts:
                        content_text = parts[0].get("text", "{}")

                usage = data.get("usageMetadata", {})
                in_tok = int(usage.get("promptTokenCount", 0))
                out_tok = int(usage.get("candidatesTokenCount", 0))
                latency_ms = int((time.perf_counter() - start_time) * 1000)

                try:
                    parsed = json.loads(content_text)
                except Exception:
                    parsed = {"answer": content_text, "citations": [], "insufficient_evidence": False}

                raw_citations = parsed.get("citations", [])
                answer_text = parsed.get("answer", "")
                insufficient = bool(parsed.get("insufficient_evidence", False)) or CitationValidator.is_abstention(answer_text)

                validated_citations = CitationValidator.validate_citations(
                    raw_citations=raw_citations,
                    context_chunks=context_chunks,
                    answer_text=answer_text,
                )

                return GroundedAnswer(
                    answer=answer_text,
                    citations=validated_citations,
                    insufficient_evidence=insufficient,
                    model_name=self._model_name,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    latency_ms=latency_ms,
                )
            except Exception as e:
                err_code = f"HTTP {e.response.status_code}" if isinstance(e, httpx.HTTPStatusError) else type(e).__name__
                last_error = err_code
                if attempt < self._max_retries:
                    backoff = 0.5 * (2 ** attempt)
                    logger.warning(f"Gemini generation attempt {attempt + 1} failed ({err_code}); retrying in {backoff}s")
                    time.sleep(backoff)

        raise RuntimeError(f"Gemini generation failed after {self._max_retries + 1} attempts ({last_error}).")

    async def stream_generate(
        self,
        question: str,
        context_chunks: List[Any],
    ) -> AsyncGenerator[Dict[str, Any], None]:
        res = self.generate(question, context_chunks)
        words = res.answer.split(" ")
        for i, word in enumerate(words):
            yield {"type": "token", "text": word + (" " if i < len(words) - 1 else "")}
            await asyncio.sleep(0.005)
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
