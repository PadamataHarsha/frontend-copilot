import json
import logging
import random
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, ValidationError

from app.clients.gemini_client import GeminiClient
from app.clients.llm_client import (
    LLMAuthenticationError,
    LLMBadRequestError,
    LLMCallResult,
    LLMConnectionError,
    LLMEmptyResponseError,
    LLMFailure,
    LLMModelNotFoundError,
    LLMMalformedJSONError,
    LLMRateLimitError,
    LLMSchemaInvalidError,
    LLMTemporaryProviderError,
    LLMTimeoutError,
    LLMUnexpectedProviderError,
)
from app.core.config import LLMConfigurationError, UC13LLMConfig
from app.prompts.ui_test_prompt import UI_TEST_GENERATION_PROMPT
from app.schemas.ui_test import (
    GENERATION_DISCLAIMER,
    ID_PATTERN,
    TestFocus,
    UITestCase,
    UITestSuiteRequest,
    UITestSuiteResponse,
    UITestSuiteSummary,
    _trim_natural_language,
)


LOGGER = logging.getLogger(__name__)
MAX_PROVIDER_CALLS = 2
MAX_REPAIR_OUTPUT_CHARACTERS = 4_000
MAX_RETRY_AFTER_SECONDS = 5.0
RETRY_BASE_SECONDS = 1.0
_CATEGORIES = (
    "positive",
    "negative",
    "boundary",
    "validation",
    "conditional",
    "accessibility",
    "responsive",
    "file-upload",
    "keyboard",
    "status",
)
_PRIORITIES = ("critical", "high", "medium", "low")
_CASE_KEYS = {
    "id",
    "title",
    "description",
    "category",
    "priority",
    "level",
    "source_ids",
    "preconditions",
    "test_data",
    "steps",
    "expected_results",
    "tags",
}
_TEST_DATA_KEYS = {"name", "value", "description"}
_SUITE_KEYS = {
    "suite_name",
    "suite_description",
    "source_type",
    "summary",
    "test_cases",
    "coverage_notes",
    "generation_disclaimer",
}
_SUMMARY_KEYS = {
    "total",
    "critical_priority",
    "high_priority",
    "medium_priority",
    "low_priority",
    "positive",
    "negative",
    "boundary",
    "validation",
    "conditional",
    "accessibility",
    "responsive",
    "file_upload",
    "keyboard",
    "status",
}
_CATEGORY_ALIASES = {
    "functional": "positive",
    "file_upload": "file-upload",
    "a11y": "accessibility",
    "mobile": "responsive",
}
_PRIORITY_ALIASES = {
    "urgent": "critical",
    "major": "high",
    "normal": "medium",
    "minor": "low",
}
_LEVEL_ALIASES = {
    "e2e": "end-to-end",
    "end_to_end": "end-to-end",
    "integration-test": "integration",
    "component-test": "component",
}
_FOCUS_CATEGORIES = {
    "functional": "positive",
    "validation": "validation",
    "negative": "negative",
    "boundary": "boundary",
    "conditional": "conditional",
    "accessibility": "accessibility",
    "responsive": "responsive",
    "file-upload": "file-upload",
    "keyboard": "keyboard",
    "status": "status",
}
_FOCUS_TAGS = {
    focus: focus
    for focus in (
        "functional",
        "validation",
        "negative",
        "boundary",
        "conditional",
        "accessibility",
        "responsive",
        "file-upload",
        "keyboard",
        "status",
    )
}
_ABSOLUTE_COVERAGE_PATTERN = re.compile(
    r"\ball\s+(?:requested\s+)?(?:focus\s+)?(?:areas?|requirements?)"
    r"\s+(?:(?:are|have been|were)\s+)?(?:fully\s+)?covered\b|"
    r"\b(?:complete|full)\s+coverage\b"
    r"(?:\s+(?:was|has been|is))?\s+(?:fully\s+)?(?:achieved|covered)\b",
    re.IGNORECASE,
)


class _CandidateTestCase(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: object = None
    title: object = None
    description: object = None
    category: object = None
    priority: object = None
    level: object = None
    source_ids: object = None
    preconditions: object = None
    test_data: object = None
    steps: object = None
    expected_results: object = None
    tags: object = None


class _CandidateSuite(BaseModel):
    model_config = ConfigDict(extra="ignore")

    suite_name: object = None
    suite_description: object = None
    source_type: object = None
    summary: object = None
    test_cases: list[_CandidateTestCase]
    coverage_notes: object = None
    generation_disclaimer: object = None


class _CandidateSafetyError(ValueError):
    def __init__(self, path: str) -> None:
        super().__init__("Executable content is not allowed.")
        self.path = path


def _sanitize_candidate_text(value: object, path: str) -> object:
    if not isinstance(value, str):
        return value
    try:
        return _trim_natural_language(value, allow_blank=True)
    except ValueError as error:
        raise _CandidateSafetyError(path) from error


def _sanitize_candidate_field(value: object, path: str) -> object:
    if isinstance(value, list):
        return [
            _sanitize_candidate_text(item, f"{path}.{index}")
            for index, item in enumerate(value)
        ]
    return _sanitize_candidate_text(value, path)


def _sanitize_candidate_payload(payload: dict) -> None:
    for field in ("suite_name", "suite_description"):
        if field in payload:
            payload[field] = _sanitize_candidate_text(payload[field], field)
    if "coverage_notes" in payload:
        payload["coverage_notes"] = _sanitize_candidate_field(
            payload["coverage_notes"],
            "coverage_notes",
        )

    cases = payload.get("test_cases")
    if not isinstance(cases, list):
        return
    for case_index, case in enumerate(cases):
        if not isinstance(case, dict):
            continue
        for field in ("title", "description"):
            if field in case:
                case[field] = _sanitize_candidate_text(
                    case[field],
                    f"test_cases.{case_index}.{field}",
                )
        for field in (
            "preconditions",
            "steps",
            "expected_results",
        ):
            if field in case:
                case[field] = _sanitize_candidate_field(
                    case[field],
                    f"test_cases.{case_index}.{field}",
                )
        test_data = case.get("test_data")
        if isinstance(test_data, list):
            for data_index, item in enumerate(test_data):
                if not isinstance(item, dict):
                    continue
                for field in ("name", "description"):
                    if field in item:
                        item[field] = _sanitize_candidate_text(
                            item[field],
                            f"test_cases.{case_index}.test_data.{data_index}.{field}",
                        )


_REPAIR_SYSTEM_PROMPT = (
    "Repair the supplied UC13 UI test suite to match the required contract. "
    "Preserve valid test coverage. Each test case must contain 1 to 30 unique "
    "nonblank user-action steps and 1 to 20 unique nonblank observable expected "
    "results. Steps must not contain executable code, scripts, shell commands, "
    "SQL, selectors, or test-runner syntax. Never claim that tests were executed, "
    "passed, failed, succeeded, or completed. Return corrected JSON only."
)
_REPAIR_CONTRACT = (
    '{"suite_name":"string","suite_description":"string",'
    '"source_type":"requirement|screen|form","summary":{'
    '"total":1,"critical_priority":0,"high_priority":1,'
    '"medium_priority":0,"low_priority":0,"positive":1,"negative":0,'
    '"boundary":0,"validation":0,"conditional":0,"accessibility":0,'
    '"responsive":0,"file_upload":0,"keyboard":0,"status":0},'
    '"test_cases":[{"id":"tc-001","title":"string","description":"string",'
    '"category":"positive","priority":"high","level":"integration",'
    '"source_ids":[],"preconditions":[],"test_data":[{"name":"string",'
    '"value":"string","description":"string"}],"steps":["string"],'
    '"expected_results":["string"],"tags":["positive"]}],'
    '"coverage_notes":["string"],"generation_disclaimer":"'
    + GENERATION_DISCLAIMER
    + '"}'
)


class _UC13NormalizationError(Exception):
    pass


def _safe_value(value: object, maximum: int = 120) -> str | None:
    if not isinstance(value, str):
        return None
    if re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", value) is None:
        return None
    return value[:maximum]


def _safe_retry_after(value: str | None) -> str | None:
    if value is None:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return value
    try:
        retry_time = parsedate_to_datetime(value)
        if retry_time.tzinfo is None:
            retry_time = retry_time.replace(tzinfo=timezone.utc)
        return retry_time.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    except (TypeError, ValueError, OverflowError):
        return None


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

def _safe_validation_message(
    error_type: str,
) -> str:
    messages = {
        "missing": "Required response field is missing.",
        "literal_error": "Response value is not one of the allowed options.",
        "string_pattern_mismatch": (
            "Response value does not match the required format."
        ),
        "too_short": "Response list or string is shorter than allowed.",
        "too_long": "Response list or string exceeds the allowed maximum.",
        "list_type": "Response value must be a list.",
        "string_type": "Response value must be a string.",
        "dict_type": "Response value must be an object.",
        "value_error": (
            "Response value violates a UI test safety, uniqueness, "
            "or execution-claim rule."
        ),
    }

    return messages.get(
        error_type,
        "Response value failed schema validation.",
    )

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
        if (
            not isinstance(error_type, str)
            or re.fullmatch(r"[a-z0-9_]{1,80}", error_type) is None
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


def _log_attempt(
    *,
    config: UC13LLMConfig | None,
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
        "ui_test_generation_attempt use_case_id=uc13 provider=%s "
        "effective_model=%s call_purpose=%s attempt_number=%d "
        "failure_category=%s exception_class=%s provider_http_status=%s "
        "provider_request_id=%s retry_after=%s retry_delay_ms=%s "
        "duration_ms=%.1f response_character_count=%d finish_reason=%s",
        _safe_value(provider),
        _safe_value(model),
        purpose,
        attempt,
        category,
        _safe_value(exception_class),
        provider_status,
        _safe_value(request_id),
        _safe_retry_after(retry_after),
        None if retry_delay is None else round(retry_delay * 1000),
        duration_seconds * 1000,
        response_character_count,
        _safe_value(finish_reason),
    )


def _log_failure(
    error: LLMFailure,
    *,
    config: UC13LLMConfig,
    purpose: str,
    attempt: int,
) -> None:
    if isinstance(error, _UC13ValidationFailure):
        for path, error_type, message in error.diagnostics:
            LOGGER.warning(
                "uc13_validation_error use_case_id=uc13 provider=gemini "
                "failure_category=%s attempt_number=%d call_purpose=%s "
                "validation_path=%s validation_type=%s validation_message=%s "
                "effective_model=%s response_character_count=%d finish_reason=%s",
                error.category,
                attempt,
                purpose,
                path,
                error_type,
                message,
                _safe_value(config.model),
                error.response_character_count,
                _safe_value(error.finish_reason),
            )
        return
    if isinstance(error, _UC13NormalizationFailure):
        LOGGER.warning(
            "uc13_validation_error use_case_id=uc13 provider=gemini "
            "failure_category=%s attempt_number=%d call_purpose=%s "
            "validation_path=payload validation_type=normalization_error "
            "validation_message=Payload normalization failed effective_model=%s "
            "response_character_count=%d finish_reason=%s",
            error.category,
            attempt,
            purpose,
            _safe_value(config.model),
            error.response_character_count,
            _safe_value(error.finish_reason),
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


class _UC13ValidationFailure(LLMSchemaInvalidError):
    def __init__(
        self,
        *,

        diagnostics: tuple[tuple[str, str, str], ...],
        **metadata: object,
    ) -> None:
        super().__init__(**metadata)
        self.diagnostics = diagnostics


class _UC13NormalizationFailure(LLMSchemaInvalidError):
    pass


def _metadata(result: LLMCallResult) -> dict:
    return {
        "model": result.model,
        "duration_seconds": result.duration_seconds,
        "provider_status": result.provider_status,
        "request_id": result.request_id,
        "retry_after": result.retry_after,
        "response_character_count": result.response_character_count,
        "finish_reason": result.finish_reason,
    }


def _kebab(value: object) -> object:
    if not isinstance(value, str):
        return value
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")


def _trim_list(
    value: object,
    *,
    kebab: bool = False,
    unique: bool = False,
) -> object:
    if not isinstance(value, list):
        return value
    output = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            output.append(item)
            continue
        normalized = item.strip()
        if not normalized:
            continue
        if kebab:
            normalized = _kebab(normalized)
        if unique:
            key = normalized.casefold()
            if key in seen:
                continue
            seen.add(key)
        output.append(normalized)
    return output


def _contract_object(value: object, keys: set[str]) -> object:
    if not isinstance(value, dict):
        return value
    return {key: item for key, item in value.items() if key in keys}


def _submitted_source_ids(request: UITestSuiteRequest) -> set[str]:
    content = request.content
    if not isinstance(content, dict):
        return set()
    source_ids: set[str] = set()

    def add_items(items: object, id_key: str = "id") -> None:
        if not isinstance(items, list):
            return
        for item in items:
            if isinstance(item, dict) and isinstance(item.get(id_key), str):
                normalized = _kebab(item[id_key])
                if isinstance(normalized, str) and re.fullmatch(ID_PATTERN, normalized):
                    source_ids.add(normalized)

    if request.content_type == "screen":
        sections = content.get("sections")
        if isinstance(sections, list):
            for section in sections:
                if isinstance(section, dict):
                    add_items(section.get("components"))
        add_items(content.get("actions"))
    elif request.content_type == "form":
        sections = content.get("sections")
        if isinstance(sections, list):
            for section in sections:
                if isinstance(section, dict):
                    add_items(section.get("fields"))
        add_items(content.get("actions"))
    return source_ids


def _normalize_case(
    value: object,
    *,
    request: UITestSuiteRequest,
    submitted_ids: set[str],
) -> object:
    if not isinstance(value, dict):
        return value
    case = _contract_object(value, _CASE_KEYS)
    assert isinstance(case, dict)

    for key in ("id",):
        if key in case:
            case[key] = _kebab(case[key])
    for key in ("title", "description"):
        if isinstance(case.get(key), str):
            case[key] = case[key].strip()

    for key, aliases in (
        ("category", _CATEGORY_ALIASES),
        ("priority", _PRIORITY_ALIASES),
        ("level", _LEVEL_ALIASES),
    ):
        if isinstance(case.get(key), str):
            normalized = case[key].strip().lower()
            case[key] = aliases.get(normalized, normalized)

    sources = case.get("source_ids")
    if request.content_type == "requirement":
        case["source_ids"] = []
    elif isinstance(sources, list):
        normalized_sources = _trim_list(sources, kebab=True, unique=True)
        case["source_ids"] = [
            source_id
            for source_id in normalized_sources
            if isinstance(source_id, str) and source_id in submitted_ids
        ]

    for key in ("preconditions", "steps", "expected_results"):
        if key in case:
            case[key] = _trim_list(
                case[key],
                unique=(key == "preconditions"),
            )
    if "tags" in case:
        case["tags"] = _trim_list(case["tags"], kebab=True, unique=True)

    if request.content_type == "requirement":
        case["test_data"] = []
        return case

    test_data = case.get("test_data")
    if isinstance(test_data, list):
        normalized_data = []
        for item in test_data:
            if not isinstance(item, dict):
                normalized_data.append(item)
                continue
            data_item = _contract_object(item, _TEST_DATA_KEYS)
            assert isinstance(data_item, dict)
            if "name" in data_item:
                data_item["name"] = _kebab(data_item["name"])
            for key in ("value", "description"):
                if isinstance(data_item.get(key), str):
                    data_item[key] = data_item[key].strip()
            normalized_data.append(data_item)
        case["test_data"] = normalized_data
    return case


def _normalize_payload(
    payload: object,
    request: UITestSuiteRequest,
) -> object:
    if not isinstance(payload, dict):
        raise _UC13NormalizationError
    normalized = _contract_object(payload, _SUITE_KEYS)
    assert isinstance(normalized, dict)
    if isinstance(normalized.get("suite_name"), str):
        normalized["suite_name"] = normalized["suite_name"].strip()
    if isinstance(normalized.get("suite_description"), str):
        normalized["suite_description"] = normalized["suite_description"].strip()
    if isinstance(normalized.get("source_type"), str):
        normalized["source_type"] = normalized["source_type"].strip().lower()
    normalized["source_type"] = request.content_type

    summary = _contract_object(normalized.get("summary"), _SUMMARY_KEYS)
    normalized["summary"] = summary

    cases = normalized.get("test_cases")
    if isinstance(cases, list):
        submitted_ids = _submitted_source_ids(request)
        normalized["test_cases"] = [
            _normalize_case(case, request=request, submitted_ids=submitted_ids)
            for case in cases
        ]

    if "coverage_notes" in normalized:
        normalized["coverage_notes"] = _trim_list(
            normalized["coverage_notes"],
            unique=True,
        )
    if isinstance(normalized.get("generation_disclaimer"), str):
        normalized["generation_disclaimer"] = normalized[
            "generation_disclaimer"
        ].strip()
    return normalized


def _build_summary(test_cases: list[UITestCase]) -> UITestSuiteSummary:
    return UITestSuiteSummary(
        total=len(test_cases),
        **{
            f"{priority}_priority": sum(case.priority == priority for case in test_cases)
            for priority in _PRIORITIES
        },
        **{
            category.replace("-", "_"): sum(
                case.category == category for case in test_cases
            )
            for category in _CATEGORIES
        },
    )


def _analyze_requested_focus(
    test_cases: list[UITestCase],
    requested_focus: list[TestFocus],
) -> tuple[list[TestFocus], list[TestFocus]]:
    covered_focus = [
        focus
        for focus in requested_focus
        if any(
            case.category == _FOCUS_CATEGORIES[focus]
            or focus in case.tags
            for case in test_cases
        )
    ]
    covered_set = set(covered_focus)
    missing_focus = [
        focus for focus in requested_focus if focus not in covered_set
    ]
    return covered_focus, missing_focus


def _correct_coverage_notes(
    coverage_notes: list[str],
    missing_focus: list[TestFocus],
) -> list[str]:
    notes: list[str] = []
    seen: set[str] = set()
    for note in coverage_notes:
        corrected = _ABSOLUTE_COVERAGE_PATTERN.sub("", note)
        corrected = re.sub(r"\s+", " ", corrected)
        corrected = re.sub(r"\s+([,.;!?])", r"\1", corrected)
        corrected = re.sub(r"^[\s,;:.!?-]+", "", corrected)
        corrected = re.sub(r"[\s,;:-]+$", "", corrected)
        if corrected.strip(".!?") and corrected.casefold() not in seen:
            notes.append(corrected)
            seen.add(corrected.casefold())

    if missing_focus:
        quality_note = (
            "Requested focus not represented by a dedicated case or tag: "
            + ", ".join(missing_focus)
            + "."
        )
    else:
        quality_note = (
            "All requested focus areas are represented by generated cases or tags."
        )

    if quality_note.casefold() not in seen:
        if len(notes) < 20:
            notes.append(quality_note)
        elif notes:
            notes[-1] = f"{notes[-1]} {quality_note}"
    return notes


def _finalize_quality(
    response: UITestSuiteResponse,
    request: UITestSuiteRequest,
) -> UITestSuiteResponse:
    try:
        _, missing_focus = _analyze_requested_focus(
            response.test_cases,
            request.test_focus,
        )
        response.coverage_notes = _correct_coverage_notes(
            response.coverage_notes,
            missing_focus,
        )

        if request.content_type in ("screen", "form"):
            total_case_count = len(response.test_cases)
            grounded_case_count = sum(
                bool(test_case.source_ids) for test_case in response.test_cases
            )
            source_id_coverage_ratio = (
                grounded_case_count / total_case_count if total_case_count else 0.0
            )
            LOGGER.info(
                "use_case_id=uc13 quality_metric=source_id_coverage "
                "content_type=%s total_case_count=%d grounded_case_count=%d "
                "source_id_coverage_ratio=%.6f",
                request.content_type,
                total_case_count,
                grounded_case_count,
                source_id_coverage_ratio,
            )

        case_count = len(response.test_cases)
        if case_count < 5:
            LOGGER.info(
                "use_case_id=uc13 quality_warning=low_case_count case_count=%d",
                case_count,
            )
    except Exception:
        LOGGER.warning("use_case_id=uc13 quality_analysis=skipped")
    return response


def _parse_and_validate(
    result: LLMCallResult,
    request: UITestSuiteRequest,
) -> UITestSuiteResponse:
    metadata = _metadata(result)
    if not result.content.strip():
        raise LLMEmptyResponseError(
            exception_class="LLMEmptyResponseError",
            **metadata,
        )
    try:
        payload = json.loads(result.content)
    except (json.JSONDecodeError, TypeError) as error:
        raise LLMMalformedJSONError(
            exception_class=type(error).__name__,
            **metadata,
        ) from error

    try:
        candidate = _CandidateSuite.model_validate(payload)
    except ValidationError as error:
        raise _UC13ValidationFailure(
            exception_class=type(error).__name__,
            diagnostics=_validation_diagnostics(error),
            **metadata,
        ) from error

    try:
        normalized = _normalize_payload(
            candidate.model_dump(mode="python", exclude_unset=True),
            request,
        )
    except _UC13NormalizationError as error:
        raise _UC13NormalizationFailure(
            exception_class=type(error).__name__,
            **metadata,
        ) from error

    try:
        if not isinstance(normalized, dict):
            raise _UC13NormalizationError
        raw_cases = normalized.get("test_cases")
        if not isinstance(raw_cases, list):
            raise _UC13NormalizationError
        try:
            _sanitize_candidate_payload(normalized)
        except _CandidateSafetyError as error:
            raise _UC13ValidationFailure(
                exception_class=type(error).__name__,
                diagnostics=((
                    error.path,
                    "value_error",
                    "Response value contains executable content.",
                ),),
                **metadata,
            ) from error
        validated_cases = []
        for index, raw_case in enumerate(raw_cases):
            try:
                validated_cases.append(UITestCase.model_validate(raw_case))
            except ValidationError as error:
                diagnostics = tuple(
                    (
                        f"test_cases.{index}.{path}",
                        error_type,
                        message,
                    )
                    for path, error_type, message in _validation_diagnostics(error)
                )
                raise _UC13ValidationFailure(
                    exception_class=type(error).__name__,
                    diagnostics=diagnostics,
                    **metadata,
                ) from error
        normalized["test_cases"] = [
            case.model_dump(mode="json") for case in validated_cases
        ]
        normalized["summary"] = _build_summary(validated_cases).model_dump(mode="json")
        return UITestSuiteResponse.model_validate(normalized)
    except _UC13NormalizationError as error:
        raise _UC13NormalizationFailure(
            exception_class=type(error).__name__,
            **metadata,
        ) from error
    except ValidationError as error:
        raise _UC13ValidationFailure(
            exception_class=type(error).__name__,
            diagnostics=_validation_diagnostics(error),
            **metadata,
        ) from error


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
            except (TypeError, ValueError, OverflowError):
                delay = RETRY_BASE_SECONDS
    else:
        delay = RETRY_BASE_SECONDS + random.uniform(0, 0.25)
    return min(max(delay, 0), MAX_RETRY_AFTER_SECONDS)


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
    elif isinstance(error, (LLMAuthenticationError, LLMBadRequestError)):
        status_code, detail = 502, "The AI provider rejected the request."
    elif isinstance(
        error,
        (
            LLMEmptyResponseError,
            LLMMalformedJSONError,
            LLMSchemaInvalidError,
        ),
    ):
        status_code, detail = 502, "The AI returned an invalid UI test suite."
    elif isinstance(error, LLMUnexpectedProviderError):
        status_code, detail = 502, "The AI provider returned an unexpected response."
    else:
        status_code, detail = 502, "UI test generation could not be completed."
    return HTTPException(status_code=status_code, detail=detail)


def _submitted_strings(request: UITestSuiteRequest) -> list[str]:
    strings: set[str] = set()

    def visit(value: object) -> None:
        if isinstance(value, str):
            if value:
                strings.add(value)
        elif isinstance(value, dict):
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(request.content)
    return sorted(strings, key=len, reverse=True)


def _repair_request(
    invalid_output: str,
    request: UITestSuiteRequest,
) -> str:
    submitted_values = _submitted_strings(request)
    submitted_value_set = set(submitted_values)
    redacted = invalid_output[:MAX_REPAIR_OUTPUT_CHARACTERS]

    for submitted_value in submitted_values:
        if len(submitted_value) >= 3:
            redacted = redacted.replace(
                submitted_value,
                "[submitted content]",
            )

    def redact_json_string(
        match: re.Match[str],
    ) -> str:
        token = match.group(0)

        try:
            value = json.loads(token)
        except json.JSONDecodeError:
            return token

        if isinstance(value, str) and value in submitted_value_set:
            return json.dumps("[submitted content]")

        return token

    redacted = re.sub(
        r'"(?:\\.|[^"\\])*"',
        redact_json_string,
        redacted,
    )

    serialized_content = json.dumps(
        request.content,
        separators=(",", ":"),
        ensure_ascii=False,
    )

    redacted = redacted.replace(
        serialized_content,
        "[submitted content]",
    )

    return (
        f"Required UITestSuiteResponse JSON shape: {_REPAIR_CONTRACT}\n"
        f"Allowed categories: {', '.join(_CATEGORIES)}.\n"
        f"Allowed priorities: {', '.join(_PRIORITIES)}.\n"
        "Allowed levels: unit, component, integration, end-to-end.\n"
        f'Use this exact disclaimer: "{GENERATION_DISCLAIMER}"\n'
        "Test-case IDs must be unique lowercase kebab case.\n"
        "Source-ID requirements:\n"
        "- Use only IDs present in the submitted structured content.\n"
        "- Requirement-based test cases must use source_ids: [].\n"
        "- Remove unknown source IDs instead of inventing replacements.\n"
        "Test-case list requirements:\n"
        "- steps must contain 1 to 30 unique nonblank plain strings.\n"
        "- expected_results must contain 1 to 20 unique nonblank plain strings.\n"
        "- preconditions may contain 0 to 15 unique nonblank plain strings.\n"
        "- tags must contain 1 to 15 unique lowercase-kebab-case strings.\n"
        "- Steps must describe user actions only.\n"
        "- Expected results must describe observable expected behavior.\n"
        "- Do not include executable code, scripts, shell commands, SQL, "
        "selectors, test-runner syntax, or automation commands.\n"
        "- Do not state or imply that a generated test was executed, passed, "
        "failed, succeeded, or completed.\n"
        "- Remove blank and duplicate list entries.\n"
        "Every test case requires at least one step, one expected result, "
        "and one tag.\n"
        "Preserve valid test cases and their original order. Do not invent "
        "tests, business data, credentials, or source IDs.\n"
        "Invalid response (truncated if necessary):\n"
        f"{redacted[:MAX_REPAIR_OUTPUT_CHARACTERS]}\n"
        "Return corrected JSON only."
    )


class _ProviderCallBudget:
    def __init__(self, config: UC13LLMConfig, client: GeminiClient) -> None:
        self.config = config
        self.client = client
        self.calls = 0
        self.last_purpose = "generation"

    def call(
        self,
        system_prompt: str,
        content: str,
        *,
        purpose: str,
    ) -> LLMCallResult:
        if self.calls >= MAX_PROVIDER_CALLS:
            raise RuntimeError("UC13 provider call budget exhausted")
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
            if (
                purpose == "generation"
                and error.retryable
                and not isinstance(error, LLMBadRequestError)
                and self.calls < MAX_PROVIDER_CALLS
            ):
                delay = _retry_delay(error.retry_after)
                LOGGER.info(
                    "uc13_retry_scheduled use_case_id=uc13 provider=gemini "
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


class UITestService:
    @staticmethod
    def normalize_payload(
        payload: object,
        request: UITestSuiteRequest,
    ) -> object:
        return _normalize_payload(payload, request)

    @staticmethod
    def generate(request: UITestSuiteRequest) -> UITestSuiteResponse:
        try:
            config = UC13LLMConfig.from_env()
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
                detail="UI test generation is not configured.",
            ) from error

        provider_payload = json.dumps(
            {
                "content_type": request.content_type,
                "content": request.content,
                "test_focus": request.test_focus,
            },
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        budget = _ProviderCallBudget(config, GeminiClient(config))
        try:
            result = budget.call(
                UI_TEST_GENERATION_PROMPT,
                provider_payload,
                purpose="generation",
            )
        except LLMFailure as error:
            raise _http_error(error) from error

        try:
            response = _parse_and_validate(result, request)
        except LLMFailure as error:
            _log_failure(
                error,
                config=config,
                purpose=budget.last_purpose,
                attempt=budget.calls,
            )
            if budget.calls >= MAX_PROVIDER_CALLS:
                raise _http_error(error) from error
        else:
            return _finalize_quality(response, request)

        try:
            repaired = budget.call(
                _REPAIR_SYSTEM_PROMPT,
                _repair_request(result.content, request),
                purpose="repair",
            )
            response = _parse_and_validate(repaired, request)
            return _finalize_quality(response, request)
        except LLMFailure as error:
            _log_failure(
                error,
                config=config,
                purpose=budget.last_purpose,
                attempt=budget.calls,
            )
            raise _http_error(error) from error
