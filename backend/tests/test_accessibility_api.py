import copy
import json
import logging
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
from app.core.config import LLMConfigurationError, LLMConfig, UC6LLMConfig
from app.main import app
from app.prompts.accessibility_prompt import ACCESSIBILITY_REVIEW_PROMPT
from app.schemas.accessibility import (
    REVIEW_DISCLAIMER,
    AccessibilityReviewRequest,
    AccessibilityReviewResponse,
)
from app.services.accessibility_service import (
    AccessibilityService,
    MAX_REPAIR_OUTPUT_CHARACTERS,
    REPAIR_SYSTEM_PROMPT,
)


ENDPOINT = "/api/v1/use-cases/uc06/review"
VALID_REQUIREMENT = "Review the customer deposit form for accessibility."


def valid_response_payload(review_name: str = "Customer Deposit Accessibility Review") -> dict:
    return {
        "review_name": review_name,
        "review_disclaimer": REVIEW_DISCLAIMER,
        "accessibility_score": 74,
        "summary": {"critical": 0, "high": 2, "medium": 3, "low": 1},
        "findings": [
            {
                "id": "a11y-001",
                "severity": "high",
                "category": "instructions",
                "criterion": "WCAG 2.2 - 3.3.2 Labels or Instructions",
                "component_id": "account-number",
                "issue": "The expected account-number format is unclear.",
                "impact": "Users may not know which account-number format to enter.",
                "recommendation": "Add visible, programmatically associated format guidance.",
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
                "issue": "The submission result is not specified as an announced status.",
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
                "recommendation": "Verify one-dimensional reflow without horizontal scrolling.",
            },
            {
                "id": "a11y-006",
                "severity": "low",
                "category": "content",
                "criterion": "WCAG 2.2 - 3.3.2 Labels or Instructions",
                "component_id": "reference-note",
                "issue": "The placeholder combines notes and reference-code concepts.",
                "impact": "Users may be unsure what information belongs in the field.",
                "recommendation": "Separate the concepts or clarify the expected input.",
            },
        ],
        "strengths": [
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
        "reviewed_standards": ["WCAG 2.2"],
    }


def result(content: str, *, model: str = "gemini-test-model") -> LLMCallResult:
    return LLMCallResult(
        content=content,
        model=model,
        duration_seconds=0.01,
        response_character_count=len(content),
        request_id="gemini-uc6-test",
        finish_reason="STOP",
    )


def failure(error_type, *, status=None, retry_after=None):
    return error_type(
        exception_class="MockGeminiError",
        model="gemini-test-model",
        duration_seconds=0.01,
        provider_status=status,
        request_id="gemini-uc6-test",
        retry_after=retry_after,
    )


class AccessibilityRequestTests(unittest.TestCase):
    def test_valid_requirement_is_accepted(self) -> None:
        request = AccessibilityReviewRequest(
            content_type="requirement",
            content=VALID_REQUIREMENT,
        )
        self.assertEqual(request.content, VALID_REQUIREMENT)

    def test_requirement_is_trimmed(self) -> None:
        request = AccessibilityReviewRequest(
            content_type="requirement",
            content=f"  {VALID_REQUIREMENT}  ",
        )
        self.assertEqual(request.content, VALID_REQUIREMENT)

    def test_empty_requirement_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            AccessibilityReviewRequest(content_type="requirement", content="")

    def test_requirement_below_minimum_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            AccessibilityReviewRequest(content_type="requirement", content="123456789")

    def test_requirement_above_maximum_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            AccessibilityReviewRequest(
                content_type="requirement",
                content="x" * 10_001,
            )

    def test_valid_screen_object_is_accepted(self) -> None:
        request = AccessibilityReviewRequest(
            content_type="screen",
            content={"screen_name": "Deposit", "sections": []},
        )
        self.assertEqual(request.content["screen_name"], "Deposit")

    def test_valid_form_object_is_accepted(self) -> None:
        request = AccessibilityReviewRequest(
            content_type="form",
            content={"form_name": "Customer Deposit", "sections": []},
        )
        self.assertEqual(request.content["form_name"], "Customer Deposit")

    def test_empty_object_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            AccessibilityReviewRequest(content_type="form", content={})

    def test_array_is_rejected_for_screen(self) -> None:
        with self.assertRaises(ValidationError):
            AccessibilityReviewRequest(content_type="screen", content=[])

    def test_number_is_rejected_for_form(self) -> None:
        with self.assertRaises(ValidationError):
            AccessibilityReviewRequest(content_type="form", content=4)

    def test_boolean_is_rejected_for_form(self) -> None:
        with self.assertRaises(ValidationError):
            AccessibilityReviewRequest(content_type="form", content=True)

    def test_null_is_rejected_for_form(self) -> None:
        with self.assertRaises(ValidationError):
            AccessibilityReviewRequest(content_type="form", content=None)

    def test_serialized_content_over_limit_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            AccessibilityReviewRequest(
                content_type="form",
                content={"details": "x" * 100_001},
            )

    def test_invalid_content_type_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            AccessibilityReviewRequest(content_type="document", content={"x": 1})


class AccessibilityResponseTests(unittest.TestCase):
    def test_valid_complete_response_is_accepted(self) -> None:
        response = AccessibilityReviewResponse.model_validate(valid_response_payload())
        self.assertEqual(len(response.findings), 6)

    def test_score_below_zero_is_rejected(self) -> None:
        payload = valid_response_payload()
        payload["accessibility_score"] = -1
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_score_above_100_is_rejected(self) -> None:
        payload = valid_response_payload()
        payload["accessibility_score"] = 101
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_invalid_severity_is_rejected(self) -> None:
        payload = valid_response_payload()
        payload["findings"][0]["severity"] = "urgent"
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_invalid_category_is_rejected(self) -> None:
        payload = valid_response_payload()
        payload["findings"][0]["category"] = "visual"
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_invalid_finding_id_is_rejected(self) -> None:
        payload = valid_response_payload()
        payload["findings"][0]["id"] = "A11y_001"
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_invalid_component_id_is_rejected(self) -> None:
        payload = valid_response_payload()
        payload["findings"][0]["component_id"] = "Account_Number"
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_duplicate_finding_ids_are_rejected(self) -> None:
        payload = valid_response_payload()
        payload["findings"][1]["id"] = payload["findings"][0]["id"]
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_duplicate_strength_ids_are_rejected(self) -> None:
        payload = valid_response_payload()
        payload["strengths"][1]["id"] = payload["strengths"][0]["id"]
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_finding_strength_id_overlap_is_rejected(self) -> None:
        payload = valid_response_payload()
        payload["strengths"][0]["id"] = payload["findings"][0]["id"]
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_summary_mismatch_is_rejected(self) -> None:
        payload = valid_response_payload()
        payload["summary"]["high"] = 1
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_empty_findings_with_nonzero_summary_is_rejected(self) -> None:
        payload = valid_response_payload()
        payload["findings"] = []
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_duplicate_reviewed_standards_are_rejected(self) -> None:
        payload = valid_response_payload()
        payload["reviewed_standards"] = ["WCAG 2.2", "WCAG 2.2"]
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_blank_reviewed_standard_is_rejected(self) -> None:
        payload = valid_response_payload()
        payload["reviewed_standards"] = ["   "]
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_more_than_50_findings_is_rejected(self) -> None:
        payload = valid_response_payload()
        original = copy.deepcopy(payload["findings"])
        payload["findings"] = [
            {**original[index % len(original)], "id": f"finding-{index:03d}"}
            for index in range(51)
        ]
        payload["summary"] = {"critical": 0, "high": 17, "medium": 26, "low": 8}
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_more_than_20_strengths_is_rejected(self) -> None:
        payload = valid_response_payload()
        payload["strengths"] = [
            {"id": f"strength-{index:03d}", "category": "labels", "description": "A strength."}
            for index in range(21)
        ]
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)

    def test_wrong_disclaimer_is_rejected(self) -> None:
        payload = valid_response_payload()
        payload["review_disclaimer"] = "Certified WCAG compliant."
        with self.assertRaises(ValidationError):
            AccessibilityReviewResponse.model_validate(payload)


class AccessibilityApiHarness:
    def setUp(self) -> None:
        self.client = TestClient(app)
        env_patcher = patch.dict(
            os.environ,
            {
                "UC6_LLM_PROVIDER": "gemini",
                "UC6_LLM_MAX_OUTPUT_TOKENS": "3000",
                "GEMINI_API_KEY": "private-test-key",
                "GEMINI_MODEL": "configured-uc6-test-model",
                "GEMINI_TIMEOUT_SECONDS": "60",
            },
        )
        env_patcher.start()
        self.addCleanup(env_patcher.stop)
        complete_patcher = patch(
            "app.services.accessibility_service.GeminiClient.complete",
            return_value=result(json.dumps(valid_response_payload())),
        )
        self.complete = complete_patcher.start()
        self.addCleanup(complete_patcher.stop)
        sleep_patcher = patch("app.services.accessibility_service.time.sleep")
        self.sleep = sleep_patcher.start()
        self.addCleanup(sleep_patcher.stop)
        jitter_patcher = patch(
            "app.services.accessibility_service.random.uniform",
            return_value=0.25,
        )
        self.jitter = jitter_patcher.start()
        self.addCleanup(jitter_patcher.stop)

    def post(self, content_type: str = "form", content: object | None = None):
        if content is None:
            content = {"form_name": "Customer Deposit", "sections": []}
        return self.client.post(
            ENDPOINT,
            json={"content_type": content_type, "content": content},
        )


class AccessibilityApiTests(AccessibilityApiHarness, unittest.TestCase):

    def test_uc06_route_is_in_openapi(self) -> None:
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertIn(ENDPOINT, paths)

    def test_valid_request_returns_http_200(self) -> None:
        response = self.post()
        self.assertEqual(response.status_code, 200)

    def test_invalid_request_returns_http_422(self) -> None:
        response = self.post(content={})
        self.assertEqual(response.status_code, 422)

    def test_response_score_is_deterministic_for_finding_severities(self) -> None:
        payload = valid_response_payload()
        payload["findings"] = payload["findings"][:3]
        for finding, severity in zip(
            payload["findings"],
            ("high", "medium", "low"),
        ):
            finding["severity"] = severity
        payload["accessibility_score"] = 1
        payload["summary"] = {"critical": 0, "high": 0, "medium": 0, "low": 0}
        expected_strengths = copy.deepcopy(payload["strengths"])
        expected_standards = copy.deepcopy(payload["reviewed_standards"])
        self.complete.return_value = result(json.dumps(payload))

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["accessibility_score"], 80)
        self.assertEqual(response.json()["strengths"], expected_strengths)
        self.assertEqual(response.json()["reviewed_standards"], expected_standards)
        self.assertEqual(self.complete.call_count, 1)

    def test_response_summary_is_deterministic_for_finding_severities(self) -> None:
        payload = valid_response_payload()
        payload["findings"] = payload["findings"][:4]
        for finding, severity in zip(
            payload["findings"],
            ("critical", "medium", "medium", "low"),
        ):
            finding["severity"] = severity
        payload["accessibility_score"] = 99
        payload["summary"] = {"critical": 0, "high": 3, "medium": 0, "low": 0}
        self.complete.return_value = result(json.dumps(payload))

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["summary"],
            {"critical": 1, "high": 0, "medium": 2, "low": 1},
        )
        self.assertEqual(response.json()["accessibility_score"], 61)

    def test_empty_findings_have_full_score_without_certification_claim(self) -> None:
        payload = valid_response_payload()
        payload["findings"] = []
        payload["accessibility_score"] = 0
        payload["summary"] = {"critical": 1, "high": 1, "medium": 1, "low": 1}
        self.complete.return_value = result(json.dumps(payload))

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["summary"], {"critical": 0, "high": 0, "medium": 0, "low": 0})
        self.assertEqual(response.json()["accessibility_score"], 100)
        self.assertEqual(response.json()["review_disclaimer"], REVIEW_DISCLAIMER)
        self.assertNotIn("certified compliant", response.text.casefold())

    def test_accessibility_score_is_clamped_at_zero(self) -> None:
        payload = valid_response_payload()
        payload["findings"] = [
            {**payload["findings"][0], "id": f"critical-{index}", "severity": "critical"}
            for index in range(5)
        ]
        payload["accessibility_score"] = 100
        self.complete.return_value = result(json.dumps(payload))

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["accessibility_score"], 0)

    def test_response_has_six_findings(self) -> None:
        self.assertEqual(len(self.post().json()["findings"]), 6)

    def test_response_has_three_strengths(self) -> None:
        self.assertEqual(len(self.post().json()["strengths"]), 3)

    def test_response_summary_has_expected_counts(self) -> None:
        self.assertEqual(
            self.post().json()["summary"],
            {"critical": 0, "high": 2, "medium": 3, "low": 1},
        )

    def test_response_includes_required_disclaimer(self) -> None:
        self.assertEqual(self.post().json()["review_disclaimer"], REVIEW_DISCLAIMER)

    def test_response_lists_wcag_22(self) -> None:
        self.assertEqual(self.post().json()["reviewed_standards"], ["WCAG 2.2"])

    def test_uc01_uc02_and_uc03_routes_remain_available(self) -> None:
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertIn("/wireframe/generate", paths)
        self.assertIn("/api/v1/use-cases/uc02/generate", paths)
        self.assertIn("/api/v1/use-cases/uc03/generate", paths)

    def test_valid_gemini_json_is_validated_and_uses_uc6_token_limit(self) -> None:
        response = self.post()

        self.assertEqual(response.status_code, 200)
        AccessibilityReviewResponse.model_validate(response.json())
        self.assertEqual(self.complete.call_count, 1)
        self.assertEqual(self.complete.call_args.kwargs["max_output_tokens"], 3000)
        self.assertIn("senior accessibility reviewer", self.complete.call_args.args[0])

    def test_screen_and_form_are_serialized_as_objects(self) -> None:
        examples = (
            (
                "requirement",
                "Review the warehouse inventory adjustment workflow.",
            ),
            ("screen", {"screen_name": "Flight disruption", "components": []}),
            ("form", {"form_name": "Equipment maintenance", "sections": []}),
        )
        for content_type, content in examples:
            with self.subTest(content_type=content_type):
                self.complete.reset_mock()
                self.post(content_type=content_type, content=content)
                provider_payload = json.loads(self.complete.call_args.args[1])
                self.assertEqual(provider_payload["content_type"], content_type)
                self.assertEqual(provider_payload["content"], content)
                self.assertIsInstance(
                    provider_payload["content"],
                    str if content_type == "requirement" else dict,
                )

    def test_different_inputs_can_return_different_reviews(self) -> None:
        self.complete.side_effect = [
            result(json.dumps(valid_response_payload("Warehouse Inventory Review"))),
            result(json.dumps(valid_response_payload("Flight Disruption Review"))),
        ]

        warehouse = self.post(
            content_type="requirement",
            content="Review warehouse inventory adjustments for accessibility.",
        )
        flight = self.post(
            content_type="screen",
            content={"screen_name": "Flight disruption", "components": []},
        )

        self.assertEqual(warehouse.json()["review_name"], "Warehouse Inventory Review")
        self.assertEqual(flight.json()["review_name"], "Flight Disruption Review")
        self.assertNotEqual(
            warehouse.json()["review_name"],
            "Customer Deposit Accessibility Review",
        )
        self.assertEqual(self.complete.call_count, 2)

    def test_provider_failure_never_returns_fixed_review(self) -> None:
        self.complete.side_effect = failure(LLMAuthenticationError, status=403)
        response = self.post(
            content_type="requirement",
            content="Review warehouse inventory adjustments for accessibility.",
        )

        self.assertEqual(response.status_code, 502)
        self.assertNotIn("Customer Deposit Accessibility Review", response.text)
        self.assertEqual(self.complete.call_count, 1)


class AccessibilityConfigurationTests(unittest.TestCase):
    def test_uc6_defaults_to_gemini_and_configurable_token_ceiling(self) -> None:
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "private-test-key"},
            clear=True,
        ):
            config = UC6LLMConfig.from_env()

        self.assertEqual(config.provider, "gemini")
        self.assertEqual(config.model, "gemini-flash-lite-latest")
        self.assertEqual(config.timeout_seconds, 60)
        self.assertEqual(config.max_output_tokens, 3000)

        with patch.dict(
            os.environ,
            {
                "UC6_LLM_MAX_OUTPUT_TOKENS": "2400",
                "GEMINI_API_KEY": "private-test-key",
                "GEMINI_MODEL": "configured-uc6-model",
                "GEMINI_TIMEOUT_SECONDS": "45",
            },
            clear=True,
        ):
            config = UC6LLMConfig.from_env()

        self.assertEqual(config.max_output_tokens, 2400)
        self.assertEqual(config.model, "configured-uc6-model")
        self.assertEqual(config.timeout_seconds, 45)

    def test_gemini_key_is_required_without_exposing_value(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(LLMConfigurationError) as raised:
                UC6LLMConfig.from_env()

        self.assertEqual(str(raised.exception), "GEMINI_API_KEY is not configured")

    def test_unsupported_uc6_providers_are_rejected(self) -> None:
        for provider in ("groq", "openai", "", "unknown"):
            with self.subTest(provider=provider):
                with patch.dict(
                    os.environ,
                    {"UC6_LLM_PROVIDER": provider, "GEMINI_API_KEY": "test-key"},
                    clear=True,
                ):
                    with self.assertRaises(LLMConfigurationError):
                        UC6LLMConfig.from_env()

    def test_invalid_uc6_limits_and_model_are_rejected(self) -> None:
        cases = (
            {"UC6_LLM_MAX_OUTPUT_TOKENS": "0"},
            {"UC6_LLM_MAX_OUTPUT_TOKENS": "invalid"},
            {"GEMINI_TIMEOUT_SECONDS": "nan"},
            {"GEMINI_TIMEOUT_SECONDS": "0"},
            {"GEMINI_MODEL": " "},
        )
        for overrides in cases:
            with self.subTest(overrides=overrides):
                environment = {"GEMINI_API_KEY": "test-key", **overrides}
                with patch.dict(os.environ, environment, clear=True):
                    with self.assertRaises(LLMConfigurationError):
                        UC6LLMConfig.from_env()

    def test_uc1_groq_config_does_not_need_uc6_or_gemini_settings(self) -> None:
        with patch.dict(
            os.environ,
            {
                "LLM_API_KEY": "groq-test-key",
                "LLM_MODEL": "qwen/qwen3.8-27b",
                "UC6_LLM_PROVIDER": "",
                "GEMINI_API_KEY": "",
            },
            clear=True,
        ):
            config = LLMConfig.from_env()

        self.assertEqual(config.model, "qwen/qwen3.8-27b")
        self.assertEqual(config.max_output_tokens, 700)


class AccessibilityNormalizationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.request = AccessibilityReviewRequest(
            content_type="form",
            content={
                "sections": [
                    {
                        "fields": [
                            {"id": "account-number"},
                            {"id": "deposit-amount"},
                        ]
                    }
                ],
                "actions": [{"id": "submit-deposit"}, {"id": "cancel"}],
            },
        )

    def normalized(self, payload: dict) -> dict:
        return AccessibilityService.normalize_payload(payload, self.request)

    def test_strings_are_trimmed_and_unknown_keys_removed_at_every_level(self) -> None:
        payload = valid_response_payload("  Trimmed review  ")
        payload["extra_top"] = "ignored"
        payload["summary"]["extra_summary"] = 1
        payload["findings"][0]["extra_finding"] = "ignored"
        payload["strengths"][0]["extra_strength"] = "ignored"
        payload["findings"][0]["issue"] = "  Account label needs clarification.  "
        payload["strengths"][0]["description"] = "  Visible label.  "

        normalized = self.normalized(payload)

        self.assertEqual(normalized["review_name"], "Trimmed review")
        self.assertEqual(normalized["findings"][0]["issue"], "Account label needs clarification.")
        self.assertEqual(normalized["strengths"][0]["description"], "Visible label.")
        self.assertNotIn("extra_top", normalized)
        self.assertNotIn("extra_summary", normalized["summary"])
        self.assertNotIn("extra_finding", normalized["findings"][0])
        self.assertNotIn("extra_strength", normalized["strengths"][0])

    def test_aliases_and_ids_are_normalized(self) -> None:
        payload = valid_response_payload()
        payload["findings"][0].update(
            {
                "id": " A11Y 001 ",
                "severity": " URGENT ",
                "category": " FORM ",
                "component_id": " Account Number ",
            }
        )
        payload["strengths"][0].update(
            {"id": " Strength 001 ", "category": " Semantic "}
        )

        normalized = self.normalized(payload)

        self.assertEqual(normalized["findings"][0]["id"], "a11y-001")
        self.assertEqual(normalized["findings"][0]["severity"], "critical")
        self.assertEqual(normalized["findings"][0]["category"], "forms")
        self.assertEqual(normalized["findings"][0]["component_id"], "account-number")
        self.assertEqual(normalized["strengths"][0]["id"], "strength-001")
        self.assertEqual(normalized["strengths"][0]["category"], "semantics")

    def test_all_supported_aliases_normalize(self) -> None:
        payload = valid_response_payload()
        for finding, severity in zip(
            payload["findings"],
            ("urgent", "major", "moderate", "minor", "medium", "low"),
        ):
            finding["severity"] = severity
        categories = ("form", "label", "error", "instruction", "response", "semantic")
        for finding, category in zip(payload["findings"], categories):
            finding["category"] = category

        normalized = self.normalized(payload)

        self.assertEqual(
            [finding["severity"] for finding in normalized["findings"]],
            ["critical", "high", "medium", "low", "medium", "low"],
        )
        self.assertEqual(
            [finding["category"] for finding in normalized["findings"]],
            ["forms", "labels", "errors", "instructions", "responsive", "semantics"],
        )

    def test_blank_optional_component_and_example_fix_become_none(self) -> None:
        payload = valid_response_payload()
        payload["findings"][0]["component_id"] = "  "
        payload["findings"][0]["example_fix"] = "  "

        normalized = self.normalized(payload)

        self.assertIsNone(normalized["findings"][0]["component_id"])
        self.assertIsNone(normalized["findings"][0]["example_fix"])

    def test_nonmatching_component_ids_are_not_fabricated(self) -> None:
        payload = valid_response_payload()
        payload["findings"][0]["component_id"] = "unsubmitted-control"

        normalized = self.normalized(payload)

        self.assertIsNone(normalized["findings"][0]["component_id"])

    def test_requirement_reviews_omit_component_ids(self) -> None:
        requirement = AccessibilityReviewRequest(
            content_type="requirement",
            content="Review a responsive customer registration experience.",
        )
        payload = valid_response_payload()

        normalized = AccessibilityService.normalize_payload(payload, requirement)

        self.assertTrue(
            all(finding.get("component_id") is None for finding in normalized["findings"])
        )

    def test_standards_are_trimmed_deduplicated_and_ordered(self) -> None:
        payload = valid_response_payload()
        payload["reviewed_standards"] = [
            " WCAG 2.2 ",
            "wcag 2.2",
            " ",
            "Section 508",
            "WCAG 2.2",
        ]

        normalized = self.normalized(payload)

        self.assertEqual(normalized["reviewed_standards"], ["WCAG 2.2", "Section 508"])

    def test_finding_and_strength_order_is_preserved(self) -> None:
        payload = valid_response_payload()
        payload["findings"].reverse()
        payload["strengths"].reverse()

        normalized = self.normalized(payload)

        self.assertEqual(
            [finding["id"] for finding in normalized["findings"]],
            [finding["id"] for finding in payload["findings"]],
        )
        self.assertEqual(
            [strength["id"] for strength in normalized["strengths"]],
            [strength["id"] for strength in payload["strengths"]],
        )

    def test_unsupported_and_inconsistent_values_are_not_rewritten(self) -> None:
        mutations = (
            lambda payload: payload["findings"][0].update(severity="blocker"),
            lambda payload: payload["findings"][0].update(category="visual"),
            lambda payload: payload["summary"].update(high=1),
            lambda payload: payload.update(accessibility_score=101),
            lambda payload: payload["findings"][1].update(
                id=payload["findings"][0]["id"]
            ),
            lambda payload: payload["strengths"][0].update(
                id=payload["findings"][0]["id"]
            ),
        )
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                payload = valid_response_payload()
                mutate(payload)
                normalized = self.normalized(payload)
                with self.assertRaises(ValidationError):
                    AccessibilityReviewResponse.model_validate(normalized)


class AccessibilityReliabilityTests(AccessibilityApiHarness, unittest.TestCase):
    def assert_retry_succeeds(self, first_failure) -> None:
        self.complete.side_effect = [
            first_failure,
            result(json.dumps(valid_response_payload("Retried Accessibility Review"))),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["review_name"], "Retried Accessibility Review")
        self.assertEqual(self.complete.call_count, 2)

    def test_temporary_provider_failures_retry_once(self) -> None:
        errors = [
            failure(LLMTemporaryProviderError, status=status, retry_after="0")
            for status in (408, 500, 502, 503, 504)
        ] + [
            failure(LLMRateLimitError, status=429, retry_after="0"),
            failure(LLMTimeoutError),
            failure(LLMConnectionError),
        ]
        for provider_error in errors:
            with self.subTest(error=type(provider_error).__name__, status=provider_error.provider_status):
                self.complete.reset_mock()
                self.sleep.reset_mock()
                self.assert_retry_succeeds(provider_error)
                expected_delay = (
                    2.25
                    if isinstance(provider_error, (LLMTimeoutError, LLMConnectionError))
                    else 0.0
                )
                self.sleep.assert_called_once_with(expected_delay)

    def test_bounded_retry_after_is_honored_and_out_of_range_is_capped(self) -> None:
        self.complete.side_effect = [
            failure(LLMTemporaryProviderError, status=503, retry_after="3"),
            result(json.dumps(valid_response_payload())),
        ]
        self.assertEqual(self.post().status_code, 200)
        self.sleep.assert_called_once_with(3.0)

        self.complete.reset_mock()
        self.sleep.reset_mock()
        self.complete.side_effect = [
            failure(LLMTemporaryProviderError, status=503, retry_after="30"),
            result(json.dumps(valid_response_payload())),
        ]
        self.assertEqual(self.post().status_code, 200)
        self.assertGreaterEqual(self.sleep.call_args.args[0], 2.0)
        self.assertLessEqual(self.sleep.call_args.args[0], 2.5)

    def test_permanent_provider_errors_do_not_retry(self) -> None:
        errors = (
            (failure(LLMAuthenticationError, status=401), 502),
            (failure(LLMAuthenticationError, status=403), 502),
            (failure(LLMModelNotFoundError, status=404), 502),
            (failure(LLMBadRequestError, status=400), 502),
        )
        for provider_error, expected_status in errors:
            with self.subTest(error=type(provider_error).__name__, status=provider_error.provider_status):
                self.complete.reset_mock()
                self.complete.side_effect = provider_error
                response = self.post()
                self.assertEqual(response.status_code, expected_status)
                self.assertEqual(self.complete.call_count, 1)
        self.sleep.assert_not_called()

    def test_temporary_exhaustion_and_timeout_map_to_safe_statuses(self) -> None:
        for provider_error, expected_status in (
            (failure(LLMTemporaryProviderError, status=503), 503),
            (failure(LLMTemporaryProviderError, status=408), 504),
            (failure(LLMTimeoutError), 504),
        ):
            with self.subTest(error=type(provider_error).__name__, status=provider_error.provider_status):
                self.complete.reset_mock()
                self.complete.side_effect = [provider_error, provider_error]
                response = self.post()
                self.assertEqual(response.status_code, expected_status)
                self.assertEqual(self.complete.call_count, 2)

    def test_empty_malformed_and_schema_invalid_output_are_repaired_once(self) -> None:
        schema_invalid = valid_response_payload()
        del schema_invalid["findings"][0]["issue"]
        invalid_outputs = ("", "not-json", json.dumps(schema_invalid))
        for invalid_output in invalid_outputs:
            with self.subTest(invalid_output=invalid_output[:20]):
                self.complete.reset_mock()
                self.complete.side_effect = [
                    result(invalid_output),
                    result(json.dumps(valid_response_payload("Repaired Review"))),
                ]
                response = self.post()
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["review_name"], "Repaired Review")
                self.assertEqual(self.complete.call_count, 2)
                self.assertEqual(
                    self.complete.call_args_list[1].args[0],
                    REPAIR_SYSTEM_PROMPT,
                )

    def test_invalid_repair_returns_502_without_a_third_call(self) -> None:
        self.complete.side_effect = [result(""), result("invalid repair")]

        response = self.post()

        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def test_unsupported_finding_severity_fails_after_one_repair(self) -> None:
        invalid = valid_response_payload()
        invalid["findings"][0]["severity"] = "blocker"
        invalid_output = json.dumps(invalid)
        self.complete.side_effect = [result(invalid_output), result(invalid_output)]

        response = self.post()

        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def test_retry_then_invalid_output_does_not_start_a_third_call(self) -> None:
        self.complete.side_effect = [
            failure(LLMTemporaryProviderError, status=503, retry_after="0"),
            result("not-json"),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def test_repair_request_excludes_input_prompt_and_truncates_invalid_output(self) -> None:
        private_requirement = "Private inventory adjustment requirement."
        invalid_output = "x" * (MAX_REPAIR_OUTPUT_CHARACTERS + 900)
        self.complete.side_effect = [result(invalid_output), result("invalid repair")]

        response = self.post("requirement", private_requirement)

        self.assertEqual(response.status_code, 502)
        repair_system, repair_user = self.complete.call_args_list[1].args
        self.assertEqual(repair_system, REPAIR_SYSTEM_PROMPT)
        self.assertNotIn(private_requirement, repair_user)
        self.assertNotIn(ACCESSIBILITY_REVIEW_PROMPT, repair_user)
        self.assertIn("x" * MAX_REPAIR_OUTPUT_CHARACTERS, repair_user)
        self.assertNotIn("x" * (MAX_REPAIR_OUTPUT_CHARACTERS + 1), repair_user)
        self.assertEqual(self.complete.call_count, 2)


class AccessibilitySafetyTests(AccessibilityApiHarness, unittest.TestCase):
    def test_review_prompt_requires_broad_evidence_sensitive_coverage(self) -> None:
        for phrase in (
            "1. Structure and headings",
            "2. Labels and instructions",
            "3. Required fields",
            "4. Validation and error identification",
            "5. Error-correction suggestions",
            "6. Choice controls and option clarity",
            "7. Keyboard requirements",
            "8. Focus visibility and post-action focus",
            "9. Status and result announcements",
            "10. Semantic component selection",
            "11. Responsive reflow",
            "12. Color contrast when colors are supplied",
            "Do not stop after one finding",
            "a grounded accessibility finding",
            "a supported strength",
            "a behavior that is not specified",
            "a behavior that cannot be verified from static content",
            "a conclusion that the area is not applicable",
            "The requirement does not specify",
            "The structured specification does not define",
            "For financial confirmation flows",
            "Amount format and range instructions",
            "Currency clarity",
            "Available-balance presentation",
            "Required-field error association",
            "Review-step clarity",
            "Confirmation and cancellation behavior",
            "Success or failure announcement",
            "keyboard behavior was tested",
            "focus behavior was observed",
            "screen-reader output was tested",
            "responsive behavior was tested",
            "contrast failure unless reliably calculated",
            "Do not claim WCAG conformance or certification",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, ACCESSIBILITY_REVIEW_PROMPT)

    def test_logs_and_browser_errors_exclude_sensitive_input_output_and_key(self) -> None:
        private_requirement = "Private business details for account 93817."
        private_output = json.dumps({"review_name": "PRIVATE_MODEL_OUTPUT_9472"})
        self.complete.side_effect = [result(private_output), result(private_output)]

        with self.assertLogs(
            "app.services.accessibility_service",
            level="WARNING",
        ) as captured:
            response = self.post("requirement", private_requirement)

        logs = "\n".join(captured.output)
        self.assertEqual(response.status_code, 502)
        for sensitive_value in (
            private_requirement,
            private_output,
            "private-test-key",
            "PRIVATE_MODEL_OUTPUT_9472",
        ):
            self.assertNotIn(sensitive_value, logs)
            self.assertNotIn(sensitive_value, response.text)
        self.assertIn("use_case_id=uc06", logs)
        self.assertIn("validation_path=payload", logs)
        self.assertIn("validation_type=normalization_error", logs)
        self.assertIn("validation_message=Payload normalization failed.", logs)

    def test_structured_input_is_not_logged_on_validation_failure(self) -> None:
        private_content = {"private_identifier": "SENSITIVE_STRUCTURED_VALUE_238"}
        self.complete.side_effect = [result("{}"), result("{}")]

        with self.assertLogs(
            "app.services.accessibility_service",
            level="WARNING",
        ) as captured:
            response = self.post("form", private_content)

        self.assertEqual(response.status_code, 502)
        self.assertNotIn("SENSITIVE_STRUCTURED_VALUE_238", "\n".join(captured.output))
        self.assertNotIn("SENSITIVE_STRUCTURED_VALUE_238", response.text)

    def test_configuration_error_does_not_expose_api_key(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            with self.assertLogs(
                "app.services.accessibility_service",
                level="WARNING",
            ) as captured:
                response = self.post()

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private-test-key", "\n".join(captured.output))
        self.assertNotIn("private-test-key", response.text)


if __name__ == "__main__":
    unittest.main()