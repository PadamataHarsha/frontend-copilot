import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


ContentType = Literal["requirement", "screen", "form"]
TestFocus = Literal[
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
]
TestCategory = Literal[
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
]
Priority = Literal["critical", "high", "medium", "low"]
TestLevel = Literal["unit", "component", "integration", "end-to-end"]

ID_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
GENERATION_DISCLAIMER = (
    "Generated test specifications require review before execution."
)
_EXECUTABLE_OR_SENSITIVE_PATTERN = re.compile(
    r"<\s*/?\s*[a-z][^>]*>|"
    r"javascript\s*:|data\s*:\s*text/html|"
    r"\b(?:eval|exec)\s*\(|"
    r"\b(?:sudo|curl|wget|powershell|cmd\.exe)\b|"
    r"\bAIza[0-9A-Za-z_-]{30,}\b|"
    r"^\s*(?:echo|cat|rm|mkdir|touch|chmod|bash|sh|zsh|python3?|node|npm|"
    r"powershell|cmd(?:\.exe)?)\s+|"
    r"\brm\s+-rf\b|"
    r"\b(?:update\s+\w+\s+set|delete\s+from|"
    r"drop\s+(?:table|database)|alter\s+table)\b|"
    r"\b(?:api[_ -]?key|password|secret|token|authorization|bearer)"
    r"\s*[:=]\s*\S+",
    re.IGNORECASE,
)
_SENSITIVE_VALUE_PATTERN = re.compile(
    r"\b\d{7,}\b|"
    r"\b(?!(?:[A-Z0-9._%+-]+@[A-Z0-9.-]+\.test)(?![A-Z0-9.-])\b)"
    r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|"
    r"(?<!\d)(?:\+?1[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)"
    r"\d{3}[\s.-]?\d{4}(?!\d)|"
    r"\b(?:bearer\s+)[A-Z0-9._~-]{12,}",
    re.IGNORECASE,
)
_EXECUTION_CLAIM_PATTERN = re.compile(
    r"\b(?:run|execute|automate|invoke)\s+(?:(?:the|a|an)\s+)?"
    r"(?:automated\s+)?(?:tests?|test\s+(?:script|suite|case|runner))\b|"
    r"\b(?:(?:the|all)\s+)?(?:generated\s+)?"
    r"(?:tests?|test\s+(?:script|suite|case)|suite)\s+"
    r"(?:(?:has|have|was|were)\s+)?(?:been\s+)?"
    r"(?:run|ran|executed|passed|failed|succeeded|completed)\b",
    re.IGNORECASE,
)
_UNSAFE_NATURAL_LANGUAGE_PATTERN = re.compile(
    r"<\s*script\b[^>]*>|</\s*script\s*>|"
    r"javascript\s*:|data\s*:\s*text/html|"
    r"\b(?:eval|exec)\s*\(|"
    r"(?:^|[\n;&|]\s*)(?:sudo\s+)?(?:curl|wget|powershell|cmd\.exe|"
    r"echo|cat|rm|mkdir|touch|chmod|bash|sh|zsh|python3?|node|npm)\s+|"
    r"\brm\s+-rf\b|"
    r"\b(?:insert\s+into|update\s+\w+\s+set|delete\s+from|"
    r"drop\s+(?:table|database)|truncate\s+table|alter\s+table)\b|"
    r"(?:^|[\n;&|]\s*)(?:pytest|jest|vitest|mocha)\b|"
    r"\b(?:npx\s+playwright\s+test|playwright\s+test|"
    r"cypress\s+run|npm\s+test|python\s+-m\s+(?:pytest|unittest))\b|"
    r"\b(?:describe|it|test|expect)\s*\(",
    re.IGNORECASE,
)
_SQL_SELECT_PATTERN = re.compile(
    r"\bselect\s+.+\s+from\b",
    re.IGNORECASE,
)
_UI_DROPDOWN_SELECTION_PATTERN = re.compile(
    r"^\s*select\s+(?:(?:a|an|the|valid|your)\s+)?"
    r"[\w-]+(?:\s+[\w-]+)*\s+from\s+"
    r"(?:the\s+)?[\w-]+(?:\s+[\w-]+)*\s+dropdown\.?\s*$",
    re.IGNORECASE,
)


def _trim_nonblank(value: object) -> object:
    if isinstance(value, str):
        value = value.strip()
        if not value:
            raise ValueError("Text must not be blank.")
        if (
            _EXECUTABLE_OR_SENSITIVE_PATTERN.search(value)
            or (
                _SQL_SELECT_PATTERN.search(value)
                and not _UI_DROPDOWN_SELECTION_PATTERN.search(value)
            )
        ):
            raise ValueError("Executable or sensitive content is not allowed.")
        if _EXECUTION_CLAIM_PATTERN.search(value):
            raise ValueError("A test specification cannot claim execution.")
    return value


def _trim_natural_language(
    value: object,
    *,
    allow_blank: bool = False,
) -> object:
    if isinstance(value, str):
        value = value.strip()
        if not value and not allow_blank:
            raise ValueError("Text must not be blank.")
        if _UNSAFE_NATURAL_LANGUAGE_PATTERN.search(value):
            raise ValueError("Executable content is not allowed.")
    return value


def _normalize_string_list(
    value: object,
    *,
    maximum: int,
    remove_blanks: bool = False,
    unique: bool = False,
) -> object:
    if not isinstance(value, list):
        return value
    if len(value) > maximum:
        raise ValueError(f"List must contain no more than {maximum} items.")

    normalized: list[object] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            normalized.append(item)
            continue
        item = item.strip()
        if not item and remove_blanks:
            continue
        if unique and item:
            key = item.casefold()
            if key in seen:
                continue
            seen.add(key)
        normalized.append(item)
    return normalized


class UITestSuiteRequest(BaseModel):
    content_type: ContentType
    content: object
    test_focus: list[TestFocus] = Field(default_factory=list, max_length=10)

    @field_validator("test_focus", mode="before")
    @classmethod
    def normalize_test_focus(cls, value: object) -> object:
        return _normalize_string_list(
            value,
            maximum=10,
            remove_blanks=False,
            unique=True,
        )

    @model_validator(mode="after")
    def validate_content(self) -> "UITestSuiteRequest":
        if self.content_type == "requirement":
            if not isinstance(self.content, str):
                raise ValueError("Requirement content must be a string.")
            self.content = self.content.strip()
            if not 10 <= len(self.content) <= 10_000:
                raise ValueError(
                    "Requirement content must contain 10 to 10,000 characters."
                )
            return self

        if not isinstance(self.content, dict) or not self.content:
            raise ValueError(
                "Screen and form content must be a nonempty JSON object."
            )
        try:
            serialized_content = json.dumps(
                self.content,
                separators=(",", ":"),
                allow_nan=False,
            )
        except (TypeError, ValueError) as error:
            raise ValueError("Content must be valid JSON.") from error
        if len(serialized_content) > 100_000:
            raise ValueError(
                "Serialized content must not exceed 100,000 characters."
            )
        return self


class UITestSuiteSummary(BaseModel):
    total: int = Field(ge=0, le=999, strict=True)
    critical_priority: int = Field(ge=0, le=999, strict=True)
    high_priority: int = Field(ge=0, le=999, strict=True)
    medium_priority: int = Field(ge=0, le=999, strict=True)
    low_priority: int = Field(ge=0, le=999, strict=True)
    positive: int = Field(ge=0, le=999, strict=True)
    negative: int = Field(ge=0, le=999, strict=True)
    boundary: int = Field(ge=0, le=999, strict=True)
    validation: int = Field(ge=0, le=999, strict=True)
    conditional: int = Field(ge=0, le=999, strict=True)
    accessibility: int = Field(ge=0, le=999, strict=True)
    responsive: int = Field(ge=0, le=999, strict=True)
    file_upload: int = Field(ge=0, le=999, strict=True)
    keyboard: int = Field(ge=0, le=999, strict=True)
    status: int = Field(ge=0, le=999, strict=True)

    @model_validator(mode="after")
    def validate_counts(self) -> "UITestSuiteSummary":
        if sum(
            (
                self.critical_priority,
                self.high_priority,
                self.medium_priority,
                self.low_priority,
            )
        ) != self.total:
            raise ValueError("Priority counts must sum to total.")
        if sum(
            (
                self.positive,
                self.negative,
                self.boundary,
                self.validation,
                self.conditional,
                self.accessibility,
                self.responsive,
                self.file_upload,
                self.keyboard,
                self.status,
            )
        ) != self.total:
            raise ValueError("Category counts must sum to total.")
        return self


class UITestDataItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=500)
    description: str = Field(min_length=1, max_length=300)

    @field_validator("name", "description", mode="before")
    @classmethod
    def validate_natural_text(cls, value: object) -> object:
        return _trim_natural_language(value)

    @field_validator("value", mode="before")
    @classmethod
    def validate_value(cls, value: object) -> object:
        value = _trim_nonblank(value)
        if isinstance(value, str) and _SENSITIVE_VALUE_PATTERN.search(value):
            raise ValueError("Sensitive test data is not allowed.")
        return value


class UITestCase(BaseModel):
    id: str = Field(pattern=ID_PATTERN)
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=500)
    category: TestCategory
    priority: Priority
    level: TestLevel
    source_ids: list[str] = Field(default_factory=list, max_length=20)
    preconditions: list[str] = Field(default_factory=list, max_length=15)
    test_data: list[UITestDataItem] = Field(default_factory=list, max_length=20)
    steps: list[str] = Field(min_length=1, max_length=30)
    expected_results: list[str] = Field(min_length=1, max_length=20)
    tags: list[str] = Field(min_length=1, max_length=15)

    @field_validator(
        "id",
        mode="before",
    )
    @classmethod
    def validate_text_fields(cls, value: object) -> object:
        return _trim_nonblank(value)

    @field_validator("title", "description", mode="before")
    @classmethod
    def validate_test_design_text(cls, value: object) -> object:
        return _trim_natural_language(value)

    @field_validator("source_ids", mode="before")
    @classmethod
    def normalize_source_ids(cls, value: object) -> object:
        return _normalize_string_list(
            value,
            maximum=20,
            remove_blanks=False,
            unique=True,
        )

    @field_validator("preconditions", mode="before")
    @classmethod
    def normalize_preconditions(cls, value: object) -> object:
        return _normalize_string_list(
            value,
            maximum=15,
            remove_blanks=True,
            unique=True,
        )

    @field_validator("steps", mode="before")
    @classmethod
    def normalize_steps(cls, value: object) -> object:
        return _normalize_string_list(
            value,
            maximum=30,
            remove_blanks=False,
        )

    @field_validator("expected_results", mode="before")
    @classmethod
    def normalize_expected_results(cls, value: object) -> object:
        return _normalize_string_list(
            value,
            maximum=20,
            remove_blanks=False,
        )

    @field_validator("tags", mode="before")
    @classmethod
    def normalize_tags(cls, value: object) -> object:
        return _normalize_string_list(
            value,
            maximum=15,
            remove_blanks=False,
            unique=True,
        )

    @field_validator("source_ids")
    @classmethod
    def validate_source_ids(cls, values: list[str]) -> list[str]:
        if any(not re.fullmatch(ID_PATTERN, value) for value in values):
            raise ValueError("Source IDs must use lowercase kebab case.")
        return values

    @field_validator("tags")
    @classmethod
    def validate_tags(cls, values: list[str]) -> list[str]:
        if any(not re.fullmatch(ID_PATTERN, value) for value in values):
            raise ValueError("Tags must use lowercase kebab case.")
        return values

    @field_validator("preconditions", "steps")
    @classmethod
    def validate_list_text(cls, values: list[str]) -> list[str]:
        for value in values:
            _trim_natural_language(value)
        return values

    @field_validator("expected_results")
    @classmethod
    def validate_expected_result_text(cls, values: list[str]) -> list[str]:
        for value in values:
            _trim_natural_language(value)
        return values


class UITestSuiteResponse(BaseModel):
    suite_name: str = Field(min_length=1, max_length=160)
    suite_description: str = Field(min_length=1, max_length=500)
    source_type: ContentType
    summary: UITestSuiteSummary
    test_cases: list[UITestCase] = Field(min_length=1, max_length=50)
    coverage_notes: list[str] = Field(min_length=1, max_length=20)
    generation_disclaimer: Literal[
        "Generated test specifications require review before execution."
    ]

    @field_validator("suite_name", "suite_description", mode="before")
    @classmethod
    def validate_text_fields(cls, value: object) -> object:
        return _trim_natural_language(value)

    @field_validator("coverage_notes", mode="before")
    @classmethod
    def normalize_coverage_notes(cls, value: object) -> object:
        return _normalize_string_list(
            value,
            maximum=20,
            remove_blanks=False,
            unique=True,
        )

    @field_validator("coverage_notes")
    @classmethod
    def validate_coverage_note_text(cls, values: list[str]) -> list[str]:
        for value in values:
            _trim_natural_language(value)
        return values

    @model_validator(mode="after")
    def validate_suite_consistency(self) -> "UITestSuiteResponse":
        case_ids = [test_case.id for test_case in self.test_cases]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("Test-case IDs must be unique.")

        if self.summary.total != len(self.test_cases):
            raise ValueError("Summary total must match test cases.")

        priority_counts = {
            "critical_priority": sum(case.priority == "critical" for case in self.test_cases),
            "high_priority": sum(case.priority == "high" for case in self.test_cases),
            "medium_priority": sum(case.priority == "medium" for case in self.test_cases),
            "low_priority": sum(case.priority == "low" for case in self.test_cases),
        }
        category_counts = {
            category.replace("-", "_"): sum(
                case.category == category for case in self.test_cases
            )
            for category in (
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
        }
        summary = self.summary.model_dump()
        for key, count in (priority_counts | category_counts).items():
            if summary[key] != count:
                raise ValueError(f"Summary {key} count must match test cases.")
        return self
