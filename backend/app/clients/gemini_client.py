import json
from collections.abc import Mapping
from time import perf_counter
from typing import Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from httpx import ConnectError, NetworkError, TimeoutException
from pydantic import BaseModel, ValidationError

from app.clients.llm_client import (
    LLMAuthenticationError,
    LLMBadRequestError,
    LLMCallResult,
    LLMConnectionError,
    LLMFailure,
    LLMModelNotFoundError,
    LLMRateLimitError,
    LLMTemporaryProviderError,
    LLMTimeoutError,
    LLMUnexpectedProviderError,
)
from app.schemas.screen import ScreenResponse


class GeminiConfig(Protocol):
    provider: str
    model: str
    api_key: str | None
    timeout_seconds: float
    max_output_tokens: int


def _failure_metadata(
    error: Exception,
    config: GeminiConfig,
    started: float,
) -> dict:
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", {}) or {}
    return {
        "exception_class": type(error).__name__,
        "model": config.model,
        "duration_seconds": perf_counter() - started,
        "provider_status": getattr(error, "code", None),
        "request_id": headers.get("x-goog-request-id")
        or headers.get("x-request-id"),
        "retry_after": headers.get("retry-after"),
    }


def _api_failure(error: genai_errors.APIError, config: GeminiConfig, started: float) -> LLMFailure:
    metadata = _failure_metadata(error, config, started)
    status = metadata["provider_status"]

    if status in {401, 403}:
        return LLMAuthenticationError(**metadata)
    if status == 404:
        return LLMModelNotFoundError(**metadata)
    if status == 429:
        return LLMRateLimitError(**metadata)
    if status in {408, 500, 502, 503, 504}:
        return LLMTemporaryProviderError(**metadata)
    if status == 400:
        return LLMBadRequestError(**metadata)
    return LLMUnexpectedProviderError(**metadata)


def _response_text(response: object) -> str:
    content = getattr(response, "text", None)
    parsed = getattr(response, "parsed", None)
    validated = None
    if parsed is not None:
        try:
            validated = ScreenResponse.model_validate(parsed)
        except ValidationError:
            if isinstance(parsed, BaseModel):
                parsed = parsed.model_dump(mode="json")

    if isinstance(content, str) and content.strip():
        return content
    if validated is not None:
        return validated.model_dump_json()
    if isinstance(parsed, Mapping):
        try:
            return json.dumps(parsed, separators=(",", ":"))
        except (TypeError, ValueError):
            pass
    return content if isinstance(content, str) else ""


class GeminiClient:
    def __init__(self, config: GeminiConfig) -> None:
        if config.provider != "gemini" or not config.api_key:
            raise ValueError("GeminiClient requires valid Gemini configuration.")
        self.config = config

    def complete(
        self,
        system_prompt: str,
        requirement: str,
        *,
        max_output_tokens: int | None = None,
    ) -> LLMCallResult:
        config = self.config
        started = perf_counter()
        try:
            with genai.Client(
                api_key=config.api_key,
                http_options=types.HttpOptions(
                    timeout=int(config.timeout_seconds * 1000),
                    retry_options=types.HttpRetryOptions(attempts=1),
                ),
            ) as client:
                response = client.models.generate_content(
                    model=config.model,
                    contents=requirement,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=0.1,
                        max_output_tokens=(
                            max_output_tokens
                            if max_output_tokens is not None
                            else config.max_output_tokens
                        ),
                        automatic_continuation=False,
                        response_mime_type="application/json",
                    ),
                )
        except genai_errors.APIError as error:
            raise _api_failure(error, config, started) from error
        except TimeoutException as error:
            raise LLMTimeoutError(**_failure_metadata(error, config, started)) from error
        except (ConnectError, NetworkError) as error:
            raise LLMConnectionError(**_failure_metadata(error, config, started)) from error
        except Exception as error:
            raise LLMUnexpectedProviderError(
                **_failure_metadata(error, config, started)
            ) from error

        content = _response_text(response)
        candidates = getattr(response, "candidates", None) or []
        finish_reason = None
        if candidates:
            reason = getattr(candidates[0], "finish_reason", None)
            finish_reason = getattr(reason, "name", None) or (
                reason if isinstance(reason, str) else None
            )

        return LLMCallResult(
            content=content,
            model=config.model,
            duration_seconds=perf_counter() - started,
            response_character_count=len(content),
            request_id=getattr(response, "response_id", None),
            finish_reason=finish_reason,
        )
