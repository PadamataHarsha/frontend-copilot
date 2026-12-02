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
from app.core.config import LLMConfigurationError, UC3LLMConfig
from app.prompts.form_prompt import SYSTEM_PROMPT
from app.schemas.form import FormResponse

LOGGER = logging.getLogger(__name__)
MAX_PROVIDER_CALLS = 2
MAX_REPAIR_OUTPUT_CHARACTERS = 4_000
GEMINI_RETRY_BASE_SECONDS = 2.0
GEMINI_RETRY_JITTER_SECONDS = 0.5
MAX_RETRY_AFTER_SECONDS = 5.0
REPAIR_SYSTEM_PROMPT = (
    "Repair this UC3 form response to match the supplied contract. "
    "Preserve the requested business form and every valid field. "
    "Every Select and RadioGroup must contain 2 to 6 nonblank plain-string "
    "options. Never use empty or null options for a choice field. "
    "Options must never contain objects, numbers, booleans, lists, or null. "
    "Use a suitable non-choice field type when meaningful choices cannot be "
    "represented. Return corrected JSON only."
)
REPAIR_CONTRACT = (
    '{"form_name":"string","form_description":"string",'
    '"sections":[{"id":"kebab-case","title":"string",'
    '"description":null,"fields":[{"id":"kebab-case",'
    '"type":"TextInput","label":"string","placeholder":null,'
    '"help_text":null,"required":false,"options":[],"validation_rules":['
    '{"type":"required","value":null,"message":"string"}],'
    '"conditional_rule":null}]}],"actions":[{"id":"kebab-case",'
    '"label":"string","variant":"primary"}],'
    '"responsive_rules":[{"breakpoint":"768px","behavior":"string"}]}'
)
FIELD_TYPES = (
    "TextInput, NumberInput, EmailInput, PasswordInput, TextArea, DatePicker, "
    "TimePicker, Select, SearchInput, Checkbox, RadioGroup, Toggle, FileUpload, "
    "Heading, Text, Alert, SummaryCard, Divider"
)
VALIDATION_TYPES = (
    "required, min_length, max_length, min_value, max_value, pattern, email, "
    "phone, date, date_range, file_type, file_size, custom"
)
CONDITIONAL_OPERATORS = "equals, not_equals, contains, greater_than, less_than, is_checked"
ACTION_VARIANTS = "primary, secondary, danger, ghost"
FIELD_ALIASES = {
    "input": "TextInput",
    "textfield": "TextInput",
    "amountinput": "NumberInput",
    "numberfield": "NumberInput",
    "emailfield": "EmailInput",
    "passwordfield": "PasswordInput",
    "textarea": "TextArea",
    "dropdown": "Select",
    "combobox": "Select",
    "datefield": "DatePicker",
    "timefield": "TimePicker",
    "upload": "FileUpload",
    "fileinput": "FileUpload",
    "checkbox": "Checkbox",
    "radio": "RadioGroup",
    "switch": "Toggle",
    "message": "Alert",
    "infocard": "SummaryCard",
}
for _field_type in FIELD_TYPES.split(", "):
    FIELD_ALIASES[_field_type.casefold()] = _field_type


class _FormNormalizationError(Exception):
    pass


class _FormNormalizationFailure(LLMSchemaInvalidError):
    category = "normalization_failure"


class _FormPydanticValidationFailure(LLMSchemaInvalidError):
    category = "pydantic_validation_failure"

    def __init__(
        self,
        *,
        diagnostics: tuple[tuple[str, str, str], ...],
        **metadata,
    ) -> None:
        super().__init__(**metadata)
        self.diagnostics = diagnostics


def _safe_log_value(value: object | None, limit: int = 128) -> str | None:
    if value is None:
        return None
    return "".join(character for character in str(value) if character.isprintable())[:limit]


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
    return min(GEMINI_RETRY_BASE_SECONDS + jitter, MAX_RETRY_AFTER_SECONDS)


def _safe_path(location: tuple[object, ...]) -> str:
    parts = []
    for part in location:
        if isinstance(part, int) and part >= 0:
            parts.append(str(part))
        elif isinstance(part, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]{0,79}", part):
            parts.append(part)
        else:
            parts.append("unknown")
    return ".".join(parts) or "payload"


def _validation_diagnostics(
    error: ValidationError,
) -> tuple[tuple[str, str, str], ...]:
    diagnostics: list[tuple[str, str, str]] = []

    for detail in error.errors(
        include_input=False,
        include_context=False,
        include_url=False,
    ):
        path = _safe_path(detail.get("loc", ()))

        error_type = detail.get("type", "validation_error")

        if not isinstance(error_type, str) or not re.fullmatch(
            r"[a-z0-9_]{1,80}",
            error_type,
        ):
            error_type = "validation_error"

        raw_message = detail.get("msg", "Validation failed")
        message = _safe_log_value(raw_message, 160) or "Validation failed"

        diagnostics.append(
            (
                path,
                error_type,
                message,
            )
        )

    return tuple(diagnostics) or (
        (
            "payload",
            "validation_error",
            "Validation failed",
        ),
    )


def _log_attempt(
    *,
    config: UC3LLMConfig | None,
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
    retry_delay: float | None = None,
) -> None:
    provider = config.provider if config else "gemini"
    model = config.model if config else "unknown"
    log_method = LOGGER.info if category == "none" else LOGGER.warning
    log_method(
        "form_generation_attempt use_case_id=uc03 provider=%s effective_model=%s "
        "call_purpose=%s attempt_number=%d failure_category=%s exception_class=%s "
        "provider_http_status=%s provider_request_id=%s retry_after=%s "
        "retry_delay_ms=%s duration_ms=%.1f response_character_count=%d finish_reason=%s",
        _safe_log_value(provider),
        _safe_log_value(model),
        purpose,
        attempt,
        category,
        _safe_log_value(exception_class),
        provider_status,
        _safe_log_value(request_id),
        _safe_log_value(retry_after, 64),
        None if retry_delay is None else round(retry_delay * 1000),
        duration_seconds * 1000,
        response_character_count,
        _safe_log_value(finish_reason),
    )


def _log_failure(error: LLMFailure, *, config: UC3LLMConfig, purpose: str, attempt: int) -> None:
    if isinstance(error, (_FormNormalizationFailure, _FormPydanticValidationFailure)):
        diagnostics = (
            error.diagnostics
            if isinstance(error, _FormPydanticValidationFailure)
            else (("payload", "normalization_error", "Payload normalization failed"),)
        )
        for path, error_type, message in diagnostics:
            LOGGER.warning(
                "uc03_validation_error use_case_id=uc03 provider=gemini "
                "failure_category=%s attempt_number=%d call_purpose=%s "
                "validation_path=%s validation_type=%s validation_message=%s effective_model=%s "
                "response_character_count=%d finish_reason=%s",
                error.category,
                attempt,
                purpose,
                path,
                error_type,
                message,
                _safe_log_value(error.model),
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


def _normalization_text(value: object, *, optional: bool = False) -> object:
    if not isinstance(value, str):
        return value
    value = value.strip()
    return None if optional and not value else value


def _kebab_id(value: object) -> object:
    if not isinstance(value, str):
        return value
    normalized = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    if not normalized:
        raise _FormNormalizationError
    return normalized


def _object(value: object, keys: set[str]) -> dict:
    if not isinstance(value, dict):
        raise _FormNormalizationError
    return {key: value[key] for key in keys if key in value}


def _normalize_payload(payload: object) -> object:
    top = _object(payload, {"form_name", "form_description", "sections", "actions", "responsive_rules"})
    for key in ("form_name", "form_description"):
        value = top.get(key)
        if not isinstance(value, str) or not value.strip():
            raise _FormNormalizationError
        top[key] = value.strip()

    raw_sections = top.get("sections")
    if not isinstance(raw_sections, list):
        raise _FormNormalizationError
    sections = []
    for raw_section in raw_sections:
        section = _object(raw_section, {"id", "title", "description", "fields"})
        if "id" in section:
            section["id"] = _kebab_id(section["id"])
        for key in ("title", "description"):
            if key in section:
                section[key] = _normalization_text(section[key], optional=key == "description")

        raw_fields = section.get("fields")
        if isinstance(raw_fields, list):
            fields = []
            for raw_field in raw_fields:
                field = _object(
                    raw_field,
                    {"id", "type", "label", "placeholder", "help_text", "required", "options", "validation_rules", "conditional_rule"},
                )
                if "id" in field:
                    field["id"] = _kebab_id(field["id"])
                for key in ("type", "label"):
                    if key in field:
                        field[key] = _normalization_text(field[key])
                field_type = field.get("type")
                if isinstance(field_type, str):
                    field["type"] = FIELD_ALIASES.get(field_type.casefold(), field_type)
                for key in ("placeholder", "help_text"):
                    if key in field:
                        field[key] = _normalization_text(field[key], optional=True)

                options = field.get("options")
                if isinstance(options, list):
                    normalized_options: list[str] = []
                    seen_options: set[str] = set()

                    for option in options:
                        if not isinstance(option, str):
                            continue

                        option = option.strip()

                        if not option:
                            continue

                        normalized_option = option.casefold()

                        if normalized_option in seen_options:
                            continue

                        seen_options.add(normalized_option)
                        normalized_options.append(option)

                    field["options"] = normalized_options

                raw_rules = field.get("validation_rules")
                if isinstance(raw_rules, list):
                    rules = []
                    for raw_rule in raw_rules:
                        rule = _object(raw_rule, {"type", "value", "message"})
                        if "type" in rule:
                            rule["type"] = _normalization_text(rule["type"])
                            if isinstance(rule["type"], str):
                                rule["type"] = rule["type"].lower()
                        if "value" in rule:
                            rule["value"] = _normalization_text(rule["value"])
                        if "message" in rule:
                            rule["message"] = _normalization_text(rule["message"])
                        rules.append(rule)
                    field["validation_rules"] = rules

                conditional = field.get("conditional_rule")
                if isinstance(conditional, dict):
                    conditional = _object(conditional, {"depends_on", "operator", "value"})
                    if "depends_on" in conditional:
                        conditional["depends_on"] = _kebab_id(conditional["depends_on"])
                    if "operator" in conditional:
                        conditional["operator"] = _normalization_text(conditional["operator"])
                        if isinstance(conditional["operator"], str):
                            conditional["operator"] = conditional["operator"].lower()
                    if "value" in conditional:
                        conditional["value"] = _normalization_text(conditional["value"])
                    field["conditional_rule"] = conditional
                fields.append(field)
            section["fields"] = fields
        sections.append(section)
    top["sections"] = sections

    raw_actions = top.get("actions")
    if isinstance(raw_actions, list):
        actions = []
        for raw_action in raw_actions:
            action = _object(raw_action, {"id", "label", "variant"})
            if "id" in action:
                action["id"] = _kebab_id(action["id"])
            for key in ("label", "variant"):
                if key in action:
                    action[key] = _normalization_text(action[key])
            if isinstance(action.get("variant"), str):
                action["variant"] = action["variant"].lower()
            actions.append(action)
        top["actions"] = actions

    raw_rules = top.get("responsive_rules")
    if isinstance(raw_rules, list):
        responsive_rules = []
        for raw_rule in raw_rules:
            rule = _object(raw_rule, {"breakpoint", "behavior"})
            for key in ("breakpoint", "behavior"):
                if key in rule:
                    rule[key] = _normalization_text(rule[key])
            responsive_rules.append(rule)
        top["responsive_rules"] = responsive_rules

    return top


def _validate_dependency_cycles(form: FormResponse) -> None:
    dependencies = {
        field.id: field.conditional_rule.depends_on
        for section in form.sections
        for field in section.fields
        if field.conditional_rule is not None
    }
    for field_id in dependencies:
        path = set()
        current = field_id
        while current in dependencies:
            if current in path:
                raise _FormNormalizationError
            path.add(current)
            current = dependencies[current]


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


def _parse_and_validate(result: LLMCallResult) -> FormResponse:
    metadata = _failure_metadata(result)
    if not result.content.strip():
        raise LLMEmptyResponseError(exception_class="LLMEmptyResponseError", **metadata)
    try:
        payload = json.loads(result.content)
    except json.JSONDecodeError as error:
        raise LLMMalformedJSONError(exception_class=type(error).__name__, **metadata) from error
    try:
        normalized = _normalize_payload(payload)
    except _FormNormalizationError as error:
        raise _FormNormalizationFailure(exception_class=type(error).__name__, **metadata) from error
    try:
        form = FormResponse.model_validate(normalized)
        _validate_dependency_cycles(form)
        return form
    except ValidationError as error:
        raise _FormPydanticValidationFailure(
            exception_class=type(error).__name__,
            diagnostics=_validation_diagnostics(error),
            **metadata,
        ) from error
    except _FormNormalizationError as error:
        raise _FormNormalizationFailure(exception_class=type(error).__name__, **metadata) from error


def _repair_request(invalid_output: str) -> str:
    return (
        f"Required FormResponse shape: {REPAIR_CONTRACT}\n"
        f"Allowed field types: {FIELD_TYPES}.\n"
        f"Allowed validation types: {VALIDATION_TYPES}.\n"
        f"Allowed conditional operators: {CONDITIONAL_OPERATORS}.\n"
        f"Allowed action variants: {ACTION_VARIANTS}.\n"
        "IDs must be unique lowercase kebab case. "
        "Dependencies must reference another field and must not form cycles. "
        "File rules are only valid for FileUpload.\n"
        "Choice-field requirements:\n"
        "- Every Select and RadioGroup must contain 2 to 6 nonblank "
        "plain-string options.\n"
        "- Select and RadioGroup must never have options: [] or options: null.\n"
        "- Every option must be a plain string.\n"
        "- Options must never contain objects, numbers, booleans, lists, "
        "or null.\n"
        "- Remove blank and duplicate options while preserving useful order.\n"
        "- Fields that do not require choices must use options: [].\n"
        "- If meaningful choices cannot be represented, change the field to "
        "an appropriate non-choice field type instead of returning an empty "
        "Select or RadioGroup.\n"
        "Validation requirements:\n"
        "- Every field with required=true must contain a required validation "
        "rule.\n"
        "- Only FileUpload may use file_type or file_size validation.\n"
        "Conditional requirements:\n"
        "- Every depends_on value must reference another existing field ID.\n"
        "- A field must not depend on itself, and dependencies must not form "
        "cycles.\n"
        "Preserve all explicitly requested fields, validations, conditions, "
        "uploads, declarations, review steps, and actions.\n"
        "Inspect every choice field and correct empty or invalid options "
        "before returning JSON.\n"
        "Invalid response (truncated if necessary):\n"
        f"{invalid_output[:MAX_REPAIR_OUTPUT_CHARACTERS]}\n"
        "Return corrected JSON only."
    )

def _http_error(error: LLMFailure) -> HTTPException:
    if isinstance(error, LLMTimeoutError) or (
        isinstance(error, LLMTemporaryProviderError)
        and error.provider_status == 408
    ):
        status_code, detail = 504, "The AI response timed out."
    elif isinstance(error, (LLMRateLimitError, LLMConnectionError, LLMTemporaryProviderError)):
        status_code, detail = 503, "The AI service is temporarily unavailable."
    elif isinstance(error, LLMModelNotFoundError):
        status_code, detail = 502, "The requested AI model is unavailable."
    elif isinstance(error, LLMAuthenticationError):
        status_code, detail = 502, "The AI provider rejected the request."
    elif isinstance(error, LLMBadRequestError):
        status_code, detail = 502, "The AI provider rejected the generation request."
    elif isinstance(error, (LLMEmptyResponseError, LLMMalformedJSONError, LLMSchemaInvalidError)):
        status_code, detail = 502, "The AI returned an invalid result."
    elif isinstance(error, LLMUnexpectedProviderError):
        status_code, detail = 502, "The AI provider returned an unexpected response."
    else:
        status_code, detail = 502, "Form generation failed at the provider."
    return HTTPException(status_code=status_code, detail=detail)


class _ProviderCallBudget:
    def __init__(self, config: UC3LLMConfig, client: GeminiClient) -> None:
        self.config = config
        self.client = client
        self.calls = 0
        self.last_purpose = "generation"

    def call(self, system_prompt: str, content: str, *, purpose: str) -> LLMCallResult:
        if self.calls >= MAX_PROVIDER_CALLS:
            raise RuntimeError("Provider call budget exhausted")
        self.calls += 1
        self.last_purpose = purpose
        try:
            result = self.client.complete(
                system_prompt,
                content,
                max_output_tokens=self.config.max_output_tokens,
            )
        except LLMFailure as error:
            _log_failure(error, config=self.config, purpose=purpose, attempt=self.calls)
            if purpose == "generation" and error.retryable and self.calls < MAX_PROVIDER_CALLS:
                delay = _gemini_retry_delay(error.retry_after)
                LOGGER.info(
                    "uc03_retry_scheduled use_case_id=uc03 provider=gemini "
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


class FormService:
    @staticmethod
    def normalize_payload(payload: object) -> object:
        return _normalize_payload(payload)

    @staticmethod
    def generate(requirement: str) -> FormResponse:
        try:
            config = UC3LLMConfig.from_env()
            client = GeminiClient(config)
            budget = _ProviderCallBudget(config, client)
            result = budget.call(SYSTEM_PROMPT, requirement, purpose="generation")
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
            raise HTTPException(status_code=500, detail="Form generation is not configured.") from error
        except LLMFailure as error:
            raise _http_error(error) from error

        try:
            return _parse_and_validate(result)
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
            return _parse_and_validate(repaired)
        except LLMFailure as repair_error:
            _log_failure(
                repair_error,
                config=config,
                purpose=budget.last_purpose,
                attempt=budget.calls,
            )
            raise _http_error(repair_error) from repair_error