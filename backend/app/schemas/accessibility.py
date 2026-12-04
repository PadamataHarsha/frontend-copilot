import json
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


ContentType = Literal["screen", "form", "requirement"]
Severity = Literal["critical", "high", "medium", "low"]
Category = Literal[
    "structure",
    "forms",
    "labels",
    "keyboard",
    "focus",
    "contrast",
    "errors",
    "instructions",
    "responsive",
    "semantics",
    "status",
    "content",
]
ID_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
REVIEW_DISCLAIMER = (
    "AI-assisted review; not a WCAG conformance certification."
)


def _trim_string(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


class AccessibilityReviewRequest(BaseModel):
    content_type: ContentType
    content: Any

    @model_validator(mode="after")
    def validate_content(self) -> "AccessibilityReviewRequest":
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
            serialized_content = json.dumps(self.content, separators=(",", ":"))
        except (TypeError, ValueError) as error:
            raise ValueError("Content must be valid JSON.") from error

        if len(serialized_content) > 100_000:
            raise ValueError("Serialized content must not exceed 100,000 characters.")

        return self


class AccessibilityReviewSummary(BaseModel):
    critical: int = Field(ge=0, le=999, strict=True)
    high: int = Field(ge=0, le=999, strict=True)
    medium: int = Field(ge=0, le=999, strict=True)
    low: int = Field(ge=0, le=999, strict=True)


class AccessibilityFinding(BaseModel):
    id: str = Field(pattern=ID_PATTERN)
    severity: Severity
    category: Category
    criterion: str = Field(min_length=1, max_length=160)
    issue: str = Field(min_length=1, max_length=600)
    impact: str = Field(min_length=1, max_length=600)
    recommendation: str = Field(min_length=1, max_length=600)
    component_id: str | None = Field(default=None, pattern=ID_PATTERN)
    example_fix: str | None = Field(default=None, min_length=1, max_length=600)

    @field_validator(
        "id",
        "severity",
        "category",
        "criterion",
        "issue",
        "impact",
        "recommendation",
        "component_id",
        "example_fix",
        mode="before",
    )
    @classmethod
    def trim_strings(cls, value: object) -> object:
        return _trim_string(value)


class AccessibilityStrength(BaseModel):
    id: str = Field(pattern=ID_PATTERN)
    category: Category
    description: str = Field(min_length=1, max_length=400)

    @field_validator("id", "description", mode="before")
    @classmethod
    def trim_strings(cls, value: object) -> object:
        return _trim_string(value)


class AccessibilityReviewResponse(BaseModel):
    review_name: str = Field(min_length=1, max_length=150)
    review_disclaimer: str
    accessibility_score: int = Field(ge=0, le=100, strict=True)
    summary: AccessibilityReviewSummary
    findings: list[AccessibilityFinding] = Field(max_length=50)
    strengths: list[AccessibilityStrength] = Field(max_length=20)
    reviewed_standards: list[str] = Field(min_length=1, max_length=5)

    @field_validator(
        "review_name",
        "review_disclaimer",
        mode="before",
    )
    @classmethod
    def trim_strings(cls, value: object) -> object:
        return _trim_string(value)

    @field_validator("reviewed_standards", mode="before")
    @classmethod
    def trim_standards(cls, values: object) -> object:
        if isinstance(values, list):
            return [_trim_string(value) for value in values]
        return values

    @field_validator("review_disclaimer")
    @classmethod
    def validate_disclaimer(cls, value: str) -> str:
        if value != REVIEW_DISCLAIMER:
            raise ValueError("Review disclaimer must use the required wording.")
        return value

    @model_validator(mode="after")
    def validate_review_consistency(self) -> "AccessibilityReviewResponse":
        finding_ids = [finding.id for finding in self.findings]
        if len(finding_ids) != len(set(finding_ids)):
            raise ValueError("Finding IDs must be unique.")

        strength_ids = [strength.id for strength in self.strengths]
        if len(strength_ids) != len(set(strength_ids)):
            raise ValueError("Strength IDs must be unique.")

        if set(finding_ids) & set(strength_ids):
            raise ValueError("Finding and strength IDs must not overlap.")

        standards = self.reviewed_standards
        if any(not standard.strip() for standard in standards):
            raise ValueError("Reviewed standards must not contain blank strings.")
        if len(standards) != len(set(standards)):
            raise ValueError("Reviewed standards must be unique.")

        severity_counts = {
            severity: sum(finding.severity == severity for finding in self.findings)
            for severity in ("critical", "high", "medium", "low")
        }
        actual_counts = self.summary.model_dump()
        if actual_counts != severity_counts:
            raise ValueError("Summary counts must match finding severities.")

        return self