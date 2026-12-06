import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.clients.llm_client import (
    LLMAuthenticationError,
    LLMBadRequestError,
    LLMCallResult,
    LLMConnectionError,
    LLMModelNotFoundError,
    LLMRateLimitError,
    LLMTemporaryProviderError,
    LLMTimeoutError,
)
from app.main import app
from app.prompts.ui_test_prompt import UI_TEST_GENERATION_PROMPT
from app.core.config import (
    LLMConfig,
    LLMConfigurationError,
    UC13LLMConfig,
)
from app.schemas.ui_test import (
    GENERATION_DISCLAIMER,
    UITestCase,
    UITestSuiteRequest,
    UITestSuiteResponse,
)
from app.services.ui_test_service import (
    UITestService,
    _analyze_requested_focus,
    _correct_coverage_notes,
    _parse_and_validate,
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
        "suite_name": "Generated UI Test Suite",
        "suite_description": "Structured tests for the submitted UI content.",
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


def provider_result(payload: dict | str) -> LLMCallResult:
    content = payload if isinstance(payload, str) else json.dumps(payload)
    return LLMCallResult(
        content=content,
        model="configured-test-model",
        duration_seconds=0.01,
        response_character_count=len(content),
    )


def provider_failure(
    error_type,
    *,
    status: int | None = None,
    retry_after: str | None = None,
):
    return error_type(
        exception_class="ProviderError",
        model="configured-test-model",
        duration_seconds=0.01,
        provider_status=status,
        retry_after=retry_after,
    )


class UC13ConfigurationTests(unittest.TestCase):
    def test_defaults_to_gemini_and_5000_output_tokens(self) -> None:
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "test-key"},
            clear=True,
        ):
            config = UC13LLMConfig.from_env()
        self.assertEqual(config.provider, "gemini")
        self.assertEqual(config.max_output_tokens, 5000)
        self.assertEqual(config.model, "gemini-flash-lite-latest")

    def test_gemini_key_is_required(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(LLMConfigurationError):
                UC13LLMConfig.from_env()

    def test_gemini_model_and_token_limit_are_configurable(self) -> None:
        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "test-key",
                "GEMINI_MODEL": "custom-gemini-model",
                "UC13_LLM_MAX_OUTPUT_TOKENS": "4321",
            },
            clear=True,
        ):
            config = UC13LLMConfig.from_env()
        self.assertEqual(config.model, "custom-gemini-model")
        self.assertEqual(config.max_output_tokens, 4321)

    def test_unsupported_provider_is_rejected(self) -> None:
        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "test-key",
                "UC13_LLM_PROVIDER": "groq",
            },
            clear=True,
        ):
            with self.assertRaises(LLMConfigurationError):
                UC13LLMConfig.from_env()

    def test_uc1_groq_configuration_remains_independent(self) -> None:
        with patch.dict(
            os.environ,
            {
                "LLM_API_KEY": "uc1-test-key",
                "LLM_BASE_URL": "https://api.groq.com/openai/v1",
                "LLM_MODEL": "uc1-groq-model",
                "LLM_MAX_OUTPUT_TOKENS": "700",
                "UC13_LLM_PROVIDER": "unsupported",
            },
            clear=True,
        ):
            config = LLMConfig.from_env()
        self.assertEqual(config.base_url, "https://api.groq.com/openai/v1")
        self.assertEqual(config.model, "uc1-groq-model")
        self.assertEqual(config.max_output_tokens, 700)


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

    def test_test_design_language_is_allowed_in_titles_and_descriptions(self) -> None:
        sentences = (
            "Verify that a replacement flight can be selected.",
            "Confirm that cancellation returns the traveler to the flight summary.",
            "Validate that the rebooking result is announced.",
            "Test keyboard access to the alternative-flight selector.",
        )
        for field in ("title", "description"):
            for sentence in sentences:
                with self.subTest(field=field, sentence=sentence):
                    case = UITestCase.model_validate(
                        valid_test_case(**{field: sentence})
                    )
                    self.assertEqual(getattr(case, field), sentence)

    def test_natural_execution_outcome_wording_is_allowed_in_design_text(self) -> None:
        sentences = (
            "This test passed.",
            "This test failed.",
            "The automated test was executed successfully.",
            "The test run completed.",
            "This scenario failed during execution.",
        )
        for field in ("title", "description"):
            for sentence in sentences:
                with self.subTest(field=field, sentence=sentence):
                    case = UITestCase.model_validate(
                        valid_test_case(**{field: sentence})
                    )
                    self.assertEqual(getattr(case, field), sentence)

    def test_expected_ui_and_business_outcomes_are_allowed(self) -> None:
        results = (
            "A success message is displayed.",
            "The failed rebooking result is announced.",
            "The cancellation is completed.",
        )
        for result in results:
            with self.subTest(result=result):
                case = UITestCase.model_validate(
                    valid_test_case(expected_results=[result])
                )
                self.assertEqual(case.expected_results, [result])

    def test_expected_results_allow_test_status_language(self) -> None:
        results = (
            "This test passed.",
            "This test failed.",
            "The automated test was executed successfully.",
            "The test run completed.",
            "This scenario failed during execution.",
        )
        for result in results:
            with self.subTest(result=result):
                case = UITestCase.model_validate(
                    valid_test_case(expected_results=[result])
                )
                self.assertEqual(case.expected_results, [result])

    def test_empty_steps_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(steps=[]))

    def test_blank_step_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(steps=["  "]))

    def test_empty_expected_results_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            UITestCase.model_validate(valid_test_case(expected_results=[]))

    def test_ui_action_steps_from_live_failure_are_allowed(self) -> None:
        steps = [
            "Select a valid source account from the source account dropdown.",
            "Select a valid destination account from the destination account dropdown.",
            "Enter a valid amount into the amount field.",
            "Select the review action to open the confirmation summary.",
            "Select the confirm action to execute the transfer.",
        ]
        case = UITestCase.model_validate(valid_test_case(steps=steps))
        self.assertEqual(case.steps, steps)

    def test_common_ui_action_and_status_steps_remain_allowed(self) -> None:
        steps = [
            "Complete the required fields.",
            "Select Confirm transfer.",
            "Review the failed-transfer message.",
            "Verify that the validation message is displayed.",
            "Confirm that focus moves to the first invalid field.",
        ]
        case = UITestCase.model_validate(valid_test_case(steps=steps))
        self.assertEqual(case.steps, steps)

    def test_executable_test_runner_syntax_is_rejected(self) -> None:
        rejected_steps = (
            "pytest tests/test_ui_test_api.py",
            "npm test",
            "npx playwright test",
            "expect(page.locator('#submit')).toBeVisible()",
        )
        for step in rejected_steps:
            with self.subTest(step=step):
                with self.assertRaises(ValidationError):
                    UITestCase.model_validate(valid_test_case(steps=[step]))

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
            "AIzaSyDUMMYKEY012345678901234567890123456",
            "curl https://example.invalid",
            "bash -c 'echo unsafe'",
            "DROP TABLE users",
            "<script>alert(1)</script>",
            "123456789012",
            "Account 1234567890123456",
            "person@example.invalid",
            "person@example.test.invalid",
            "+1 (202) 555-0199",
            "SELECT * FROM accounts;",
            "SELECT password FROM users",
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

    def test_safe_synthetic_test_data_values_are_accepted(self) -> None:
        safe_values = (
            "0",
            "-1",
            "1",
            "100.00",
            "250",
            "Sample account",
            "Option A",
            "example@example.test",
            "sample.transfer@example.test",
        )
        for value in safe_values:
            with self.subTest(value=value):
                case = UITestCase.model_validate(
                    valid_test_case(
                        test_data=[
                            {
                                "name": "sample-value",
                                "value": value,
                                "description": "Safe synthetic fixture",
                            }
                        ]
                    )
                )
                self.assertEqual(case.test_data[0].value, value)
        case = UITestCase.model_validate(
            valid_test_case(title="The test passed.")
        )
        self.assertEqual(case.title, "The test passed.")

    def test_natural_fields_reject_unmistakable_executable_payloads(self) -> None:
        unsafe_steps = (
            "<script>alert(1)</script>",
            "javascript:alert(1)",
            "bash -c 'echo unsafe'",
            "DROP TABLE requests",
            "pytest tests/test_ui_test_api.py",
        )
        for step in unsafe_steps:
            with self.subTest(step=step):
                with self.assertRaises(ValidationError):
                    UITestCase.model_validate(valid_test_case(steps=[step]))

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


class UITestNormalizationTests(unittest.TestCase):
    def test_normalizes_strings_aliases_and_nested_unknown_keys(self) -> None:
        request = UITestSuiteRequest.model_validate(valid_request())
        payload = valid_suite_payload(
            suite_name="  Form Suite  ",
            suite_description="  Suite description  ",
            extra_suite_key="discard",
            summary={"total": 77, "extra": "discard"},
            test_cases=[
                valid_test_case(
                    id=" TC 002 ",
                    title="  Required field  ",
                    description="  Check the required field.  ",
                    category="FILE_UPLOAD",
                    priority="MAJOR",
                    level="E2E",
                    source_ids=[" ACCOUNT NUMBER ", "account-number", "unknown-id"],
                    preconditions=["  The form is open. ", "The form is open.", "  "],
                    test_data=[
                        {
                            "name": " Deposit Amount ",
                            "value": "  25.00  ",
                            "description": "  Synthetic value  ",
                            "extra": "discard",
                        }
                    ],
                    steps=["  Enter a value.  ", "Submit the form."],
                    expected_results=["  A result is shown.  "],
                    tags=[" Positive Tag ", "positive-tag", "  "],
                    unknown_case_key=True,
                )
            ],
            coverage_notes=["  Covers validation. ", "Covers validation.", "  "],
        )

        normalized = UITestService.normalize_payload(payload, request)
        case = normalized["test_cases"][0]
        self.assertEqual(normalized["suite_name"], "Form Suite")
        self.assertNotIn("extra_suite_key", normalized)
        self.assertNotIn("extra", normalized["summary"])
        self.assertEqual(
            set(case),
            {
                "id", "title", "description", "category", "priority", "level",
                "source_ids", "preconditions", "test_data", "steps",
                "expected_results", "tags",
            },
        )
        self.assertEqual(case["id"], "tc-002")
        self.assertEqual(case["title"], "Required field")
        self.assertEqual(case["category"], "file-upload")
        self.assertEqual(case["priority"], "high")
        self.assertEqual(case["level"], "end-to-end")
        self.assertEqual(case["source_ids"], ["account-number"])
        self.assertEqual(case["preconditions"], ["The form is open."])
        self.assertEqual(case["test_data"][0]["name"], "deposit-amount")
        self.assertEqual(case["test_data"][0]["value"], "25.00")
        self.assertEqual(case["steps"], ["Enter a value.", "Submit the form."])
        self.assertEqual(case["tags"], ["positive-tag"])
        self.assertEqual(normalized["coverage_notes"], ["Covers validation."])

    def test_category_aliases_are_limited_to_the_allowed_set(self) -> None:
        request = UITestSuiteRequest.model_validate(valid_request())
        for alias, expected in (
            ("functional", "positive"),
            ("file_upload", "file-upload"),
            ("a11y", "accessibility"),
            ("mobile", "responsive"),
        ):
            with self.subTest(alias=alias):
                payload = UITestService.normalize_payload(
                    valid_suite_payload(
                        test_cases=[valid_test_case(category=alias)]
                    ),
                    request,
                )
                self.assertEqual(payload["test_cases"][0]["category"], expected)

    def test_priority_aliases_are_limited_to_the_allowed_set(self) -> None:
        request = UITestSuiteRequest.model_validate(valid_request())
        for alias, expected in (
            ("urgent", "critical"),
            ("major", "high"),
            ("normal", "medium"),
            ("minor", "low"),
        ):
            with self.subTest(alias=alias):
                payload = UITestService.normalize_payload(
                    valid_suite_payload(
                        test_cases=[valid_test_case(priority=alias)]
                    ),
                    request,
                )
                self.assertEqual(payload["test_cases"][0]["priority"], expected)

    def test_level_aliases_are_limited_to_the_allowed_set(self) -> None:
        request = UITestSuiteRequest.model_validate(valid_request())
        for alias, expected in (
            ("e2e", "end-to-end"),
            ("end_to_end", "end-to-end"),
            ("integration-test", "integration"),
            ("component-test", "component"),
        ):
            with self.subTest(alias=alias):
                payload = UITestService.normalize_payload(
                    valid_suite_payload(test_cases=[valid_test_case(level=alias)]),
                    request,
                )
                self.assertEqual(payload["test_cases"][0]["level"], expected)

    def test_requirement_source_ids_are_always_removed(self) -> None:
        request = UITestSuiteRequest.model_validate(
            valid_request("requirement", "Review the submitted workflow.")
        )
        payload = UITestService.normalize_payload(
            valid_suite_payload(
                test_cases=[valid_test_case(source_ids=["guessed-id"])]
            ),
            request,
        )
        self.assertEqual(payload["test_cases"][0]["source_ids"], [])

    def test_requirement_normalization_removes_source_ids_and_test_data(self) -> None:
        request = UITestSuiteRequest.model_validate(
            valid_request("requirement", "Review the submitted transfer workflow.")
        )
        generated_case = valid_test_case(
            source_ids=["invented-account-id", "submit-transfer"],
            test_data=[
                {
                    "name": "account-number",
                    "value": "1234567890123456",
                    "description": "Invented account fixture",
                },
                {
                    "name": "password",
                    "value": "password=secret123",
                    "description": "Unsafe generated fixture",
                },
            ],
        )
        payload = UITestService.normalize_payload(
            valid_suite_payload(test_cases=[generated_case]),
            request,
        )

        normalized_case = payload["test_cases"][0]
        self.assertEqual(normalized_case["source_ids"], [])
        self.assertEqual(normalized_case["test_data"], [])
        self.assertEqual(normalized_case["steps"], generated_case["steps"])
        self.assertEqual(
            normalized_case["expected_results"],
            generated_case["expected_results"],
        )
        self.assertEqual(normalized_case["tags"], generated_case["tags"])

    def test_structured_input_retains_safe_test_data(self) -> None:
        request = UITestSuiteRequest.model_validate(valid_request("form"))
        safe_test_data = [
            {
                "name": "transfer-amount",
                "value": "100.00",
                "description": "Safe synthetic amount",
            }
        ]
        payload = UITestService.normalize_payload(
            valid_suite_payload(
                test_cases=[
                    valid_test_case(
                        source_ids=["account-number"],
                        test_data=safe_test_data,
                    )
                ]
            ),
            request,
        )

        normalized_case = payload["test_cases"][0]
        self.assertEqual(normalized_case["test_data"], safe_test_data)
        self.assertEqual(normalized_case["source_ids"], ["account-number"])

    def test_structured_ids_are_grounded_and_section_ids_are_excluded(self) -> None:
        request = UITestSuiteRequest.model_validate(
            valid_request(
                "form",
                {
                    "sections": [
                        {
                            "id": "deposit-section",
                            "fields": [{"id": "account-number"}],
                        }
                    ],
                    "actions": [{"id": "submit-deposit"}],
                },
            )
        )
        payload = UITestService.normalize_payload(
            valid_suite_payload(
                test_cases=[
                    valid_test_case(
                        source_ids=[
                            "account number",
                            "submit-deposit",
                            "deposit-section",
                            "unknown-control",
                        ]
                    )
                ]
            ),
            request,
        )
        self.assertEqual(
            payload["test_cases"][0]["source_ids"],
            ["account-number", "submit-deposit"],
        )

    def test_screen_component_and_action_ids_are_supported(self) -> None:
        request = UITestSuiteRequest.model_validate(
            valid_request(
                "screen",
                {
                    "sections": [
                        {
                            "id": "screen-section",
                            "components": [{"id": "transfer-amount"}],
                        }
                    ],
                    "actions": [{"id": "review-transfer"}],
                },
            )
        )
        payload = UITestService.normalize_payload(
            valid_suite_payload(
                test_cases=[
                    valid_test_case(
                        source_ids=["transfer-amount", "review-transfer"]
                    )
                ]
            ),
            request,
        )
        self.assertEqual(
            payload["test_cases"][0]["source_ids"],
            ["transfer-amount", "review-transfer"],
        )

    def test_unsupported_categories_priorities_and_levels_remain_invalid(self) -> None:
        request = UITestSuiteRequest.model_validate(valid_request())
        for field, value in (
            ("category", "visual"),
            ("priority", "urgent-priority"),
            ("level", "browser"),
        ):
            with self.subTest(field=field):
                payload = UITestService.normalize_payload(
                    valid_suite_payload(
                        test_cases=[valid_test_case(**{field: value})]
                    ),
                    request,
                )
                with self.assertRaises(ValidationError):
                    UITestCase.model_validate(payload["test_cases"][0])

    def test_invalid_test_cases_are_not_silently_discarded(self) -> None:
        request = UITestSuiteRequest.model_validate(valid_request())
        payload = UITestService.normalize_payload(
            valid_suite_payload(
                test_cases=[
                    valid_test_case(),
                    valid_test_case(id="bad id", category="unsupported"),
                ]
            ),
            request,
        )
        self.assertEqual(len(payload["test_cases"]), 2)

    def test_case_step_expected_result_and_note_order_is_preserved(self) -> None:
        request = UITestSuiteRequest.model_validate(valid_request())
        payload = valid_suite_payload(
            test_cases=[
                valid_test_case(
                    steps=["First action.", "Second action."],
                    expected_results=["First result.", "Second result."],
                ),
                valid_test_case(id="tc-002", title="Second case"),
            ],
            coverage_notes=["First note.", "Second note."],
        )
        result = _parse_and_validate(provider_result(payload), request)
        self.assertEqual(
            [case.id for case in result.test_cases],
            ["tc-001", "tc-002"],
        )
        self.assertEqual(
            result.test_cases[0].steps,
            ["First action.", "Second action."],
        )
        self.assertEqual(
            result.test_cases[0].expected_results,
            ["First result.", "Second result."],
        )
        self.assertEqual(result.coverage_notes, ["First note.", "Second note."])


class UITestQualityHelperTests(unittest.TestCase):
    FOCUS_CATEGORIES = (
        ("functional", "positive"),
        ("validation", "validation"),
        ("negative", "negative"),
        ("boundary", "boundary"),
        ("conditional", "conditional"),
        ("accessibility", "accessibility"),
        ("responsive", "responsive"),
        ("file-upload", "file-upload"),
        ("keyboard", "keyboard"),
        ("status", "status"),
    )

    def test_every_focus_category_and_tag_can_represent_coverage(self) -> None:
        requested = [focus for focus, _ in self.FOCUS_CATEGORIES]
        category_cases = [
            UITestCase.model_validate(
                valid_test_case(
                    id=f"category-{index}",
                    category=category,
                    tags=["miscellaneous"],
                )
            )
            for index, (_, category) in enumerate(self.FOCUS_CATEGORIES)
        ]
        self.assertEqual(
            _analyze_requested_focus(category_cases, requested),
            (requested, []),
        )

        tag_cases = [
            UITestCase.model_validate(
                valid_test_case(
                    id=f"tag-{index}",
                    category="positive",
                    tags=[focus],
                )
            )
            for index, (focus, _) in enumerate(self.FOCUS_CATEGORIES)
        ]
        self.assertEqual(
            _analyze_requested_focus(tag_cases, requested),
            (requested, []),
        )

    def test_missing_focus_preserves_request_order_without_cases(self) -> None:
        case = UITestCase.model_validate(
            valid_test_case(category="responsive", tags=["miscellaneous"])
        )
        self.assertEqual(
            _analyze_requested_focus(
                [case],
                ["status", "responsive", "keyboard", "functional"],
            ),
            (["responsive"], ["status", "keyboard", "functional"]),
        )

    def test_coverage_notes_remove_absolute_claims_and_keep_useful_notes(self) -> None:
        notes = _correct_coverage_notes(
            [
                "Useful evidence note remains.",
                "All requested focus areas have been fully covered.",
                "All requirements are covered.",
                "Complete coverage was achieved.",
            ],
            ["responsive", "status"],
        )
        self.assertEqual(
            notes,
            [
                "Useful evidence note remains.",
                "Requested focus not represented by a dedicated case or tag: responsive, status.",
            ],
        )
        self.assertFalse(any("full coverage" in note.casefold() for note in notes))

    def test_coverage_notes_with_no_missing_focus_are_non_absolute_and_unique(self) -> None:
        notes = _correct_coverage_notes(
            [
                "Useful note.",
                "All requested areas are covered.",
                "Useful note.",
            ],
            [],
        )
        self.assertEqual(
            notes,
            [
                "Useful note.",
                "All requested focus areas are represented by generated cases or tags.",
            ],
        )

    def test_coverage_note_count_stays_at_limit_when_replacing_claim(self) -> None:
        source_notes = [f"Evidence note {index}." for index in range(19)]
        source_notes.append("All requirements are covered.")
        notes = _correct_coverage_notes(source_notes, ["responsive"])
        self.assertEqual(len(notes), 20)
        self.assertEqual(
            notes[-1],
            "Requested focus not represented by a dedicated case or tag: responsive.",
        )

    def test_full_note_list_keeps_notes_and_stays_within_limit(self) -> None:
        source_notes = [f"Evidence note {index}." for index in range(20)]
        notes = _correct_coverage_notes(source_notes, ["status"])
        self.assertEqual(len(notes), 20)
        self.assertTrue(notes[-1].startswith("Evidence note 19."))
        self.assertTrue(notes[-1].endswith("dedicated case or tag: status."))


class UITestApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.environment = patch.dict(
            os.environ,
            {
                "UC13_LLM_PROVIDER": "gemini",
                "UC13_LLM_MAX_OUTPUT_TOKENS": "5000",
                "GEMINI_API_KEY": "test-gemini-api-key",
                "GEMINI_MODEL": "configured-test-model",
                "GEMINI_TIMEOUT_SECONDS": "60",
            },
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.client = TestClient(app)
        self.complete_patcher = patch(
            "app.services.ui_test_service.GeminiClient.complete",
            return_value=provider_result(valid_suite_payload()),
        )
        self.complete = self.complete_patcher.start()
        self.addCleanup(self.complete_patcher.stop)
        self.sleep_patcher = patch("app.services.ui_test_service.time.sleep")
        self.sleep = self.sleep_patcher.start()
        self.addCleanup(self.sleep_patcher.stop)

    def post(self, payload: dict | None = None):
        return self.client.post(ENDPOINT, json=payload or valid_request())

    def test_uc13_route_is_in_openapi(self) -> None:
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertIn(ENDPOINT, paths)

    def test_valid_gemini_json_returns_http_200(self) -> None:
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["suite_name"], "Generated UI Test Suite")
        self.complete.assert_called_once()

    def test_invalid_request_returns_http_422_without_provider_call(self) -> None:
        response = self.post(valid_request("requirement", "short"))
        self.assertEqual(response.status_code, 422)
        self.complete.assert_not_called()

    def test_request_serializes_requirement_screen_and_form_content(self) -> None:
        requests = (
            valid_request("requirement", "Review the transfer workflow."),
            valid_request("screen", {"screen_name": "Transfer Review"}),
            valid_request("form", {"form_name": "Maintenance Request"}),
        )
        for payload in requests:
            with self.subTest(content_type=payload["content_type"]):
                response = self.post(payload)
                self.assertEqual(response.status_code, 200)
                serialized = self.complete.call_args.args[1]
                self.assertEqual(
                    serialized,
                    json.dumps(
                        {
                            "content_type": payload["content_type"],
                            "content": payload["content"],
                            "test_focus": [],
                        },
                        separators=(",", ":"),
                        ensure_ascii=False,
                    ),
                )
        self.assertEqual(self.complete.call_count, 3)

    def test_test_focus_serializes_correctly_and_uc13_token_limit_is_used(self) -> None:
        request = {
            **valid_request(),
            "test_focus": ["validation", "boundary"],
        }
        response = self.post(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            json.loads(self.complete.call_args.args[1])["test_focus"],
            ["validation", "boundary"],
        )
        self.assertEqual(
            self.complete.call_args.kwargs["max_output_tokens"],
            5000,
        )

    def test_different_inputs_produce_different_suite_names_and_cases(self) -> None:
        transfer_payload = valid_suite_payload(
            suite_name="Fund Transfer Test Suite",
            test_cases=[
                valid_test_case(
                    title="Review a domestic transfer",
                    source_ids=[],
                )
            ],
        )
        maintenance_payload = valid_suite_payload(
            suite_name="Equipment Maintenance Test Suite",
            test_cases=[
                valid_test_case(
                    id="tc-002",
                    title="Submit a maintenance request",
                    source_ids=[],
                )
            ],
        )
        self.complete.side_effect = [
            provider_result(transfer_payload),
            provider_result(maintenance_payload),
        ]
        transfer = self.post(
            valid_request("requirement", "Review the domestic fund transfer.")
        )
        maintenance = self.post(
            valid_request("requirement", "Create an equipment maintenance request.")
        )
        self.assertEqual(transfer.status_code, 200)
        self.assertEqual(maintenance.status_code, 200)
        self.assertNotEqual(
            transfer.json()["suite_name"],
            maintenance.json()["suite_name"],
        )
        self.assertNotEqual(
            transfer.json()["test_cases"][0]["title"],
            maintenance.json()["test_cases"][0]["title"],
        )

    def test_unseen_domain_natural_language_outputs_validate(self) -> None:
        domains = (
            (
                "employee leave",
                valid_request("requirement", "Create an employee leave request."),
                "Select an employee from the available employee list.",
                [],
            ),
            (
                "healthcare appointment",
                valid_request(
                    "screen",
                    {
                        "sections": [{"components": [{"id": "provider-choice"}]}],
                        "actions": [{"id": "continue-appointment"}],
                    },
                ),
                "Select a provider from the available appointment options.",
                ["provider-choice", "not-submitted"],
            ),
            (
                "scholarship application",
                valid_request(
                    "form",
                    {
                        "sections": [{"fields": [{"id": "award-category"}]}],
                        "actions": [{"id": "submit-application"}],
                    },
                ),
                "Select an award from the eligible scholarship options.",
                ["award-category", "not-submitted"],
            ),
            (
                "hotel reservation",
                valid_request(
                    "screen",
                    {
                        "sections": [{"components": [{"id": "room-choice"}]}],
                        "actions": [{"id": "confirm-reservation"}],
                    },
                ),
                "Select a room from the available room options.",
                ["room-choice", "not-submitted"],
            ),
            (
                "subscription cancellation",
                valid_request("requirement", "Cancel a subscription and review its status."),
                "Select a reason from the available cancellation reasons.",
                [],
            ),
            (
                "vendor onboarding",
                valid_request(
                    "form",
                    {
                        "sections": [{"fields": [{"id": "vendor-category"}]}],
                        "actions": [{"id": "submit-vendor"}],
                    },
                ),
                "Select a category from the available vendor categories.",
                ["vendor-category", "not-submitted"],
            ),
            (
                "expense reimbursement",
                valid_request("requirement", "Review an employee expense reimbursement."),
                "Select a cost center from the eligible cost centers.",
                [],
            ),
            (
                "warranty registration",
                valid_request(
                    "screen",
                    {
                        "sections": [{"components": [{"id": "product-choice"}]}],
                        "actions": [{"id": "register-product"}],
                    },
                ),
                "Select a product from the registered product options.",
                ["product-choice", "not-submitted"],
            ),
        )
        self.complete.side_effect = [
            provider_result(
                valid_suite_payload(
                    suite_name=f"{domain.title()} Suite",
                    test_cases=[
                        valid_test_case(
                            title=f"Review the {domain} request",
                            description=f"Verify that the {domain} request can be reviewed.",
                            source_ids=source_ids,
                            test_data=[],
                            steps=[step],
                            expected_results=[
                                "The request is completed and its status is announced."
                            ],
                        )
                    ],
                )
            )
            for domain, _, step, source_ids in domains
        ]

        for domain, request, step, source_ids in domains:
            with self.subTest(domain=domain):
                response = self.post(request)
                self.assertEqual(response.status_code, 200)
                case = response.json()["test_cases"][0]
                self.assertEqual(case["steps"], [step])
                expected_source_ids = (
                    []
                    if request["content_type"] == "requirement"
                    else [source_ids[0]]
                )
                self.assertEqual(case["source_ids"], expected_source_ids)

        self.assertEqual(self.complete.call_count, len(domains))

    def test_fixed_customer_deposit_suite_is_not_a_runtime_fallback(self) -> None:
        self.complete.return_value = provider_result(
            valid_suite_payload(
                suite_name="Equipment Maintenance Test Suite",
                test_cases=[
                    valid_test_case(
                        title="Submit a maintenance request",
                        source_ids=[],
                    )
                ],
            )
        )
        response = self.post(
            valid_request("requirement", "Create an equipment maintenance request.")
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["suite_name"],
            "Equipment Maintenance Test Suite",
        )
        self.assertEqual(
            response.json()["test_cases"][0]["title"],
            "Submit a maintenance request",
        )

    def test_requirement_source_ids_are_empty(self) -> None:
        response = self.post(
            valid_request("requirement", "Review the customer deposit workflow.")
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            all(not case["source_ids"] for case in response.json()["test_cases"])
        )

    def test_requirement_api_removes_generated_test_data(self) -> None:
        generated_case = valid_test_case(
            source_ids=["invented-account-id"],
            test_data=[
                {
                    "name": "account-number",
                    "value": "1234567890123456",
                    "description": "Generated account fixture",
                }
            ],
        )
        self.complete.return_value = provider_result(
            valid_suite_payload(test_cases=[generated_case])
        )

        response = self.post(
            valid_request(
                "requirement",
                "Review the domestic fund transfer workflow.",
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 1)
        self.assertEqual(response.json()["test_cases"][0]["source_ids"], [])
        self.assertEqual(response.json()["test_cases"][0]["test_data"], [])

    def test_unknown_structured_source_ids_are_removed(self) -> None:
        self.complete.return_value = provider_result(
            valid_suite_payload(
                test_cases=[
                    valid_test_case(
                        source_ids=[
                            "account-number",
                            "not-submitted",
                            "deposit-amount",
                            "submit-deposit",
                        ]
                    )
                ]
            )
        )
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["test_cases"][0]["source_ids"],
            ["account-number", "deposit-amount", "submit-deposit"],
        )

    def test_quality_warnings_do_not_repair_or_change_generated_cases(self) -> None:
        first_case = valid_test_case(
            id="tc-001",
            category="positive",
            source_ids=[],
            steps=["First step.", "Second step."],
            expected_results=["First result.", "Second result."],
        )
        second_case = valid_test_case(
            id="tc-002",
            category="negative",
            priority="critical",
            source_ids=[],
            steps=["Third step."],
            expected_results=["Third result."],
        )
        self.complete.return_value = provider_result(
            valid_suite_payload(
                summary={key: 99 for key in valid_suite_payload()["summary"]},
                test_cases=[first_case, second_case],
                coverage_notes=["All requested focus areas are fully covered."],
            )
        )

        response = self.post(
            {
                **valid_request("requirement", "Review the submitted workflow."),
                "test_focus": ["responsive", "status"],
            }
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 1)
        payload = response.json()
        self.assertEqual([case["id"] for case in payload["test_cases"]], ["tc-001", "tc-002"])
        self.assertEqual(payload["test_cases"][0]["steps"], first_case["steps"])
        self.assertEqual(
            payload["test_cases"][0]["expected_results"],
            first_case["expected_results"],
        )
        self.assertEqual(payload["test_cases"][1]["steps"], second_case["steps"])
        self.assertEqual(
            payload["summary"],
            {
                **valid_suite_payload()["summary"],
                "total": 2,
                "critical_priority": 1,
                "high_priority": 1,
                "positive": 1,
                "negative": 1,
            },
        )
        self.assertEqual(
            payload["coverage_notes"],
            ["Requested focus not represented by a dedicated case or tag: responsive, status."],
        )
        self.assertEqual(
            set(payload),
            {
                "suite_name",
                "suite_description",
                "source_type",
                "summary",
                "test_cases",
                "coverage_notes",
                "generation_disclaimer",
            },
        )

    def test_quality_analysis_failure_cannot_create_502_or_repair(self) -> None:
        self.complete.return_value = provider_result(valid_suite_payload())
        with patch(
            "app.services.ui_test_service._analyze_requested_focus",
            side_effect=RuntimeError("quality analysis failed"),
        ):
            with self.assertLogs(
                "app.services.ui_test_service",
                level="WARNING",
            ) as logs:
                response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 1)
        self.assertEqual(len(response.json()["test_cases"]), 1)
        self.assertIn("quality_analysis=skipped", "\n".join(logs.output))

    def test_empty_structured_source_ids_remain_http_200_with_zero_ratio(self) -> None:
        self.complete.return_value = provider_result(
            valid_suite_payload(
                test_cases=[valid_test_case(source_ids=["unknown-id"])]
            )
        )
        request = valid_request(
            "screen",
            {"sections": [{"components": [{"id": "submitted-control"}]}]},
        )

        with self.assertLogs("app.services.ui_test_service", level="INFO") as logs:
            response = self.post(request)

        log_text = "\n".join(logs.output)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 1)
        self.assertEqual(response.json()["test_cases"][0]["source_ids"], [])
        self.assertIn("quality_metric=source_id_coverage", log_text)
        self.assertIn("content_type=screen", log_text)
        self.assertIn("total_case_count=1", log_text)
        self.assertIn("grounded_case_count=0", log_text)
        self.assertIn("source_id_coverage_ratio=0.000000", log_text)
        self.assertNotIn("submitted-control", log_text)
        self.assertNotIn("unknown-id", log_text)

    def test_structured_grounding_metrics_are_aggregate_only(self) -> None:
        cases = [
            valid_test_case(
                id="tc-001",
                title="PRIVATE_CASE_TITLE",
                source_ids=["submitted-control"],
                steps=["PRIVATE_STEP_TEXT"],
                expected_results=["PRIVATE_EXPECTED_TEXT"],
                test_data=[],
            ),
            valid_test_case(
                id="tc-002",
                title="Second private case",
                priority="critical",
                category="negative",
                source_ids=["unknown-id"],
                steps=["Second step."],
                expected_results=["Second result."],
                test_data=[],
            ),
        ]
        for content_type in ("screen", "form"):
            with self.subTest(content_type=content_type):
                self.complete.return_value = provider_result(
                    valid_suite_payload(test_cases=cases)
                )
                structured_content = (
                    {"sections": [{"components": [{"id": "submitted-control"}]}]}
                    if content_type == "screen"
                    else {"sections": [{"fields": [{"id": "submitted-control"}]}]}
                )
                with self.assertLogs(
                    "app.services.ui_test_service",
                    level="INFO",
                ) as logs:
                    response = self.post(valid_request(content_type, structured_content))

                log_text = "\n".join(logs.output)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.complete.call_count, 1)
                self.complete.reset_mock()
                self.assertEqual(
                    [case["source_ids"] for case in response.json()["test_cases"]],
                    [["submitted-control"], []],
                )
                self.assertIn(f"content_type={content_type}", log_text)
                self.assertIn("total_case_count=2", log_text)
                self.assertIn("grounded_case_count=1", log_text)
                self.assertIn("source_id_coverage_ratio=0.500000", log_text)
                for private_value in (
                    "submitted-control",
                    "unknown-id",
                    "PRIVATE_CASE_TITLE",
                    "PRIVATE_STEP_TEXT",
                    "PRIVATE_EXPECTED_TEXT",
                    "test-gemini-api-key",
                ):
                    self.assertNotIn(private_value, log_text)

    def test_requirement_quality_analysis_logs_no_grounding_metric(self) -> None:
        self.complete.return_value = provider_result(
            valid_suite_payload(
                test_cases=[
                    valid_test_case(
                        source_ids=["guessed-id"],
                        test_data=[
                            {
                                "name": "synthetic",
                                "value": "UNIQUE_PRIVATE_FIXTURE",
                                "description": "Synthetic value",
                            }
                        ],
                    )
                ]
            )
        )
        with self.assertLogs("app.services.ui_test_service", level="INFO") as logs:
            response = self.post(
                valid_request("requirement", "Review the submitted workflow.")
            )

        log_text = "\n".join(logs.output)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 1)
        self.assertNotIn("quality_metric=source_id_coverage", log_text)
        self.assertEqual(response.json()["test_cases"][0]["source_ids"], [])
        self.assertEqual(response.json()["test_cases"][0]["test_data"], [])
        self.assertNotIn("UNIQUE_PRIVATE_FIXTURE", log_text)

    def test_low_case_count_warning_is_non_blocking_at_one_and_four(self) -> None:
        for case_count in (1, 4, 5):
            with self.subTest(case_count=case_count):
                self.complete.reset_mock()
                cases = [
                    valid_test_case(id=f"tc-{index + 1:03d}")
                    for index in range(case_count)
                ]
                self.complete.return_value = provider_result(
                    valid_suite_payload(test_cases=cases)
                )
                with self.assertLogs(
                    "app.services.ui_test_service",
                    level="INFO",
                ) as logs:
                    response = self.post()

                log_text = "\n".join(logs.output)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.complete.call_count, 1)
                self.assertEqual(len(response.json()["test_cases"]), case_count)
                if case_count < 5:
                    self.assertIn("quality_warning=low_case_count", log_text)
                    self.assertIn(f"case_count={case_count}", log_text)
                else:
                    self.assertNotIn("quality_warning=low_case_count", log_text)

    def test_summary_is_rebuilt_from_cases_not_model_counts(self) -> None:
        second_case = valid_test_case(
            id="tc-002",
            category="negative",
            priority="critical",
            source_ids=[],
        )
        wrong_summary = {
            key: 99
            for key in valid_suite_payload()["summary"]
        }
        self.complete.return_value = provider_result(
            valid_suite_payload(
                summary=wrong_summary,
                test_cases=[valid_test_case(), second_case],
            )
        )
        response = self.post()
        self.assertEqual(response.status_code, 200)
        summary = response.json()["summary"]
        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["high_priority"], 1)
        self.assertEqual(summary["critical_priority"], 1)
        self.assertEqual(summary["positive"], 1)
        self.assertEqual(summary["negative"], 1)

    def test_exact_disclaimer_and_coverage_notes_are_retained(self) -> None:
        self.complete.return_value = provider_result(
            valid_suite_payload(
                coverage_notes=["Coverage note one.", "Coverage note two."]
            )
        )
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["generation_disclaimer"],
            GENERATION_DISCLAIMER,
        )
        self.assertEqual(
            response.json()["coverage_notes"],
            [
                "Coverage note one.",
                "Coverage note two.",
                "All requested focus areas are represented by generated cases or tags.",
            ],
        )

    def test_generation_uses_the_system_prompt_and_json_user_payload(self) -> None:
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertIn("senior frontend QA engineer", self.complete.call_args.args[0])
        self.assertEqual(
            json.loads(self.complete.call_args.args[1])["content_type"],
            "form",
        )

    def test_provider_retry_after_503_returns_success(self) -> None:
        self.complete.side_effect = [
            provider_failure(LLMTemporaryProviderError, status=503),
            provider_result(valid_suite_payload()),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_http_408_500_502_and_504_retry_once(self) -> None:
        for status in (408, 500, 502, 504):
            with self.subTest(status=status):
                self.complete.reset_mock()
                self.complete.side_effect = [
                    provider_failure(LLMTemporaryProviderError, status=status),
                    provider_result(valid_suite_payload()),
                ]
                response = self.post()
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.complete.call_count, 2)

    def test_provider_retry_after_429_returns_success(self) -> None:
        self.complete.side_effect = [
            provider_failure(LLMRateLimitError, status=429),
            provider_result(valid_suite_payload()),
        ]
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_empty_suite_remains_invalid_after_bounded_repair(self) -> None:
        empty_suite = valid_suite_payload(test_cases=[])
        self.complete.side_effect = [
            provider_result(empty_suite),
            provider_result(empty_suite),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def test_provider_timeout_retries_once(self) -> None:
        self.complete.side_effect = [
            provider_failure(LLMTimeoutError),
            provider_result(valid_suite_payload()),
        ]
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_provider_connection_failure_retries_once(self) -> None:
        self.complete.side_effect = [
            provider_failure(LLMConnectionError),
            provider_result(valid_suite_payload()),
        ]
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_retry_after_is_capped_at_five_seconds(self) -> None:
        self.complete.side_effect = [
            provider_failure(
                LLMRateLimitError,
                status=429,
                retry_after="999",
            ),
            provider_result(valid_suite_payload()),
        ]
        self.assertEqual(self.post().status_code, 200)
        self.sleep.assert_called_once_with(5.0)

    def test_http_date_retry_after_is_honored_and_logged_safely(self) -> None:
        self.complete.side_effect = [
            provider_failure(
                LLMRateLimitError,
                status=429,
                retry_after="Wed, 21 Oct 2099 07:28:00 GMT",
            ),
            provider_result(valid_suite_payload()),
        ]
        with self.assertLogs("app.services.ui_test_service", level="INFO") as logs:
            response = self.post()
        self.assertEqual(response.status_code, 200)
        self.sleep.assert_called_once_with(5.0)
        self.assertIn("retry_after=20991021T072800Z", "\n".join(logs.output))

    def test_authentication_error_does_not_retry(self) -> None:
        self.complete.side_effect = provider_failure(LLMAuthenticationError, status=401)
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 1)

    def test_model_not_found_does_not_retry(self) -> None:
        self.complete.side_effect = provider_failure(LLMModelNotFoundError, status=404)
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 1)

    def test_permanent_bad_request_does_not_retry(self) -> None:
        self.complete.side_effect = provider_failure(LLMBadRequestError, status=400)
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 1)

    def test_empty_provider_output_is_repaired(self) -> None:
        self.complete.side_effect = [
            provider_result(""),
            provider_result(valid_suite_payload()),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.assertIn("Required UITestSuiteResponse", self.complete.call_args.args[1])

    def test_malformed_provider_json_is_repaired(self) -> None:
        self.complete.side_effect = [
            provider_result("{malformed"),
            provider_result(valid_suite_payload()),
        ]
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_schema_invalid_provider_json_is_repaired(self) -> None:
        invalid = valid_suite_payload(
            test_cases=[valid_test_case(category="unsupported")]
        )
        self.complete.side_effect = [
            provider_result(invalid),
            provider_result(valid_suite_payload()),
        ]
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_invalid_repair_returns_safe_502(self) -> None:
        self.complete.side_effect = [
            provider_result("{invalid"),
            provider_result("{still-invalid"),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(
            response.json()["detail"],
            "The AI returned an invalid UI test suite.",
        )
        self.assertEqual(self.complete.call_count, 2)

    def test_retry_followed_by_invalid_output_does_not_make_third_call(self) -> None:
        self.complete.side_effect = [
            provider_failure(LLMTemporaryProviderError, status=503),
            provider_result("{invalid"),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 2)
        self.assertEqual(
            self.complete.call_args_list[1].args[0],
            UI_TEST_GENERATION_PROMPT,
        )

    def test_no_request_path_exceeds_two_provider_calls(self) -> None:
        self.complete.side_effect = [
            provider_result("{invalid"),
            provider_result("{invalid"),
            provider_result(valid_suite_payload()),
        ]
        self.assertEqual(self.post().status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def test_provider_failures_never_return_deterministic_data(self) -> None:
        self.complete.side_effect = provider_failure(LLMAuthenticationError, status=401)
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("Customer Deposit UI Test Suite", response.text)

    def test_missing_configuration_returns_http_500_without_provider_call(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json()["detail"],
            "UI test generation is not configured.",
        )
        self.complete.assert_not_called()

    def test_request_and_provider_content_are_not_logged(self) -> None:
        private_request = "Private requirement marker Qz927."
        private_output = "PRIVATE_PROVIDER_OUTPUT_Qz927"
        invalid_output = f'{{"text":"{private_request} {private_output}"}}'
        self.complete.side_effect = [
            provider_result(invalid_output),
            provider_result(invalid_output),
        ]
        payload = valid_request("requirement", private_request)
        with self.assertLogs("app.services.ui_test_service", level="INFO") as logs:
            response = self.post(payload)
        log_text = "\n".join(logs.output)
        self.assertEqual(response.status_code, 502)
        self.assertNotIn(private_request, log_text)
        self.assertNotIn(private_output, log_text)
        self.assertNotIn("test-gemini-api-key", log_text)
        repair_content = self.complete.call_args_list[1].args[1]
        self.assertNotIn(private_request, repair_content)
        self.assertNotIn(private_output, log_text)

    def test_test_data_values_and_api_key_are_not_logged(self) -> None:
        output = valid_suite_payload(
            test_cases=[
                valid_test_case(
                    test_data=[
                        {
                            "name": "synthetic-value",
                            "value": "UNIQUE_TEST_DATA_VALUE_99",
                            "description": "Safe synthetic fixture",
                        }
                    ]
                )
            ]
        )
        self.complete.return_value = provider_result(output)
        with self.assertLogs("app.services.ui_test_service", level="INFO") as logs:
            response = self.post()
        self.assertEqual(response.status_code, 200)
        log_text = "\n".join(logs.output)
        self.assertNotIn("UNIQUE_TEST_DATA_VALUE_99", log_text)
        self.assertNotIn("test-gemini-api-key", log_text)

    def test_validation_logs_safe_paths_and_generic_types(self) -> None:
        invalid = valid_suite_payload(
            test_cases=[
                valid_test_case(category="PRIVATE_INVALID_CATEGORY")
            ]
        )
        self.complete.side_effect = [
            provider_result(invalid),
            provider_result(invalid),
        ]
        with self.assertLogs("app.services.ui_test_service", level="WARNING") as logs:
            response = self.post()
        log_text = "\n".join(logs.output)
        self.assertEqual(response.status_code, 502)
        self.assertIn("validation_path=test_cases.0.category", log_text)
        self.assertIn("validation_type=literal_error", log_text)
        self.assertIn(
            "validation_message=Response value is not one of the allowed options.",
            log_text,
        )
        self.assertNotIn("PRIVATE_INVALID_CATEGORY", log_text)

    def test_browser_receives_only_generic_provider_error_details(self) -> None:
        private_output = "private-response-data-731"
        self.complete.side_effect = [
            provider_result(private_output),
            provider_result(private_output),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(
            response.json()["detail"],
            "The AI returned an invalid UI test suite.",
        )
        self.assertNotIn(private_output, response.text)

    def test_repair_prompt_excludes_user_input_and_full_system_prompt(self) -> None:
        requirement = "Confidential requirement marker Rq8391."
        invalid_output = json.dumps({"echo": requirement, "wrong": True})
        self.complete.side_effect = [
            provider_result(invalid_output),
            provider_result(valid_suite_payload()),
        ]
        response = self.post(valid_request("requirement", requirement))
        self.assertEqual(response.status_code, 200)
        repair_system, repair_content = self.complete.call_args_list[1].args
        self.assertNotEqual(repair_system, UI_TEST_GENERATION_PROMPT)
        self.assertNotIn(requirement, repair_content)
        self.assertIn("Required UITestSuiteResponse", repair_content)

    def test_short_submitted_values_are_redacted_from_repair_prompt(self) -> None:
        self.complete.side_effect = [
            provider_result('{"echo":"xy"}'),
            provider_result(valid_suite_payload()),
        ]
        response = self.post(valid_request("form", {"field": "xy"}))
        self.assertEqual(response.status_code, 200)
        repair_content = self.complete.call_args_list[1].args[1]
        self.assertNotIn('"echo":"xy"', repair_content)

    def test_repair_invalid_output_is_truncated_to_four_thousand_characters(self) -> None:
        invalid_output = '{"invalid":"' + "z" * 5000 + '"}'
        self.complete.side_effect = [
            provider_result(invalid_output),
            provider_result(valid_suite_payload()),
        ]
        self.assertEqual(self.post().status_code, 200)
        repair_content = self.complete.call_args_list[1].args[1]
        self.assertGreater(repair_content.count("z"), 3900)
        self.assertLessEqual(repair_content.count("z"), 4000)

    def test_natural_execution_outcome_words_do_not_trigger_repair(self) -> None:
        invalid = valid_suite_payload(
            test_cases=[valid_test_case(title="This test passed.")]
        )
        self.complete.return_value = provider_result(invalid)
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["test_cases"][0]["title"], "This test passed.")
        self.assertEqual(self.complete.call_count, 1)

    def test_unsafe_step_output_is_repaired_once(self) -> None:
        invalid = valid_suite_payload()
        invalid["test_cases"][0]["steps"] = [
            "pytest tests/test_ui_test_api.py"
        ]
        self.complete.side_effect = [
            provider_result(invalid),
            provider_result(valid_suite_payload()),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

        repair_system, repair_content = self.complete.call_args_list[1].args
        self.assertIn("test-runner syntax", repair_system)
        self.assertIn("Steps must describe user actions only", repair_content)

    def test_safe_value_error_diagnostic_does_not_log_step_text(self) -> None:
        private_step = "rm -rf /SECRET_TEST_VALUE"
        invalid = valid_suite_payload()
        invalid["test_cases"][0]["steps"] = [private_step]
        self.complete.side_effect = [
            provider_result(invalid),
            provider_result(invalid),
        ]

        with self.assertLogs(
            "app.services.ui_test_service",
            level="WARNING",
        ) as logs:
            response = self.post()

        log_text = "\n".join(logs.output)
        self.assertEqual(response.status_code, 502)
        self.assertIn("validation_path=test_cases.0.steps", log_text)
        self.assertIn("validation_type=value_error", log_text)
        self.assertNotIn(private_step, log_text)
        self.assertNotIn("SECRET_TEST_VALUE", log_text)

    def test_other_use_case_routes_remain_available(self) -> None:
        paths = self.client.get("/openapi.json").json()["paths"]
        for path in (
            "/wireframe/generate",
            "/api/v1/use-cases/uc02/generate",
            "/api/v1/use-cases/uc03/generate",
            "/api/v1/use-cases/uc06/review",
            ENDPOINT,
        ):
            with self.subTest(path=path):
                self.assertIn(path, paths)


class UITestPromptTests(unittest.TestCase):
    def test_prompt_contains_test_data_and_step_safety_rules(
        self,
    ) -> None:
        required_phrases = (
            "short, neutral, synthetic placeholders",
            "Do not generate credentials",
            "Steps must describe user actions only",
            "Never use wording that says to run, execute, automate",
            "Never state or imply that a test passed",
            "Expected results describe the behavior that should be observed",
        )

        for phrase in required_phrases:
            with self.subTest(phrase=phrase):
                self.assertIn(
                    phrase,
                    UI_TEST_GENERATION_PROMPT,
                )

    def test_prompt_has_requirement_only_rules(self) -> None:
        self.assertIn(
            "Every test case must use test_data: []",
            UI_TEST_GENERATION_PROMPT,
        )
        self.assertIn(
            "Do not invent fixture values from requirement text",
            UI_TEST_GENERATION_PROMPT,
        )

    def test_prompt_prohibits_invented_calendar_values(self) -> None:
        for phrase in (
            "Prefer test_data: []",
            "Never produce an ISO date",
            "A field being a DatePicker does not authorize invented date values",
            "Select a later date relative to the first selected date",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, UI_TEST_GENERATION_PROMPT)

    def test_prompt_guides_evidence_boundaries_grounding_and_focus(self) -> None:
        required_guidance = (
            "explicitly supported by submitted content",
            "reasonably implied by a submitted component or action",
            "not specified and requiring product confirmation",
            "not applicable",
            "password minimum length or complexity",
            "account-number format",
            "tracking-reference format",
            "postcode format",
            "guest-count limits",
            "room-capacity limits",
            "date ranges not supplied",
            "amount boundaries not supplied",
            "file types or sizes not supplied",
            "product-specific identifiers",
            "ARIA attributes not supplied",
            "focus movement not supplied",
            "status-announcement implementation not supplied",
            "responsive breakpoints not supplied",
            "Confirm the product-defined format before execution.",
            "Verify behavior against the configured minimum and maximum values.",
            "The submitted specification does not define an exact boundary.",
            "Verify the implementation-specific behavior.",
            "Use only IDs exactly present in the submitted JSON.",
            "Never use section IDs",
            "Aim for at least 80% of applicable structured cases",
            "Identify each requested test_focus",
            "functional -> positive category or functional tag",
            "validation -> validation category or validation tag",
            "negative -> negative category or negative tag",
            "boundary -> boundary category or boundary tag",
            "conditional -> conditional category or conditional tag",
            "accessibility -> accessibility category or accessibility tag",
            "responsive -> responsive category or responsive tag",
            "file-upload -> file-upload category or file-upload tag",
            "keyboard -> keyboard category or keyboard tag",
            "status -> status category or status tag",
            "explicit successful workflow",
            "explicit file-upload rules",
            "8-15 distinct cases",
            "approximately 5",
            "Do not duplicate cases to reach a count",
            'Never claim "full coverage"',
        )
        for phrase in required_guidance:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, UI_TEST_GENERATION_PROMPT)


if __name__ == "__main__":
    unittest.main()
