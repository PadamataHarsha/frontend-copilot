import json
import logging
import math
import random
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from fastapi import HTTPException
from pydantic import ValidationError

from app.clients.gemini_client import GeminiClient
from app.clients.llm_client import (
    LLMAuthenticationError,
    LLMBadRequestError,
    LLMCallResult,
    LLMConnectionError,
    LLMEmptyResponseError,
    LLMFailure,
    LLMMalformedJSONError,
    LLMModelNotFoundError,
    LLMRateLimitError,
    LLMSchemaInvalidError,
    LLMTemporaryProviderError,
    LLMTimeoutError,
    LLMUnexpectedProviderError,
)
from app.core.config import LLMConfigurationError, UC6LLMConfig
from app.prompts.accessibility_prompt import ACCESSIBILITY_REVIEW_PROMPT
from app.schemas.accessibility import (
    REVIEW_DISCLAIMER,
    AccessibilityFinding,
    AccessibilityReviewRequest,
    AccessibilityReviewResponse,
    AccessibilityReviewSummary,
    Severity,
)

LOGGER = logging.getLogger(__name__)
MAX_PROVIDER_CALLS = 2
MAX_REPAIR_OUTPUT_CHARACTERS = 4_000
GEMINI_RETRY_BASE_SECONDS = 2.0
GEMINI_RETRY_JITTER_SECONDS = 0.5
MAX_RETRY_AFTER_SECONDS = 5.0
REPAIR_SYSTEM_PROMPT = (
    "Repair the supplied UC6 accessibility review JSON to match the required "
    "contract. Use only evidence in the invalid response. Return corrected JSON only."
)
REPAIR_CONTRACT = (
    '{"review_name":"string","review_disclaimer":"'
    + REVIEW_DISCLAIMER
    + '","accessibility_score":0,"summary":{"critical":0,"high":0,'
    '"medium":0,"low":0},"findings":[{"id":"a11y-001",'
    '"severity":"high","category":"forms","criterion":"WCAG 2.2 - '
    '3.3.2 Labels or Instructions","issue":"string","impact":"string",'
    '"recommendation":"string"}],"strengths":[{"id":"strength-001",'
    '"category":"labels","description":"string"}],'
    '"reviewed_standards":["WCAG 2.2"]}'
)
SEVERITY_ALIASES = {
    "urgent": "critical",
    "major": "high",
    "moderate": "medium",
    "minor": "low",
}
CATEGORY_ALIASES = {
    "form": "forms",
    "label": "labels",
    "error": "errors",
    "instruction": "instructions",
    "response": "responsive",
    "semantic": "semantics",
}
TOP_LEVEL_KEYS = {
    "review_name",
    "review_disclaimer",
    "accessibility_score",
    "summary",
    "findings",
    "strengths",
    "reviewed_standards",
}
SUMMARY_KEYS = {"critical", "high", "medium", "low"}
SEVERITY_DEDUCTIONS: dict[Severity, int] = {
    "critical": 25,
    "high": 12,
    "medium": 6,
    "low": 2,
}
FINDING_KEYS = {
    "id",
    "severity",
    "category",
    "criterion",
    "component_id",
    "issue",
    "impact",
    "recommendation",
    "example_fix",
}
STRENGTH_KEYS = {"id", "category", "description"}


class _AccessibilityNormalizationError(Exception):
    pass


class _AccessibilityNormalizationFailure(LLMSchemaInvalidError):
    category = "normalization_failure"


class _AccessibilityPydanticValidationFailure(LLMSchemaInvalidError):
    category = "pydantic_validation_failure"

    def __init__(
        self,
        *,
        diagnostics: tuple[tuple[str, str, str], ...],
        **metadata,
    ) -> None:
        super().__init__(**metadata)
        self.diagnostics = diagnostics


def _calculate_accessibility_score(
    findings: list[AccessibilityFinding],
) -> int:
    deductions = sum(
        SEVERITY_DEDUCTIONS[finding.severity]
        for finding in findings
    )
    return max(0, 100 - deductions)


def _calculate_accessibility_summary(
    findings: list[AccessibilityFinding],
) -> AccessibilityReviewSummary:
    counts: dict[Severity, int] = {
        "critical": 0,
        "high": 0,
        "medium": 0,
        "low": 0,
    }

    for finding in findings:
        counts[finding.severity] += 1

    return AccessibilityReviewSummary(**counts)


def _safe_log_value(value: object | None, limit: int = 128) -> str | None:
    if value is None:
        return None
    return "".join(character for character in str(value) if character.isprintable())[
        :limit
    ]


def _retry_delay(retry_after: str | None) -> float:
    if retry_after:
        try:
            delay = float(retry_after)
        except ValueError:
            try:
                retry_time = parsedate_to_datetime(retry_after)
                if retry_time.tzinfo is None:
                    retry_time = retry_time.replace(tzinfo=timezone.utc)
                delay = (retry_time - datetime.now(timezone.utc)).total_seconds()
            except (IndexError, TypeError, ValueError, OverflowError):
                delay = math.nan
        if math.isfinite(delay) and 0 <= delay <= MAX_RETRY_AFTER_SECONDS:
            return delay

    jitter = min(
        max(random.uniform(0.0, GEMINI_RETRY_JITTER_SECONDS), 0.0),
        GEMINI_RETRY_JITTER_SECONDS,
    )
    return min(
        GEMINI_RETRY_BASE_SECONDS + jitter,
        MAX_RETRY_AFTER_SECONDS,
    )


def _safe_path(location: tuple[object, ...]) -> str:
    parts = []
    for part in location:
        if isinstance(part, int) and part >= 0:
            parts.append(str(part))
        elif isinstance(part, str) and re.fullmatch(
            r"[A-Za-z_][A-Za-z0-9_-]{0,79}", part
        ):
            parts.append(part)
        else:
            parts.append("unknown")
    return ".".join(parts) or "payload"


def _safe_validation_message(error_type: str) -> str:
    if error_type == "missing":
        return "Required response field is missing."
    if error_type in {"literal_error", "enum"}:
        return "Response value is not one of the allowed options."
    if error_type == "string_pattern_mismatch":
        return "Response value does not match the required format."
    if error_type.endswith("_too_long"):
        return "Response value exceeds the allowed length or item count."
    if error_type.endswith("_too_short"):
        return "Response value is shorter than the allowed minimum."
    if error_type in {
        "int_type",
        "int_parsing",
        "string_type",
        "list_type",
        "dict_type",
        "bool_type",
    }:
        return "Response value has the wrong type."
    return "Response value failed schema validation."


def _validation_diagnostics(
    error: ValidationError,
) -> tuple[tuple[str, str, str], ...]:
    diagnostics = []
    for detail in error.errors(
        include_input=False,
        include_context=False,
        include_url=False,
    ):
        error_type = detail.get("type", "validation_error")
        if not isinstance(error_type, str) or not re.fullmatch(
            r"[a-z0-9_]{1,80}", error_type
        ):
            error_type = "validation_error"
        diagnostics.append(
            (
                _safe_path(detail.get("loc", ())),
                error_type,
                _safe_validation_message(error_type),
            )
        )
    return tuple(diagnostics) or (
        ("payload", "validation_error", "Response value failed schema validation."),
    )


def _normalize_text(value: object, *, optional: bool = False) -> object:
    if not isinstance(value, str):
        return value
    normalized = value.strip()
    return None if optional and not normalized else normalized


def _normalize_id(value: object) -> object:
    if not isinstance(value, str):
        return value
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")


def _pick_object(value: object, allowed_keys: set[str]) -> object:
    if not isinstance(value, dict):
        return value
    return {key: item for key, item in value.items() if key in allowed_keys}


def _submitted_ids(value: object) -> set[str]:
    ids: set[str] = set()

    def visit(item: object) -> None:
        if isinstance(item, dict):
            raw_id = item.get("id")
            if isinstance(raw_id, str) and raw_id.strip():
                normalized = _normalize_id(raw_id)
                if isinstance(normalized, str) and normalized:
                    ids.add(normalized)
            for child in item.values():
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(value)
    return ids


def _normalize_enum(
    value: object,
    aliases: dict[str, str],
) -> object:
    if not isinstance(value, str):
        return value
    normalized = value.strip().lower()
    return aliases.get(normalized, normalized)


def _normalize_payload(
    payload: object,
    request: AccessibilityReviewRequest,
) -> object:
    if not isinstance(payload, dict):
        raise _AccessibilityNormalizationError

    normalized = _pick_object(payload, TOP_LEVEL_KEYS)
    assert isinstance(normalized, dict)

    for key in ("review_name", "review_disclaimer"):
        if key in normalized:
            normalized[key] = _normalize_text(normalized[key])

    if "summary" in normalized:
        normalized["summary"] = _pick_object(normalized["summary"], SUMMARY_KEYS)

    valid_component_ids = _submitted_ids(request.content)
    if request.content_type == "requirement":
        valid_component_ids.clear()

    if isinstance(normalized.get("findings"), list):
        findings = []
        for raw_finding in normalized["findings"]:
            finding = _pick_object(raw_finding, FINDING_KEYS)
            if not isinstance(finding, dict):
                findings.append(finding)
                continue
            for key in (
                "id",
                "criterion",
                "issue",
                "impact",
                "recommendation",
                "example_fix",
            ):
                if key in finding:
                    finding[key] = _normalize_text(
                        finding[key],
                        optional=key == "example_fix",
                    )
            if "id" in finding:
                finding["id"] = _normalize_id(finding["id"])
            for key, aliases in (
                ("severity", SEVERITY_ALIASES),
                ("category", CATEGORY_ALIASES),
            ):
                if key in finding:
                    finding[key] = _normalize_enum(finding[key], aliases)
            if "component_id" in finding:
                component_id = _normalize_text(
                    finding["component_id"],
                    optional=True,
                )
                if isinstance(component_id, str):
                    component_id = _normalize_id(component_id)
                    if component_id not in valid_component_ids:
                        component_id = None
                finding["component_id"] = component_id
            findings.append(finding)
        normalized["findings"] = findings

    if isinstance(normalized.get("strengths"), list):
        strengths = []
        for raw_strength in normalized["strengths"]:
            strength = _pick_object(raw_strength, STRENGTH_KEYS)
            if not isinstance(strength, dict):
                strengths.append(strength)
                continue
            for key in ("id", "description"):
                if key in strength:
                    strength[key] = _normalize_text(strength[key])
            if "id" in strength:
                strength["id"] = _normalize_id(strength["id"])
            if "category" in strength:
                strength["category"] = _normalize_enum(
                    strength["category"], CATEGORY_ALIASES
                )
            strengths.append(strength)
        normalized["strengths"] = strengths

    if isinstance(normalized.get("reviewed_standards"), list):
        standards = []
        seen_standards: set[str] = set()
        for raw_standard in normalized["reviewed_standards"]:
            standard = _normalize_text(raw_standard)
            if isinstance(standard, str):
                if not standard:
                    continue
                key = standard.casefold()
                if key in seen_standards:
                    continue
                seen_standards.add(key)
            standards.append(standard)
        normalized["reviewed_standards"] = standards

    return normalized


def _result_metadata(result: LLMCallResult) -> dict:
    return {
        "model": result.model,
        "duration_seconds": result.duration_seconds,
        "provider_status": result.provider_status,
        "request_id": result.request_id,
        "retry_after": result.retry_after,
        "response_character_count": result.response_character_count,
        "finish_reason": result.finish_reason,
    }


def _parse_and_validate(
    result: LLMCallResult,
    request: AccessibilityReviewRequest,
) -> AccessibilityReviewResponse:
    metadata = _result_metadata(result)
    if not result.content.strip():
        raise LLMEmptyResponseError(
            exception_class="LLMEmptyResponseError",
            **metadata,
        )

    try:
        payload = json.loads(result.content)
    except json.JSONDecodeError as error:
        raise LLMMalformedJSONError(
            exception_class=type(error).__name__,
            **metadata,
        ) from error

    try:
        normalized = _normalize_payload(payload, request)
        if not isinstance(normalized, dict):
            raise _AccessibilityNormalizationError

        raw_findings = normalized.get("findings")
        if not isinstance(raw_findings, list):
            raise _AccessibilityNormalizationError

        validated_findings = [
            AccessibilityFinding.model_validate(finding)
            for finding in raw_findings
        ]
        normalized["summary"] = _calculate_accessibility_summary(
            validated_findings,
        ).model_dump()
        normalized["accessibility_score"] = _calculate_accessibility_score(
            validated_findings,
        )

        return AccessibilityReviewResponse.model_validate(normalized)
    except _AccessibilityNormalizationError as error:
        raise _AccessibilityNormalizationFailure(
            exception_class=type(error).__name__,
            **metadata,
        ) from error
    except ValidationError as error:
        raise _AccessibilityPydanticValidationFailure(
            exception_class=type(error).__name__,
            diagnostics=_validation_diagnostics(error),
            **metadata,
        ) from error


def _repair_request(invalid_output: str) -> str:
    return (
        f"Required AccessibilityReviewResponse JSON shape: {REPAIR_CONTRACT}\n"
        "Allowed severities: critical, high, medium, low.\n"
        "Allowed categories: structure, forms, labels, keyboard, focus, contrast, "
        "errors, instructions, responsive, semantics, status, content.\n"
        f"Use this exact disclaimer: {REVIEW_DISCLAIMER}\n"
        "Use WCAG 2.2 in reviewed_standards. Finding IDs and strength IDs must "
        "each be unique lowercase kebab case and must not overlap. The summary "
        "counts must exactly match finding severities. Do not invent findings, "
        "strengths, or component IDs.\n"
        "Invalid response (truncated if necessary):\n"
        f"{invalid_output[:MAX_REPAIR_OUTPUT_CHARACTERS]}\n"
        "Return corrected JSON only."
    )


def _log_attempt(
    *,
    config: UC6LLMConfig | None,
    purpose: str,
    attempt: int,
    category: str,
    exception_class: str | None,
    duration_seconds: float,
    response_character_count: int,
    provider_status: int | None = None,
    request_id: str | None = None,
    retry_after: str | None = None,
    finish_reason: str | None = None,
) -> None:
    provider = config.provider if config else "gemini"
    model = config.model if config else "unknown"
    log_method = LOGGER.info if category == "none" else LOGGER.warning
    log_method(
        "accessibility_review_attempt use_case_id=uc06 provider=%s "
        "effective_model=%s call_purpose=%s attempt_number=%d "
        "failure_category=%s exception_class=%s provider_http_status=%s "
        "provider_request_id=%s retry_after=%s duration_ms=%.1f "
        "response_character_count=%d finish_reason=%s",
        _safe_log_value(provider),
        _safe_log_value(model),
        purpose,
        attempt,
        category,
        _safe_log_value(exception_class),
        provider_status,
        _safe_log_value(request_id),
        _safe_log_value(retry_after, 64),
        duration_seconds * 1000,
        response_character_count,
        _safe_log_value(finish_reason),
    )


def _log_failure(
    error: LLMFailure,
    *,
    config: UC6LLMConfig,
    purpose: str,
    attempt: int,
) -> None:
    if isinstance(error, _AccessibilityPydanticValidationFailure):
        diagnostics = error.diagnostics
    elif isinstance(error, _AccessibilityNormalizationFailure):
        diagnostics = (
            ("payload", "normalization_error", "Payload normalization failed."),
        )
    else:
        diagnostics = ()

    if diagnostics:
        for path, error_type, message in diagnostics:
            LOGGER.warning(
                "uc06_validation_error use_case_id=uc06 provider=gemini "
                "failure_category=%s attempt_number=%d call_purpose=%s "
                "validation_path=%s validation_type=%s validation_message=%s "
                "effective_model=%s response_character_count=%d finish_reason=%s",
                error.category,
                attempt,
                purpose,
                path,
                error_type,
                message,
                _safe_log_value(config.model),
                error.response_character_count,
                _safe_log_value(error.finish_reason),
            )
        return

    _log_attempt(
        config=config,
        purpose=purpose,
        attempt=attempt,
        category=error.category,
        exception_class=error.exception_class,
        duration_seconds=error.duration_seconds,
        response_character_count=error.response_character_count,
        provider_status=error.provider_status,
        request_id=error.request_id,
        retry_after=error.retry_after,
        finish_reason=error.finish_reason,
    )


def _http_error(error: LLMFailure) -> HTTPException:
    if isinstance(error, LLMTimeoutError) or (
        isinstance(error, LLMTemporaryProviderError)
        and error.provider_status == 408
    ):
        status_code, detail = 504, "The AI response timed out."
    elif isinstance(
        error,
        (LLMRateLimitError, LLMConnectionError, LLMTemporaryProviderError),
    ):
        status_code, detail = 503, "The AI service is temporarily unavailable."
    elif isinstance(error, LLMModelNotFoundError):
        status_code, detail = 502, "The requested AI model is unavailable."
    elif isinstance(error, LLMAuthenticationError):
        status_code, detail = 502, "The AI provider rejected the request."
    elif isinstance(error, LLMBadRequestError):
        status_code, detail = 502, "The AI provider rejected the generation request."
    elif isinstance(
        error,
        (
            LLMEmptyResponseError,
            LLMMalformedJSONError,
            LLMSchemaInvalidError,
        ),
    ):
        status_code, detail = 502, "The AI returned an invalid accessibility review."
    elif isinstance(error, LLMUnexpectedProviderError):
        status_code, detail = 502, "The AI provider returned an unexpected response."
    else:
        status_code, detail = 502, "The accessibility review could not be completed."
    return HTTPException(status_code=status_code, detail=detail)


class _ProviderCallBudget:
    def __init__(self, config: UC6LLMConfig, client: GeminiClient) -> None:
        self.config = config
        self.client = client
        self.calls = 0
        self.last_purpose = "generation"

    def call(self, system_prompt: str, content: str, *, purpose: str) -> LLMCallResult:
        if self.calls >= MAX_PROVIDER_CALLS:
            raise RuntimeError("UC6 provider call budget exhausted")
        self.calls += 1
        self.last_purpose = purpose
        try:
            result = self.client.complete(
                system_prompt,
                content,
                max_output_tokens=self.config.max_output_tokens,
            )
        except LLMFailure as error:
            _log_failure(
                error,
                config=self.config,
                purpose=purpose,
                attempt=self.calls,
            )
            if purpose == "generation" and error.retryable and self.calls < MAX_PROVIDER_CALLS:
                delay = _retry_delay(error.retry_after)
                LOGGER.info(
                    "uc06_retry_scheduled use_case_id=uc06 provider=gemini "
                    "retry_delay_ms=%d retry_reason=%s next_attempt=%d",
                    round(delay * 1000),
                    error.category,
                    self.calls + 1,
                )
                time.sleep(delay)
                return self.call(system_prompt, content, purpose="retry")
            raise

        _log_attempt(
            config=self.config,
            purpose=purpose,
            attempt=self.calls,
            category="none",
            exception_class=None,
            duration_seconds=result.duration_seconds,
            response_character_count=result.response_character_count,
            provider_status=result.provider_status,
            request_id=result.request_id,
            retry_after=result.retry_after,
            finish_reason=result.finish_reason,
        )
        return result


class AccessibilityService:
    @staticmethod
    def normalize_payload(
        payload: object,
        request: AccessibilityReviewRequest,
    ) -> object:
        return _normalize_payload(payload, request)

    @staticmethod
    def review(
        request: AccessibilityReviewRequest,
    ) -> AccessibilityReviewResponse:
        try:
            config = UC6LLMConfig.from_env()
        except LLMConfigurationError as error:
            _log_attempt(
                config=None,
                purpose="generation",
                attempt=1,
                category="missing_configuration",
                exception_class=type(error).__name__,
                duration_seconds=0,
                response_character_count=0,
            )
            raise HTTPException(
                status_code=500,
                detail="Accessibility review is not configured.",
            ) from error

        client = GeminiClient(config)
        budget = _ProviderCallBudget(config, client)
        provider_content = json.dumps(
            {
                "content_type": request.content_type,
                "content": request.content,
            },
            separators=(",", ":"),
        )

        try:
            result = budget.call(
                ACCESSIBILITY_REVIEW_PROMPT,
                provider_content,
                purpose="generation",
            )
        except LLMFailure as error:
            raise _http_error(error) from error

        try:
            return _parse_and_validate(result, request)
        except LLMFailure as output_error:
            _log_failure(
                output_error,
                config=config,
                purpose=budget.last_purpose,
                attempt=budget.calls,
            )
            if budget.calls >= MAX_PROVIDER_CALLS:
                raise _http_error(output_error) from output_error

        try:
            repaired = budget.call(
                REPAIR_SYSTEM_PROMPT,
                _repair_request(result.content),
                purpose="repair",
            )
        except LLMFailure as provider_error:
            raise _http_error(provider_error) from provider_error

        try:
            return _parse_and_validate(repaired, request)
        except LLMFailure as repair_error:
            _log_failure(
                repair_error,
                config=config,
                purpose=budget.last_purpose,
                attempt=budget.calls,
            )
            raise _http_error(repair_error) from repair_error