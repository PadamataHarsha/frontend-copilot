from app.schemas.accessibility import (
    REVIEW_DISCLAIMER,
    AccessibilityReviewRequest,
    AccessibilityReviewResponse,
)


class AccessibilityService:
    @staticmethod
    def review(
        request: AccessibilityReviewRequest,
    ) -> AccessibilityReviewResponse:
        return AccessibilityReviewResponse(
            review_name="Customer Deposit Accessibility Review",
            review_disclaimer=REVIEW_DISCLAIMER,
            accessibility_score=74,
            summary={"critical": 0, "high": 2, "medium": 3, "low": 1},
            findings=[
                {
                    "id": "a11y-001",
                    "severity": "high",
                    "category": "instructions",
                    "criterion": "WCAG 2.2 - 3.3.2 Labels or Instructions",
                    "component_id": "account-number",
                    "issue": "The expected account-number format is unclear.",
                    "impact": "Users may not know which account-number format to enter.",
                    "recommendation": (
                        "Add visible, programmatically associated format guidance."
                    ),
                },
                {
                    "id": "a11y-002",
                    "severity": "high",
                    "category": "errors",
                    "criterion": "WCAG 2.2 - 3.3.3 Error Suggestion",
                    "component_id": "deposit-amount",
                    "issue": "A minimum-amount failure lacks a corrective suggestion.",
                    "impact": "Users may not know how to correct an invalid amount.",
                    "recommendation": "State the minimum valid amount.",
                },
                {
                    "id": "a11y-003",
                    "severity": "medium",
                    "category": "status",
                    "criterion": "WCAG 2.2 - 4.1.3 Status Messages",
                    "component_id": "submit-deposit",
                    "issue": (
                        "The submission result is not specified as an announced status."
                    ),
                    "impact": "Assistive technology users may miss the submission result.",
                    "recommendation": "Provide an aria-live status region.",
                },
                {
                    "id": "a11y-004",
                    "severity": "medium",
                    "category": "focus",
                    "criterion": "WCAG 2.2 - 2.4.7 Focus Visible",
                    "component_id": "cancel",
                    "issue": "Visible focus styling is not explicitly specified.",
                    "impact": "Keyboard users may lose track of the focused control.",
                    "recommendation": "Add a high-contrast :focus-visible style.",
                },
                {
                    "id": "a11y-005",
                    "severity": "medium",
                    "category": "responsive",
                    "criterion": "WCAG 2.2 - 1.4.10 Reflow",
                    "issue": "Reflow at 320 CSS pixels is not explicitly verified.",
                    "impact": "Users may need horizontal scrolling at narrow viewports.",
                    "recommendation": (
                        "Verify one-dimensional reflow without horizontal scrolling."
                    ),
                },
                {
                    "id": "a11y-006",
                    "severity": "low",
                    "category": "content",
                    "criterion": "WCAG 2.2 - 3.3.2 Labels or Instructions",
                    "component_id": "reference-note",
                    "issue": (
                        "The placeholder combines notes and reference-code concepts."
                    ),
                    "impact": "Users may be unsure what information belongs in the field.",
                    "recommendation": (
                        "Separate the concepts or clarify the expected input."
                    ),
                },
            ],
            strengths=[
                {
                    "id": "strength-001",
                    "category": "labels",
                    "description": "Visible labels are provided for all controls.",
                },
                {
                    "id": "strength-002",
                    "category": "forms",
                    "description": "Required fields are indicated in text.",
                },
                {
                    "id": "strength-003",
                    "category": "semantics",
                    "description": "Submit and Cancel use distinct action treatments.",
                },
            ],
            reviewed_standards=["WCAG 2.2"],
        )