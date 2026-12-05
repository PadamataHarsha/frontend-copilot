from app.schemas.ui_test import (
    GENERATION_DISCLAIMER,
    ContentType,
    UITestCase,
    UITestSuiteRequest,
    UITestSuiteResponse,
    UITestSuiteSummary,
)


def _submitted_source_ids(content: object) -> set[str]:
    found: set[str] = set()

    def visit(value: object) -> None:
        if isinstance(value, dict):
            source_id = value.get("id")
            if isinstance(source_id, str):
                found.add(source_id)
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(content)
    return found


def _mock_test_cases(
    content_type: ContentType,
    content: object,
) -> list[UITestCase]:
    source_ids = (
        _submitted_source_ids(content)
        if content_type in ("screen", "form")
        else set()
    )

    cases = [
        {
            "id": "tc-001",
            "title": "Submit a valid deposit",
            "description": "Verify a valid account, currency, and amount can be confirmed and submitted.",
            "category": "positive",
            "priority": "high",
            "level": "end-to-end",
            "preconditions": ["The Customer Deposit form is available."],
            "test_data": [
                {
                    "name": "account_number",
                    "value": "SYNTHETIC-ACCOUNT",
                    "description": "Non-production account fixture",
                },
                {"name": "currency", "value": "USD", "description": "Selected currency"},
                {"name": "deposit_amount", "value": "25.00", "description": "Valid synthetic amount"},
            ],
            "steps": [
                "Enter the synthetic destination account.",
                "Select a currency.",
                "Enter a valid deposit amount.",
                "Review and confirm the deposit details.",
                "Select Submit Deposit.",
            ],
            "expected_results": [
                "The deposit is submitted successfully.",
                "A visible submission status is presented.",
            ],
            "tags": ["positive", "submission", "status"],
            "source_ids": ["account-number", "currency", "deposit-amount", "confirm-details", "submit-deposit"],
        },
        {
            "id": "tc-002",
            "title": "Require an account number",
            "description": "Verify the account-number field is required before deposit submission.",
            "category": "validation",
            "priority": "high",
            "level": "integration",
            "preconditions": ["The Customer Deposit form is available."],
            "test_data": [],
            "steps": [
                "Leave the account-number field empty.",
                "Complete the other required deposit fields.",
                "Select Submit Deposit.",
            ],
            "expected_results": [
                "The deposit is not submitted.",
                "A required-field message is associated with the account-number field.",
            ],
            "tags": ["validation", "required-field", "account"],
            "source_ids": ["account-number", "submit-deposit"],
        },
        {
            "id": "tc-003",
            "title": "Require a currency selection",
            "description": "Verify a currency must be selected before the deposit can be submitted.",
            "category": "negative",
            "priority": "medium",
            "level": "integration",
            "preconditions": ["The Customer Deposit form is available."],
            "test_data": [],
            "steps": [
                "Complete the account and amount fields.",
                "Leave currency unselected.",
                "Select Submit Deposit.",
            ],
            "expected_results": [
                "The deposit is not submitted.",
                "A message indicates that currency selection is required.",
            ],
            "tags": ["negative", "currency", "validation"],
            "source_ids": ["currency", "submit-deposit"],
        },
        {
            "id": "tc-004",
            "title": "Reject a deposit amount below the minimum",
            "description": "Verify a deposit amount below the minimum is rejected with useful guidance.",
            "category": "boundary",
            "priority": "high",
            "level": "integration",
            "preconditions": ["The Customer Deposit form is available."],
            "test_data": [
                {"name": "deposit_amount", "value": "0", "description": "Below-minimum boundary value"},
            ],
            "steps": [
                "Complete the destination account and currency fields.",
                "Enter 0 as the deposit amount.",
                "Select Submit Deposit.",
            ],
            "expected_results": [
                "The deposit is rejected and not submitted.",
                "Guidance states the minimum permitted amount.",
            ],
            "tags": ["boundary", "amount", "validation"],
            "source_ids": ["deposit-amount", "submit-deposit"],
        },
        {
            "id": "tc-005",
            "title": "Enforce the reference note maximum length",
            "description": "Verify reference-note text beyond 250 characters is rejected or constrained.",
            "category": "boundary",
            "priority": "medium",
            "level": "component",
            "preconditions": ["The reference-note field is available."],
            "test_data": [
                {"name": "reference_note", "value": "A" * 251, "description": "One character over the maximum"},
            ],
            "steps": [
                "Enter 251 characters in the reference-note field.",
                "Move focus away from the field or attempt submission.",
            ],
            "expected_results": [
                "The field rejects or constrains text beyond 250 characters.",
                "Any length guidance communicates the maximum allowed length.",
            ],
            "tags": ["boundary", "reference-note", "length"],
            "source_ids": ["reference-note"],
        },
        {
            "id": "tc-006",
            "title": "Require confirmation before submission",
            "description": "Verify submission is blocked until the confirmation checkbox is selected.",
            "category": "validation",
            "priority": "high",
            "level": "integration",
            "preconditions": ["The Customer Deposit form is available."],
            "test_data": [],
            "steps": [
                "Complete all other required deposit fields.",
                "Leave the confirmation checkbox unselected.",
                "Select Submit Deposit.",
            ],
            "expected_results": [
                "The deposit is not submitted.",
                "The confirmation requirement is clearly identified.",
            ],
            "tags": ["validation", "confirmation", "required-field"],
            "source_ids": ["confirm-details", "submit-deposit"],
        },
        {
            "id": "tc-007",
            "title": "Navigate and submit using the keyboard",
            "description": "Verify the specified keyboard flow has logical navigation and visible focus expectations; this specification does not claim the test was run.",
            "category": "keyboard",
            "priority": "medium",
            "level": "end-to-end",
            "preconditions": ["The Customer Deposit form is available."],
            "test_data": [],
            "steps": [
                "Navigate through the form controls using the keyboard.",
                "Verify focus is visibly indicated on each interactive control.",
                "Submit the completed form using the keyboard.",
            ],
            "expected_results": [
                "Keyboard navigation follows a logical sequence.",
                "Focus remains visible and the submission result is presented.",
            ],
            "tags": ["keyboard", "focus", "submission"],
            "source_ids": ["account-number", "currency", "deposit-amount", "submit-deposit", "cancel"],
        },
        {
            "id": "tc-008",
            "title": "Display a responsive mobile layout",
            "description": "Verify the deposit form reflows for a narrow mobile viewport.",
            "category": "responsive",
            "priority": "low",
            "level": "end-to-end",
            "preconditions": ["The Customer Deposit form is available."],
            "test_data": [
                {"name": "viewport_width", "value": "320 CSS pixels", "description": "Narrow mobile viewport"},
            ],
            "steps": [
                "Set the viewport width to 320 CSS pixels.",
                "Review the form layout and available actions.",
            ],
            "expected_results": [
                "The form uses a one-column layout.",
                "No horizontal scrolling is required.",
            ],
            "tags": ["responsive", "mobile", "reflow"],
            "source_ids": ["submit-deposit", "cancel"],
        },
    ]
    for case in cases:
        case["source_ids"] = [
            source_id
            for source_id in case["source_ids"]
            if source_id in source_ids
        ]
    return [UITestCase.model_validate(case) for case in cases]


class UITestService:
    @staticmethod
    def generate(request: UITestSuiteRequest) -> UITestSuiteResponse:
        test_cases = _mock_test_cases(request.content_type, request.content)
        priorities = ("critical", "high", "medium", "low")
        categories = (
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
        )
        case_values = [test_case.model_dump() for test_case in test_cases]
        summary = UITestSuiteSummary(
            total=len(test_cases),
            **{
                f"{priority}_priority": sum(
                    case.priority == priority for case in test_cases
                )
                for priority in priorities
            },
            **{
                category: sum(
                    case.category.replace("-", "_") == category
                    for case in test_cases
                )
                for category in categories
            },
        )
        return UITestSuiteResponse(
            suite_name="Customer Deposit UI Test Suite",
            suite_description=(
                "Deterministic sample tests for deposit submission, validation, "
                "keyboard use, and responsive behavior."
            ),
            source_type=request.content_type,
            summary=summary,
            test_cases=case_values,
            coverage_notes=[
                "Covers positive submission, required-field validation, and boundary values.",
                "Includes keyboard expectations and responsive reflow checks.",
                "Test specifications are illustrative and have not been executed.",
            ],
            generation_disclaimer=GENERATION_DISCLAIMER,
        )
