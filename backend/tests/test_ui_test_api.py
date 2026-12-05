import json
import unittest

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.prompts.ui_test_prompt import UI_TEST_GENERATION_PROMPT
from app.schemas.ui_test import (
    GENERATION_DISCLAIMER,
    UITestCase,
    UITestSuiteRequest,
    UITestSuiteResponse,
)


ENDPOINT = "/api/v1/use-cases/uc13/generate"


def valid_request(
    content_type: str = "form",
    content: object | None = None,
) -> dict:
    if content is None:
        content = {
            "form_name": "Customer Deposit",
            "sections": [
                {"fields": [{"id": "account-number"}]},
                {"fields": [{"id": "deposit-amount"}]},
            ],
            "actions": [{"id": "submit-deposit"}],
        }
    return {"content_type": content_type, "content": content}


def valid_test_case(**overrides) -> dict:
    case = {
        "id": "tc-001",
        "title": "Submit a valid deposit",
        "description": "Verify a valid deposit can be submitted.",
        "category": "positive",
        "priority": "high",
        "level": "integration",
        "source_ids": ["account-number", "submit-deposit"],
        "preconditions": ["The Customer Deposit form is available."],
        "test_data": [
            {
                "name": "deposit_amount",
                "value": "25.00",
                "description": "Valid synthetic amount",
            }
        ],
        "steps": ["Complete the required fields.", "Submit the form."],
        "expected_results": ["The form is submitted successfully."],
        "tags": ["positive", "deposit"],
    }
    case.update(overrides)
    return case


def valid_suite_payload(**overrides) -> dict:
    payload = {
        "suite_name": "Customer Deposit UI Test Suite",
        "suite_description": "Structured tests for a customer deposit form.",
        "source_type": "form",
        "summary": {
            "total": 1,
            "critical_priority": 0,
            "high_priority": 1,
            "medium_priority": 0,
            "low_priority": 0,
            "positive": 1,
            "negative": 0,
            "boundary": 0,
            "validation": 0,
            "conditional": 0,
            "accessibility": 0,
            "responsive": 0,
            "file_upload": 0,
            "keyboard": 0,
            "status": 0,
        },
        "test_cases": [valid_test_case()],
        "coverage_notes": ["Covers positive deposit submission."],
        "generation_disclaimer": GENERATION_DISCLAIMER,
    }
    payload.update(overrides)
    return payload


class UITestRequestTests(unittest.TestCase):
    def test_valid_requirement_is_accepted(self) -> None:
        request = UITestSuiteRequest.model_validate(
            valid_request("requirement", "Review the deposit workflow.")
        )
        self.assertEqual(request.content, "Review the deposit workflow.")

    def test_requirement_is_trimmed(self) -> None:
        request = UITestSuiteRequest.model_validate(
            valid_request("requirement", "  Review the deposit workflow.  ")
        )
        self.assertEqual(request.content, "Review the deposit workflow.")

    def test_empty_short_and_oversized_requirements_are_rejected(self) -> None:
        for content in ("", "123456789", "x" * 10_001):
            with self.subTest(length=len(content)):
                with self.assertRaises(ValidationError):
                    UITestSuiteRequest.model_validate(
                        valid_request("requirement", content)
                    )

    def test_screen_and_form_objects_are_accepted(self) -> None:
        for content_type in ("screen", "form"):
            with self.subTest(content_type=content_type):
                request = UITestSuiteRequest.model_validate(
                    valid_request(content_type, {"screen_or_form": True})
                )
                self.assertEqual(request.content_type, content_type)

    def test_empty_structured_content_is_rejected(self) -> None:
        for content_type in ("screen", "form"):
            with self.subTest(content_type=content_type):
                with self.assertRaises(ValidationError):
                    UITestSuiteRequest.model_validate(
                        valid_request(content_type, {})
                    )

    def test_non_object_structured_content_is_rejected(self) -> None:
        for content in ([], 5, True, None):
            with self.subTest(content=content):
                with self.assertRaises(ValidationError):
                    UITestSuiteRequest.model_validate(
                        {"content_type": "form", "content": content}
                    )

    def test_invalid_content_type_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestSuiteRequest.model_validate(
                valid_request("document", {"form_name": "Deposit"})
            )

    def test_oversized_structured_content_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestSuiteRequest.model_validate(
                valid_request("form", {"details": "x" * 100_001})
            )

    def test_valid_test_focus_values_are_accepted(self) -> None:
        request = UITestSuiteRequest.model_validate(
            {
                **valid_request(),
                "test_focus": ["functional", "validation", "responsive"],
            }
        )
        self.assertEqual(
            request.test_focus,
            ["functional", "validation", "responsive"],
        )

    def test_unsupported_test_focus_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestSuiteRequest.model_validate(
                {**valid_request(), "test_focus": ["visual-design"]}
            )

    def test_duplicate_test_focus_is_removed_preserving_order(self) -> None:
        request = UITestSuiteRequest.model_validate(
            {
                **valid_request(),
                "test_focus": ["functional", "keyboard", "functional"],
            }
        )
        self.assertEqual(request.test_focus, ["functional", "keyboard"])


class UITestCaseSchemaTests(unittest.TestCase):
    def test_valid_complete_test_case_is_accepted(self) -> None:
        case = UITestCase.model_validate(valid_test_case())
        self.assertEqual(case.id, "tc-001")
        self.assertEqual(len(case.test_data), 1)

    def test_invalid_id_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(id="TC_001"))

    def test_invalid_category_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(category="visual"))

    def test_invalid_priority_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(priority="urgent"))

    def test_invalid_level_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(level="browser"))

    def test_blank_title_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(title="  "))

    def test_empty_steps_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(steps=[]))

    def test_blank_step_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(steps=["  "]))

    def test_empty_expected_results_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(expected_results=[]))

    def test_duplicate_source_ids_are_removed(self) -> None:
        case = UITestCase.model_validate(
            valid_test_case(source_ids=["account-number", "account-number"])
        )
        self.assertEqual(case.source_ids, ["account-number"])

    def test_invalid_source_id_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(
                valid_test_case(source_ids=["Account_Number"])
            )

    def test_blank_preconditions_are_removed(self) -> None:
        case = UITestCase.model_validate(
            valid_test_case(preconditions=[" ", "The form is open."])
        )
        self.assertEqual(case.preconditions, ["The form is open."])

    def test_duplicate_tags_are_removed(self) -> None:
        case = UITestCase.model_validate(
            valid_test_case(tags=["positive", "positive"])
        )
        self.assertEqual(case.tags, ["positive"])

    def test_invalid_tag_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(tags=["Positive Tag"]))

    def test_too_many_steps_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(
                valid_test_case(steps=["Step."] * 31)
            )

    def test_too_many_expected_results_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(
                valid_test_case(expected_results=["Result."] * 21)
            )

    def test_too_many_test_data_items_are_rejected(self) -> None:
        item = {"name": "value", "value": "x", "description": "Synthetic"}
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(
                valid_test_case(test_data=[item] * 21)
            )

    def test_unsafe_test_data_and_execution_claims_are_rejected(self) -> None:
        unsafe_values = (
            "password=secret123",
            "curl https://example.invalid",
            "bash -c 'echo unsafe'",
            "DROP TABLE users",
            "<script>alert(1)</script>",
            "123456789012",
            "person@example.invalid",
            "+1 (202) 555-0199",
        )
        for value in unsafe_values:
            with self.subTest(value=value):
                item = {
                    "name": "test_value",
                    "value": value,
                    "description": "Synthetic test data",
                }
                with self.assertRaises(ValidationError):
                    UITestCase.model_validate(
                        valid_test_case(test_data=[item])
                    )
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(
                valid_test_case(title="The test passed.")
            )

    def test_blank_test_data_fields_are_rejected(self) -> None:
        for name, value in (
            (" ", "safe"),
            ("safe", " "),
        ):
            with self.subTest(name=name, value=value):
                item = {
                    "name": name,
                    "value": value,
                    "description": "Synthetic value",
                }
                with self.assertRaises(ValidationError):
                    UITestCase.model_validate(
                        valid_test_case(test_data=[item])
                    )

    def test_test_data_rejects_arbitrary_nested_fields(self) -> None:
        item = {
            "name": "safe",
            "value": "safe-value",
            "description": "Synthetic value",
            "command": {"run": "anything"},
        }
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(test_data=[item]))


class UITestResponseSchemaTests(unittest.TestCase):
    def test_valid_suite_is_accepted(self) -> None:
        suite = UITestSuiteResponse.model_validate(valid_suite_payload())
        self.assertEqual(suite.summary.total, 1)

    def test_wrong_disclaimer_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestSuiteResponse.model_validate(
                valid_suite_payload(generation_disclaimer="Tests passed.")
            )

    def test_empty_test_cases_are_rejected(self) -> None:
        empty_summary = {
            key: 0
            for key in valid_suite_payload()["summary"]
        }
        with self.assertRaises(ValidationError):
            UITestSuiteResponse.model_validate(
                valid_suite_payload(
                    test_cases=[],
                    summary=empty_summary,
                )
            )

    def test_more_than_50_test_cases_are_rejected(self) -> None:
        cases = [
            valid_test_case(id=f"tc-{index:03d}")
            for index in range(51)
        ]
        with self.assertRaises(ValidationError):
            UITestSuiteResponse.model_validate(
                valid_suite_payload(test_cases=cases)
            )

    def test_duplicate_test_case_ids_are_rejected(self) -> None:
        cases = [valid_test_case(), valid_test_case()]
        with self.assertRaises(ValidationError):
            UITestSuiteResponse.model_validate(
                valid_suite_payload(
                    test_cases=cases,
                    summary={
                        **valid_suite_payload()["summary"],
                        "total": 2,
                        "high_priority": 2,
                        "positive": 2,
                    },
                )
            )

    def test_summary_total_mismatch_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestSuiteResponse.model_validate(
                valid_suite_payload(
                    summary={**valid_suite_payload()["summary"], "total": 2}
                )
            )

    def test_priority_summary_mismatch_is_rejected(self) -> None:
        summary = {**valid_suite_payload()["summary"], "high_priority": 0}
        with self.assertRaises(ValidationError):
            UITestSuiteResponse.model_validate(
                valid_suite_payload(summary=summary)
            )

    def test_category_summary_mismatch_is_rejected(self) -> None:
        summary = {**valid_suite_payload()["summary"], "positive": 0}
        with self.assertRaises(ValidationError):
            UITestSuiteResponse.model_validate(
                valid_suite_payload(summary=summary)
            )

    def test_invalid_source_type_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestSuiteResponse.model_validate(
                valid_suite_payload(source_type="document")
            )

    def test_duplicate_coverage_notes_are_removed(self) -> None:
        suite = UITestSuiteResponse.model_validate(
            valid_suite_payload(
                coverage_notes=["Covers positive deposit submission."] * 2
            )
        )
        self.assertEqual(len(suite.coverage_notes), 1)

    def test_empty_coverage_note_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestSuiteResponse.model_validate(
                valid_suite_payload(coverage_notes=[""])
            )


class UITestApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def post(self, payload: dict | None = None):
        return self.client.post(
            ENDPOINT,
            json=payload or valid_request(),
        )

    def test_uc13_route_is_in_openapi(self) -> None:
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertIn(ENDPOINT, paths)

    def test_valid_request_returns_http_200(self) -> None:
        self.assertEqual(self.post().status_code, 200)

    def test_invalid_request_returns_http_422(self) -> None:
        self.assertEqual(
            self.post(valid_request("requirement", "short")).status_code,
            422,
        )

    def test_response_contains_eight_test_cases(self) -> None:
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["test_cases"]), 8)

    def test_response_summary_matches_the_eight_mock_tests(self) -> None:
        self.assertEqual(
            self.post().json()["summary"],
            {
                "total": 8,
                "critical_priority": 0,
                "high_priority": 4,
                "medium_priority": 3,
                "low_priority": 1,
                "positive": 1,
                "negative": 1,
                "boundary": 2,
                "validation": 2,
                "conditional": 0,
                "accessibility": 0,
                "responsive": 1,
                "file_upload": 0,
                "keyboard": 1,
                "status": 0,
            },
        )

    def test_response_contains_required_disclaimer(self) -> None:
        self.assertEqual(
            self.post().json()["generation_disclaimer"],
            GENERATION_DISCLAIMER,
        )

    def test_source_type_reflects_request(self) -> None:
        requirement = valid_request(
            "requirement",
            "Review the customer deposit workflow.",
        )
        response = self.post(requirement)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["source_type"], "requirement")
        self.assertTrue(
            all(not case["source_ids"] for case in response.json()["test_cases"])
        )

    def test_expected_test_categories_exist(self) -> None:
        categories = {
            test_case["category"]
            for test_case in self.post().json()["test_cases"]
        }
        self.assertTrue(
            {"positive", "validation", "negative", "boundary", "keyboard", "responsive"}
            <= categories
        )

    def test_mock_contains_required_boundary_keyboard_and_mobile_cases(self) -> None:
        cases = {
            test_case["id"]: test_case
            for test_case in self.post().json()["test_cases"]
        }
        self.assertEqual(cases["tc-004"]["test_data"][0]["value"], "0")
        self.assertIn("minimum", cases["tc-004"]["expected_results"][1])
        self.assertEqual(cases["tc-005"]["test_data"][0]["value"], "A" * 251)
        self.assertEqual(cases["tc-007"]["category"], "keyboard")
        self.assertIn("320 CSS pixels", cases["tc-008"]["test_data"][0]["value"])

    def test_generated_test_specification_does_not_claim_execution(self) -> None:
        response_text = json.dumps(self.post().json()).casefold()
        self.assertIn("have not been executed", response_text)
        self.assertNotIn("tests passed", response_text)

    def test_structured_source_ids_only_reference_submitted_ids(self) -> None:
        response = self.post()
        submitted_ids = {"account-number", "deposit-amount", "submit-deposit"}
        for test_case in response.json()["test_cases"]:
            self.assertTrue(set(test_case["source_ids"]) <= submitted_ids)

    def test_other_use_case_routes_remain_available(self) -> None:
        paths = self.client.get("/openapi.json").json()["paths"]
        for path in (
            "/wireframe/generate",
            "/api/v1/use-cases/uc02/generate",
            "/api/v1/use-cases/uc03/generate",
            "/api/v1/use-cases/uc06/review",
        ):
            with self.subTest(path=path):
                self.assertIn(path, paths)

    def test_gemini_placeholder_is_deferred(self) -> None:
        self.assertIn("implementation is deferred", UI_TEST_GENERATION_PROMPT)
        self.assertEqual(self.post().status_code, 200)


if __name__ == "__main__":
    unittest.main()
