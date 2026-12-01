import json
import logging
import math
import os
import random
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from fastapi import HTTPException
from pydantic import ValidationError

from app.clients.gemini_client import GeminiClient
from app.clients.llm_client import (
    LLMAuthenticationError,
    LLMBadRequestError,
    LLMCallResult,
    LLMClient,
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
from app.core.config import LLMConfigurationError, UC2LLMConfig
from app.prompts.screen_prompt import SYSTEM_PROMPT
from app.schemas.screen import ScreenResponse
from app.services.wireframe_service import WireframeService

LOGGER = logging.getLogger(__name__)
MAX_PROVIDER_CALLS = 2
MAX_REPAIR_OUTPUT_CHARACTERS = 4000
GEMINI_RETRY_BASE_SECONDS = 2.0
GEMINI_RETRY_JITTER_SECONDS = 0.5
MAX_RETRY_AFTER_SECONDS = 5.0
REPAIR_SYSTEM_PROMPT = (
    "Repair this UC2 screen response to match the supplied schema. "
    "Return corrected JSON only."
)
REPAIR_SCHEMA = json.dumps(
    ScreenResponse.model_json_schema(),
    separators=(",", ":"),
)
COMPONENT_ALIASES = {
    "dropdown": "Select",
    "input": "TextInput",
    "amountinput": "NumberInput",
    "emailfield": "EmailInput",
    "passwordfield": "PasswordInput",
    "textarea": "TextArea",
    "startdatepicker": "DatePicker",
    "enddatepicker": "DatePicker",
    "submitbutton": "Button",
    "cancelbutton": "Button",
    "confirmbutton": "Button",
    "successmessage": "Alert",
    "errormessage": "Alert",
    "validationmessage": "Alert",
    "balancecard": "SummaryCard",
}


class _ScreenNormalizationError(Exception):
    pass


@dataclass(frozen=True)
class _ValidationDiagnostic:
    path: str
    error_type: str
    message: str


class _ScreenNormalizationFailure(LLMSchemaInvalidError):
    category = "normalization_failure"


class _ScreenPydanticValidationFailure(LLMSchemaInvalidError):
    category = "pydantic_validation_failure"

    def __init__(
        self,
        *,
        validation_diagnostics: tuple[_ValidationDiagnostic, ...],
        **metadata,
    ) -> None:
        super().__init__(**metadata)
        self.validation_diagnostics = validation_diagnostics


def _safe_log_value(value: object | None, limit: int = 128) -> str | None:
    if value is None:
        return None
    return "".join(character for character in str(value) if character.isprintable())[
        :limit
    ]


def _gemini_retry_delay(retry_after: str | None) -> float:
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


def _log_attempt(
    *,
    purpose: str,
    attempt_number: int,
    category: str,
    exception_class: str | None,
    model: str,
    duration_seconds: float,
    response_character_count: int,
    provider: str = "groq",
    provider_status: int | None = None,
    request_id: str | None = None,
    retry_after: str | None = None,
    finish_reason: str | None = None,
) -> None:
    log_method = LOGGER.info if category == "none" else LOGGER.warning
    log_method(
        "screen_generation_attempt use_case_id=uc02 provider=%s "
        "effective_model=%s "
        "call_purpose=%s attempt_number=%d failure_category=%s "
        "exception_class=%s provider_http_status=%s provider_request_id=%s "
        "retry_after=%s duration_ms=%.1f response_character_count=%d "
        "finish_reason=%s",
        provider,
        _safe_log_value(model),
        purpose,
        attempt_number,
        category,
        _safe_log_value(exception_class),
        provider_status,
        _safe_log_value(request_id),
        _safe_log_value(retry_after, 64),
        duration_seconds * 1000,
        response_character_count,
        _safe_log_value(finish_reason),
    )


def _log_provider_failure(
    error: LLMFailure,
    *,
    attempt_number: int,
    purpose: str,
    provider: str,
) -> None:
    if isinstance(error, _ScreenPydanticValidationFailure):
        for diagnostic in error.validation_diagnostics:
            _log_validation_failure(
                category=error.category,
                diagnostic=diagnostic,
                attempt_number=attempt_number,
                purpose=purpose,
                provider=provider,
                model=error.model,
                response_character_count=error.response_character_count,
                finish_reason=error.finish_reason,
            )
        return
    if isinstance(error, _ScreenNormalizationFailure):
        _log_validation_failure(
            category=error.category,
            diagnostic=_ValidationDiagnostic(
                path="payload",
                error_type="normalization_error",
                message="Model output could not be normalized.",
            ),
            attempt_number=attempt_number,
            purpose=purpose,
            provider=provider,
            model=error.model,
            response_character_count=error.response_character_count,
            finish_reason=error.finish_reason,
        )
        return

    _log_attempt(
        purpose=purpose,
        attempt_number=attempt_number,
        category=error.category,
        exception_class=error.exception_class,
        model=error.model,
        duration_seconds=error.duration_seconds,
        response_character_count=error.response_character_count,
        provider=provider,
        provider_status=error.provider_status,
        request_id=error.request_id,
        retry_after=error.retry_after,
        finish_reason=error.finish_reason,
    )


def _log_validation_failure(
    *,
    category: str,
    diagnostic: _ValidationDiagnostic,
    attempt_number: int,
    purpose: str,
    provider: str,
    model: str,
    response_character_count: int,
    finish_reason: str | None,
) -> None:
    LOGGER.warning(
        "uc02_validation_error use_case_id=uc02 provider=%s "
        "failure_category=%s "
        "attempt_number=%d call_purpose=%s validation_path=%s "
        "validation_type=%s validation_message=%s effective_model=%s "
        "response_character_count=%d finish_reason=%s",
        provider,
        category,
        attempt_number,
        purpose,
        diagnostic.path,
        diagnostic.error_type,
        diagnostic.message,
        _safe_log_value(model),
        response_character_count,
        _safe_log_value(finish_reason),
    )


def _safe_validation_path(location: tuple[object, ...]) -> str:
    segments = []
    for part in location:
        if isinstance(part, int) and part >= 0:
            segments.append(str(part))
        elif (
            isinstance(part, str)
            and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]{0,79}", part)
        ):
            segments.append(part)
        else:
            segments.append("unknown")
    return ".".join(segments) or "payload"


def _safe_validation_message(path: str, error_type: str) -> str:
    if error_type == "literal_error":
        if path == "layout.type":
            return (
                "Use one of: single-column, sidebar-content, split-panel, "
                "dashboard-grid."
            )
        if path.endswith(".layout"):
            return (
                "Use one of: single-column, two-column, three-column, grid, "
                "stack."
            )
        if path.endswith(".variant"):
            return "Use primary, secondary, danger, or ghost for button variants."
        return "Value is not one of the allowed options."
    if error_type == "missing":
        return "Required field is missing."
    if error_type == "value_error":
        if path.startswith("design_tokens.") and path.endswith("_color"):
            return "Color values must use six-digit hexadecimal format."
        return "Value failed schema validation."
    if error_type.endswith("_too_long"):
        return "Value exceeds the allowed maximum length or item count."
    if error_type.endswith("_too_short"):
        return "Value is shorter than the allowed minimum length or item count."
    if error_type in {"string_type", "bool_type", "list_type", "dict_type"}:
        return "Value has the wrong type."
    return "Value failed schema validation."


def _validation_diagnostics(error: ValidationError) -> tuple[_ValidationDiagnostic, ...]:
    diagnostics = []
    for detail in error.errors(
        include_input=False,
        include_context=False,
        include_url=False,
    ):
        path = _safe_validation_path(detail.get("loc", ()))
        error_type = detail.get("type", "validation_error")
        if not isinstance(error_type, str) or not re.fullmatch(
            r"[a-z0-9_]{1,80}", error_type
        ):
            error_type = "validation_error"
        diagnostics.append(
            _ValidationDiagnostic(
                path=path,
                error_type=error_type,
                message=_safe_validation_message(path, error_type),
            )
        )
    return tuple(diagnostics) or (
        _ValidationDiagnostic(
            path="payload",
            error_type="validation_error",
            message="Value failed schema validation.",
        ),
    )


def _normalization_text(value: object, *, blank_as_none: bool = False) -> object:
    if not isinstance(value, str):
        return value
    normalized = value.strip()
    return None if blank_as_none and not normalized else normalized


def _kebab_id(value: object) -> object:
    if not isinstance(value, str):
        return value
    normalized = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    if not normalized:
        raise _ScreenNormalizationError
    return normalized


def _normalize_payload(payload: object) -> object:
    if not isinstance(payload, dict):
        raise _ScreenNormalizationError

    normalized = dict(payload)
    for field in ("screen_name", "screen_description"):
        value = normalized.get(field)
        if not isinstance(value, str) or not value.strip():
            raise _ScreenNormalizationError
        normalized[field] = value.strip()

    layout = normalized.get("layout")
    if isinstance(layout, dict):
        normalized_layout = dict(layout)
        for field in ("type", "max_width", "section_gap"):
            if field in normalized_layout:
                normalized_layout[field] = _normalization_text(
                    normalized_layout[field]
                )
        normalized["layout"] = normalized_layout

    raw_sections = normalized.get("sections")
    if not isinstance(raw_sections, list):
        raise _ScreenNormalizationError

    sections = []
    for raw_section in raw_sections:
        if not isinstance(raw_section, dict):
            sections.append(raw_section)
            continue

        section = dict(raw_section)
        if "id" in section:
            section["id"] = _kebab_id(section["id"])
        for field in ("title", "description", "layout"):
            if field in section:
                section[field] = _normalization_text(
                    section[field],
                    blank_as_none=field == "description",
                )

        raw_components = section.get("components")
        if isinstance(raw_components, list):
            components = []
            for raw_component in raw_components:
                if not isinstance(raw_component, dict):
                    components.append(raw_component)
                    continue

                component = dict(raw_component)
                if "id" in component:
                    component["id"] = _kebab_id(component["id"])
                for field in ("type", "label", "variant"):
                    if field in component:
                        component[field] = _normalization_text(component[field])
                component_type = component.get("type")
                if isinstance(component_type, str):
                    component["type"] = COMPONENT_ALIASES.get(
                        component_type.casefold(), component_type
                    )
                for field in ("placeholder", "value"):
                    if field in component:
                        component[field] = _normalization_text(
                            component[field],
                            blank_as_none=True,
                        )

                options = component.get("options")
                if isinstance(options, list):
                    normalized_options = []
                    for option in options:
                        if isinstance(option, str):
                            option = option.strip()
                            if option and option not in normalized_options:
                                normalized_options.append(option)
                        else:
                            normalized_options.append(option)
                    component["options"] = normalized_options
                components.append(component)
            section["components"] = components

        sections.append(section)

    unique_sections = []
    for section in sections:
        if section not in unique_sections:
            unique_sections.append(section)

    if not unique_sections or len(unique_sections) > 8:
        raise _ScreenNormalizationError
    normalized["sections"] = unique_sections

    tokens = normalized.get("design_tokens")
    if isinstance(tokens, dict):
        normalized_tokens = dict(tokens)
        for name, value in normalized_tokens.items():
            normalized_tokens[name] = _normalization_text(value)
        normalized["design_tokens"] = normalized_tokens

    rules = normalized.get("responsive_rules")
    if isinstance(rules, list):
        normalized_rules = []
        for raw_rule in rules:
            if isinstance(raw_rule, dict):
                rule = dict(raw_rule)
                for field in ("breakpoint", "behavior"):
                    if field in rule:
                        rule[field] = _normalization_text(rule[field])
                normalized_rules.append(rule)
            else:
                normalized_rules.append(raw_rule)
        normalized["responsive_rules"] = normalized_rules

    return normalized


def _failure_metadata(result: LLMCallResult) -> dict:
    return {
        "model": result.model,
        "duration_seconds": result.duration_seconds,
        "provider_status": result.provider_status,
        "request_id": result.request_id,
        "retry_after": result.retry_after,
        "response_character_count": result.response_character_count,
        "finish_reason": result.finish_reason,
    }


def _parse_and_validate(result: LLMCallResult) -> ScreenResponse:
    metadata = _failure_metadata(result)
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
        normalized = _normalize_payload(payload)
    except _ScreenNormalizationError as error:
        raise _ScreenNormalizationFailure(
            exception_class=type(error).__name__,
            **metadata,
        ) from error
    try:
        return ScreenResponse.model_validate(normalized)
    except ValidationError as error:
        raise _ScreenPydanticValidationFailure(
            exception_class=type(error).__name__,
            validation_diagnostics=_validation_diagnostics(error),
            **metadata,
        ) from error


def _repair_request(invalid_output: str) -> str:
    return (
        f"Required ScreenResponse JSON schema: {REPAIR_SCHEMA}\n"
        "Invalid response (truncated if necessary):\n"
        f"{invalid_output[:MAX_REPAIR_OUTPUT_CHARACTERS]}\n"
        "Return corrected JSON only."
    )


def _http_error(error: LLMFailure) -> HTTPException:
    if isinstance(
        error,
        (
            LLMRateLimitError,
            LLMConnectionError,
            LLMTemporaryProviderError,
        ),
    ) or (isinstance(error, LLMBadRequestError) and error.retryable):
        status_code, detail = 503, "The AI service is temporarily unavailable."
    elif isinstance(error, LLMTimeoutError):
        status_code, detail = 504, "The AI response timed out."
    elif isinstance(error, LLMModelNotFoundError):
        status_code, detail = 502, "The requested AI model is unavailable."
    elif isinstance(error, LLMAuthenticationError):
        status_code, detail = 502, "The AI provider rejected the request."
    elif isinstance(error, LLMBadRequestError):
        status_code, detail = 502, "The AI provider rejected the generation request."
    elif isinstance(
        error,
        (LLMEmptyResponseError, LLMMalformedJSONError, LLMSchemaInvalidError),
    ):
        status_code, detail = 502, "The AI returned an invalid result."
    elif isinstance(error, LLMUnexpectedProviderError):
        status_code, detail = 502, "The AI provider returned an unexpected response."
    else:
        status_code, detail = 502, "Screen generation failed at the provider."
    return HTTPException(status_code=status_code, detail=detail)


class _ProviderCallBudget:
    def __init__(
        self,
        client: LLMClient | GeminiClient,
        config: UC2LLMConfig,
    ) -> None:
        self.client = client
        self.config = config
        self.max_output_tokens = config.max_output_tokens
        self.calls = 0
        self.last_attempt_number = 0
        self.last_purpose = "generation"

    def complete(
        self,
        system_prompt: str,
        user_content: str,
        *,
        purpose: str,
    ) -> LLMCallResult:
        attempt_purpose = purpose
        while self.calls < MAX_PROVIDER_CALLS:
            self.calls += 1
            try:
                result = self.client.complete(
                    system_prompt,
                    user_content,
                    max_output_tokens=self.max_output_tokens,
                )
            except LLMFailure as error:
                _log_provider_failure(
                    error,
                    attempt_number=self.calls,
                    purpose=attempt_purpose,
                    provider=self.config.provider,
                )
                if (
                    attempt_purpose == "generation"
                    and error.retryable
                    and self.calls < MAX_PROVIDER_CALLS
                ):
                    if self.config.provider == "gemini":
                        retry_delay = _gemini_retry_delay(error.retry_after)
                        LOGGER.info(
                            "uc02_retry_scheduled use_case_id=uc02 provider=gemini "
                            "retry_delay_ms=%d retry_reason=%s next_attempt=2",
                            round(retry_delay * 1000),
                            error.category,
                        )
                    else:
                        retry_delay = WireframeService._retry_delay(error.retry_after)
                    time.sleep(retry_delay)
                    attempt_purpose = "retry"
                    continue
                raise

            self.last_attempt_number = self.calls
            self.last_purpose = attempt_purpose
            _log_attempt(
                purpose=attempt_purpose,
                attempt_number=self.calls,
                category="none",
                exception_class=None,
                model=result.model,
                duration_seconds=result.duration_seconds,
                response_character_count=result.response_character_count,
                provider=self.config.provider,
                provider_status=result.provider_status,
                request_id=result.request_id,
                retry_after=result.retry_after,
                finish_reason=result.finish_reason,
            )
            return result
        raise RuntimeError("Provider call budget exhausted")


class ScreenService:
    @staticmethod
    def _normalize_payload(payload: object) -> object:
        return _normalize_payload(payload)

    @staticmethod
    def generate(requirement: str) -> ScreenResponse:
        try:
            config = UC2LLMConfig.from_env()
            client = (
                GeminiClient(config)
                if config.provider == "gemini"
                else LLMClient()
            )
            budget = _ProviderCallBudget(client, config)
            result = budget.complete(
                SYSTEM_PROMPT,
                requirement,
                purpose="generation",
            )
        except LLMConfigurationError as error:
            provider_hint = os.getenv(
                "UC2_LLM_PROVIDER",
                "gemini",
            ).strip().lower()
            if provider_hint not in {"gemini", "groq"}:
                provider_hint = "unknown"
            model_variable = (
                "GEMINI_MODEL" if provider_hint == "gemini" else "LLM_MODEL"
            )
            default_model = (
                "gemini-3.5-flash-lite"
                if provider_hint == "gemini"
                else "qwen/qwen3.8-27b"
            )
            _log_attempt(
                purpose="generation",
                attempt_number=1,
                category="missing_configuration",
                exception_class=type(error).__name__,
                model=os.getenv(model_variable, default_model).strip(),
                duration_seconds=0,
                response_character_count=0,
                provider=provider_hint,
            )
            raise HTTPException(
                status_code=500,
                detail="Screen generation is not configured.",
            ) from error
        except LLMFailure as error:
            raise _http_error(error) from error

        try:
            return _parse_and_validate(result)
        except LLMFailure as output_error:
            first_output_error = output_error
            _log_provider_failure(
                output_error,
                attempt_number=budget.last_attempt_number,
                purpose=budget.last_purpose,
                provider=budget.config.provider,
            )

        if budget.calls >= MAX_PROVIDER_CALLS:
            raise _http_error(first_output_error)

        try:
            repaired = budget.complete(
                REPAIR_SYSTEM_PROMPT,
                _repair_request(result.content),
                purpose="repair",
            )
        except LLMConfigurationError as error:
            _log_attempt(
                purpose="repair",
                attempt_number=budget.calls + 1,
                category="missing_configuration",
                exception_class=type(error).__name__,
                model=budget.config.model,
                duration_seconds=0,
                response_character_count=0,
                provider=budget.config.provider,
            )
            raise HTTPException(
                status_code=500,
                detail="Screen generation is not configured.",
            ) from error
        except LLMFailure as provider_error:
            raise _http_error(provider_error) from provider_error

        try:
            return _parse_and_validate(repaired)
        except LLMFailure as repair_error:
            _log_provider_failure(
                repair_error,
                attempt_number=budget.last_attempt_number,
                purpose=budget.last_purpose,
                provider=budget.config.provider,
            )
            raise _http_error(repair_error) from repair_error
