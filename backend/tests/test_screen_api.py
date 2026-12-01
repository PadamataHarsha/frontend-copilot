import json
import os
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.clients.llm_client import (
    LLMAuthenticationError,
    LLMBadRequestError,
    LLMCallResult,
    LLMGenerationBadRequestError,
    LLMModelNotFoundError,
    LLMRateLimitError,
    LLMTemporaryProviderError,
    LLMTimeoutError,
)
from app.core.config import LLMConfigurationError
from app.main import app
from app.prompts.screen_prompt import SYSTEM_PROMPT
from app.schemas.screen import (
    DesignTokens,
    ScreenComponent,
    ScreenRequest,
    ScreenResponse,
    ScreenSection,
)
from app.services.screen_service import ScreenService

REQUIREMENT = (
    "Create a transfer screen with account selection, amount, and confirmation."
)
ENDPOINT = "/api/v1/use-cases/uc02/generate"


def valid_payload() -> dict:
    return {
        "screen_name": "Fund Transfer",
        "screen_description": "Move funds between eligible accounts.",
        "layout": {
            "type": "single-column",
            "max_width": "960px",
            "section_gap": "24px",
        },
        "sections": [
            {
                "id": "transfer-details",
                "title": "Transfer details",
                "description": "Choose accounts and enter transfer information.",
                "layout": "two-column",
                "components": [
                    {
                        "id": "source-account",
                        "type": "Select",
                        "label": "From account",
                        "placeholder": "Choose an account",
                        "value": None,
                        "required": True,
                        "options": ["Checking", "Savings"],
                        "variant": None,
                    },
                    {
                        "id": "transfer-amount",
                        "type": "NumberInput",
                        "label": "Transfer amount",
                        "placeholder": "Enter amount",
                        "value": None,
                        "required": True,
                        "options": [],
                        "variant": None,
                    },
                ],
            },
            {
                "id": "review-actions",
                "title": "Review and confirm",
                "description": "Review the details before confirming.",
                "layout": "single-column",
                "components": [
                    {
                        "id": "transfer-summary",
                        "type": "SummaryCard",
                        "label": "Transfer summary",
                        "placeholder": None,
                        "value": "Summary appears here",
                        "required": False,
                        "options": [],
                        "variant": None,
                    },
                    {
                        "id": "confirm-transfer",
                        "type": "Button",
                        "label": "Confirm transfer",
                        "placeholder": None,
                        "value": None,
                        "required": False,
                        "options": [],
                        "variant": "primary",
                    },
                    {
                        "id": "cancel-transfer",
                        "type": "Button",
                        "label": "Cancel",
                        "placeholder": None,
                        "value": None,
                        "required": False,
                        "options": [],
                        "variant": "secondary",
                    },
                ],
            },
        ],
        "design_tokens": {
            "primary_color": "#2563EB",
            "background_color": "#F8FAFC",
            "surface_color": "#FFFFFF",
            "text_color": "#0F172A",
            "muted_text_color": "#64748B",
            "border_color": "#CBD5E1",
            "border_radius": "12px",
            "spacing_unit": "8px",
            "font_family": "Inter, system-ui, sans-serif",
        },
        "responsive_rules": [
            {
                "breakpoint": "768px",
                "behavior": "Stack the account fields and actions vertically.",
            }
        ],
    }


def result(content: str) -> LLMCallResult:
    return LLMCallResult(
        content=content,
        model="qwen/qwen3.8-27b",
        duration_seconds=0.01,
        response_character_count=len(content),
        request_id="req-screen-test",
        finish_reason="stop",
    )


def failure(error_type, *, status=None, retry_after=None):
    return error_type(
        exception_class="MockProviderError",
        model="qwen/qwen3.8-27b",
        duration_seconds=0.01,
        provider_status=status,
        request_id="req-screen-test",
        retry_after=retry_after,
    )


def response_json(payload: dict) -> str:
    return json.dumps(payload)


class ScreenSchemaTests(unittest.TestCase):
    def test_requirement_is_trimmed(self) -> None:
        request = ScreenRequest(requirement=f"  {REQUIREMENT}  ")
        self.assertEqual(request.requirement, REQUIREMENT)

    def test_empty_requirement_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            ScreenRequest(requirement="")

    def test_whitespace_requirement_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            ScreenRequest(requirement=" " * 12)

    def test_short_requirement_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            ScreenRequest(requirement="Too short")

    def test_requirement_over_10000_characters_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            ScreenRequest(requirement="x" * 10_001)

    def test_invalid_hex_color_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            DesignTokens(primary_color="blue")

    def test_duplicate_component_ids_are_rejected_within_section(self) -> None:
        with self.assertRaises(ValidationError):
            ScreenSection(
                id="details",
                title="Details",
                components=[
                    ScreenComponent(
                        id="amount",
                        type="NumberInput",
                        label="Amount",
                    ),
                    ScreenComponent(
                        id="amount",
                        type="TextInput",
                        label="Remarks",
                    ),
                ],
            )

    def test_duplicate_section_ids_are_rejected(self) -> None:
        section = ScreenSection(
            id="details",
            title="Details",
            components=[
                ScreenComponent(
                    id="amount",
                    type="NumberInput",
                    label="Amount",
                )
            ],
        )
        with self.assertRaises(ValidationError):
            ScreenResponse(
                screen_name="Transfer",
                screen_description="Transfer funds.",
                layout={
                    "type": "single-column",
                    "max_width": "960px",
                    "section_gap": "24px",
                },
                sections=[section, section.model_copy(update={"title": "Other"})],
                design_tokens=DesignTokens(),
            )


class ScreenApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        provider_env = patch.dict(
            os.environ,
            {
                "UC2_LLM_PROVIDER": "groq",
                "LLM_MODEL": "qwen/qwen3.8-27b",
            },
        )
        provider_env.start()
        self.addCleanup(provider_env.stop)
        patcher = patch(
            "app.services.screen_service.LLMClient.complete",
            return_value=result(response_json(valid_payload())),
        )
        self.complete = patcher.start()
        self.addCleanup(patcher.stop)

        sleep_patcher = patch("app.services.screen_service.time.sleep")
        self.sleep = sleep_patcher.start()
        self.addCleanup(sleep_patcher.stop)

    def post(self, requirement: str = REQUIREMENT):
        return self.client.post(ENDPOINT, json={"requirement": requirement})

    def respond_with(self, payload: dict) -> None:
        self.complete.return_value = result(response_json(payload))

    def assert_output_rejected(self, payload: dict) -> None:
        invalid = response_json(payload)
        self.complete.side_effect = [result(invalid), result(invalid)]
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def test_uc02_route_is_in_openapi(self) -> None:
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertIn(ENDPOINT, paths)

    def test_valid_requirement_returns_validated_screen(self) -> None:
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["screen_name"], "Fund Transfer")
        ScreenResponse.model_validate(response.json())

    def test_endpoint_retains_full_screen_contract(self) -> None:
        payload = self.post().json()
        self.assertEqual(payload["sections"][0]["layout"], "two-column")
        self.assertEqual(payload["sections"][0]["components"][0]["options"], ["Checking", "Savings"])
        self.assertEqual(payload["sections"][1]["components"][1]["variant"], "primary")
        self.assertEqual(payload["design_tokens"]["primary_color"], "#2563EB")
        self.assertEqual(payload["responsive_rules"][0]["breakpoint"], "768px")

    def test_trimmed_requirement_is_sent_to_the_provider(self) -> None:
        self.post(f"  {REQUIREMENT}  ")
        self.assertEqual(self.complete.call_args.args[1], REQUIREMENT)

    def test_openai_call_uses_uc2_output_token_ceiling(self) -> None:
        with patch.dict("os.environ", {"UC2_LLM_MAX_OUTPUT_TOKENS": "1800"}):
            self.post()
        self.assertEqual(
            self.complete.call_args.kwargs["max_output_tokens"],
            1800,
        )

    def test_uc2_output_token_ceiling_can_be_configured(self) -> None:
        with patch.dict("os.environ", {"UC2_LLM_MAX_OUTPUT_TOKENS": "2300"}):
            self.post()
        self.assertEqual(
            self.complete.call_args.kwargs["max_output_tokens"],
            2300,
        )

    def test_prompt_includes_durable_screen_constraints(self) -> None:
        for constraint in (
            "Return JSON only",
            "Generate only the requested screen",
            "explicitly requested field, action,",
            "validation, review, history, status, confirmation, cancellation, and result",
            "Never output pipe-separated enum choices",
            "Use lowercase kebab-case IDs",
            "Keep section IDs unique",
            "Keep component IDs unique across the entire screen",
            "Use a maximum of 8 sections and 12 components per section",
            "no more than 6 concise representative options per component",
            "Prefer 3 to 6 sections",
            "Keep screen_description below 160 characters",
            "Keep each section description below 120 characters",
            "Use only the components necessary to represent the requested screen",
            "Keep the response concise",
            "Represent required-field validation with required=true on every applicable",
            "When visible validation feedback is explicitly requested, include an Alert",
            "When status behavior is explicitly requested, include a StatusBadge, Alert,",
            "Card, or Text component representing the status",
            "When success, failure, confirmation, or another result is explicitly",
            "representing that result.",
            "with a separate Button",
            "When a preview value is useful, use neutral text such as:",
            "Selected vehicle",
            "account numbers",
            "references",
            "personal names",
            "fixed dates",
            "balances",
            "monetary amounts",
            "transaction identifiers",
            "Prefer these component types:",
            "Header, Navigation, Sidebar, Breadcrumb, Heading, Text, Card, SummaryCard,",
            "Form, TextInput, NumberInput, EmailInput, PasswordInput, TextArea,",
            "DatePicker, TimePicker, Select, SearchInput, Checkbox, RadioGroup, Toggle,",
            "Button, Table, List, Tabs, Stepper, Alert, Modal, Pagination, StatusBadge,",
            "FileUpload, Divider, Avatar.",
            "Never return React, HTML, CSS, Markdown, explanations, executable code, or",
            "content outside the JSON object.",
        ):
            with self.subTest(constraint=constraint):
                self.assertIn(constraint, SYSTEM_PROMPT)

    def test_empty_requirement_returns_422(self) -> None:
        self.assertEqual(self.post("").status_code, 422)
        self.complete.assert_not_called()

    def test_requirement_shorter_than_ten_characters_returns_422(self) -> None:
        self.assertEqual(self.post("Too short").status_code, 422)
        self.complete.assert_not_called()

    def test_requirement_longer_than_10000_characters_returns_422(self) -> None:
        self.assertEqual(self.post("x" * 10_001).status_code, 422)
        self.complete.assert_not_called()

    def test_missing_uc2_configuration_returns_500(self) -> None:
        self.complete.side_effect = LLMConfigurationError("private config")
        response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private config", response.text)

    def test_empty_screen_name_is_rejected(self) -> None:
        payload = valid_payload()
        payload["screen_name"] = " "
        self.assert_output_rejected(payload)

    def test_empty_screen_description_is_rejected(self) -> None:
        payload = valid_payload()
        payload["screen_description"] = ""
        self.assert_output_rejected(payload)

    def test_no_sections_is_rejected(self) -> None:
        payload = valid_payload()
        payload["sections"] = []
        self.assert_output_rejected(payload)

    def test_more_than_eight_sections_is_rejected(self) -> None:
        payload = valid_payload()
        seed = payload["sections"][0]
        payload["sections"] = []
        for index in range(9):
            section = deepcopy(seed)
            section["id"] = f"section-{index}"
            section["components"][0]["id"] = f"account-{index}"
            payload["sections"].append(section)
        self.assert_output_rejected(payload)

    def test_section_without_components_is_rejected(self) -> None:
        payload = valid_payload()
        payload["sections"][0]["components"] = []
        self.assert_output_rejected(payload)

    def test_more_than_twelve_components_is_rejected(self) -> None:
        payload = valid_payload()
        section = payload["sections"][0]
        component = section["components"][0]
        section["components"] = []
        for index in range(13):
            item = deepcopy(component)
            item["id"] = f"control-{index}"
            section["components"].append(item)
        self.assert_output_rejected(payload)

    def test_duplicate_section_ids_are_rejected(self) -> None:
        payload = valid_payload()
        payload["sections"][1]["id"] = payload["sections"][0]["id"]
        self.assert_output_rejected(payload)

    def test_duplicate_component_ids_across_sections_are_rejected(self) -> None:
        payload = valid_payload()
        payload["sections"][1]["components"][0]["id"] = (
            payload["sections"][0]["components"][0]["id"]
        )
        self.assert_output_rejected(payload)

    def test_invalid_button_variant_is_rejected(self) -> None:
        payload = valid_payload()
        payload["sections"][1]["components"][1]["variant"] = "emergency"
        self.assert_output_rejected(payload)

    def test_invalid_screen_layout_is_rejected(self) -> None:
        payload = valid_payload()
        payload["layout"]["type"] = "unsupported-layout"
        self.assert_output_rejected(payload)

    def test_invalid_section_layout_is_rejected(self) -> None:
        payload = valid_payload()
        payload["sections"][0]["layout"] = "unsupported-layout"
        self.assert_output_rejected(payload)

    def test_invalid_design_token_color_is_rejected(self) -> None:
        payload = valid_payload()
        payload["design_tokens"]["primary_color"] = "blue"
        self.assert_output_rejected(payload)

    def test_more_than_five_responsive_rules_is_rejected(self) -> None:
        payload = valid_payload()
        payload["responsive_rules"] *= 6
        self.assert_output_rejected(payload)

    def test_strings_and_ids_are_trimmed_and_normalized(self) -> None:
        payload = valid_payload()
        payload["screen_name"] = "  Fund Transfer  "
        payload["screen_description"] = "  Move money safely.  "
        payload["layout"]["type"] = " single-column "
        payload["layout"]["max_width"] = " 960px "
        payload["sections"][0].update(
            {
                "id": "  Transfer   Details ",
                "title": " Transfer details ",
                "description": "  Account details ",
                "layout": " two-column ",
            }
        )
        component = payload["sections"][0]["components"][0]
        component.update(
            {
                "id": " Source Account ",
                "type": " Select ",
                "label": " From account ",
                "placeholder": " Choose an account ",
                "options": [" Checking ", " ", "Savings", "Checking"],
            }
        )
        payload["design_tokens"]["font_family"] = " Inter, system-ui, sans-serif "
        payload["responsive_rules"][0]["breakpoint"] = " 768px "
        payload["responsive_rules"][0]["behavior"] = " Stack fields. "
        self.respond_with(payload)
        response = self.post()
        generated = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(generated["screen_name"], "Fund Transfer")
        self.assertEqual(generated["sections"][0]["id"], "transfer-details")
        self.assertEqual(generated["sections"][0]["components"][0]["id"], "source-account")
        self.assertEqual(generated["sections"][0]["components"][0]["options"], ["Checking", "Savings"])
        self.assertEqual(generated["responsive_rules"][0]["behavior"], "Stack fields.")

    def test_component_aliases_are_normalized_case_insensitively(self) -> None:
        aliases = {
            "dRoPdOwN": "Select",
            "INPUT": "TextInput",
            "AmountInput": "NumberInput",
            "EmailField": "EmailInput",
            "PasswordField": "PasswordInput",
            "Textarea": "TextArea",
            "StartDatePicker": "DatePicker",
            "EndDatePicker": "DatePicker",
            "SubmitButton": "Button",
            "CancelButton": "Button",
            "ConfirmButton": "Button",
            "SuccessMessage": "Alert",
            "ErrorMessage": "Alert",
            "ValidationMessage": "Alert",
            "BalanceCard": "SummaryCard",
        }
        payload = valid_payload()
        section = payload["sections"][0]
        template = section["components"][0]
        section["components"] = []
        for index, (alias, expected_type) in enumerate(aliases.items()):
            target_section = section
            if index >= 12:
                target_section = payload["sections"][1]
                if index == 12:
                    target_section["components"] = []
            component = deepcopy(template)
            component.update(
                {
                    "id": f"component-{index}",
                    "type": alias,
                    "label": f"Field {index}",
                }
            )
            target_section["components"].append(component)
        self.respond_with(payload)
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [
                component["type"]
                for section in response.json()["sections"]
                for component in section["components"]
            ],
            list(aliases.values()),
        )

    def test_component_order_and_meaningful_repeated_types_are_preserved(self) -> None:
        payload = valid_payload()
        payload["sections"][0]["components"].append(
            {
                "id": "destination-account",
                "type": "Select",
                "label": "To account",
                "required": True,
                "options": [],
            }
        )
        self.respond_with(payload)
        response = self.post()
        components = response.json()["sections"][0]["components"]
        self.assertEqual(
            [component["id"] for component in components],
            ["source-account", "transfer-amount", "destination-account"],
        )
        self.assertEqual([component["type"] for component in components], ["Select", "NumberInput", "Select"])

    def test_unknown_nonempty_component_type_is_preserved(self) -> None:
        payload = valid_payload()
        payload["sections"][0]["components"][0]["type"] = "CustomChartCard"
        self.respond_with(payload)
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["sections"][0]["components"][0]["type"],
            "CustomChartCard",
        )

    def test_exact_duplicate_sections_are_removed_safely(self) -> None:
        payload = valid_payload()
        payload["sections"].append(deepcopy(payload["sections"][0]))
        self.respond_with(payload)
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["sections"]), 2)

    def test_temporary_provider_failure_retries_once_then_succeeds(self) -> None:
        self.complete.side_effect = [
            failure(LLMTemporaryProviderError, status=503, retry_after="1"),
            result(response_json(valid_payload())),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.sleep.assert_called_once_with(1)

    def test_rate_limit_retries_once_then_succeeds(self) -> None:
        self.complete.side_effect = [
            failure(LLMRateLimitError, status=429),
            result(response_json(valid_payload())),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_timeout_retries_once_then_succeeds(self) -> None:
        self.complete.side_effect = [
            failure(LLMTimeoutError),
            result(response_json(valid_payload())),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_generation_related_bad_request_retries_once_then_succeeds(self) -> None:
        self.complete.side_effect = [
            failure(LLMGenerationBadRequestError, status=400),
            result(response_json(valid_payload())),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_authentication_failure_does_not_retry(self) -> None:
        self.complete.side_effect = failure(LLMAuthenticationError, status=401)
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 1)

    def test_model_not_found_does_not_retry(self) -> None:
        self.complete.side_effect = failure(LLMModelNotFoundError, status=404)
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 1)

    def test_permanent_bad_request_does_not_retry(self) -> None:
        self.complete.side_effect = failure(LLMBadRequestError, status=400)
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 1)

    def test_empty_output_is_repaired(self) -> None:
        self.complete.side_effect = [
            result(""),
            result(response_json(valid_payload())),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.assertEqual(self.complete.call_args_list[1].args[0], "Repair this UC2 screen response to match the supplied schema. Return corrected JSON only.")

    def test_malformed_json_is_repaired(self) -> None:
        self.complete.side_effect = [
            result("{malformed"),
            result(response_json(valid_payload())),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_schema_invalid_json_is_repaired(self) -> None:
        invalid = valid_payload()
        invalid["sections"] = []
        self.complete.side_effect = [
            result(response_json(invalid)),
            result(response_json(valid_payload())),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_invalid_repair_returns_502_without_a_third_call(self) -> None:
        self.complete.side_effect = [result(""), result("{still invalid")]
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def test_repair_request_contains_schema_and_truncated_invalid_output(self) -> None:
        invalid_output = "x" * 5000
        self.complete.side_effect = [
            result(invalid_output),
            result(response_json(valid_payload())),
        ]
        response = self.post()
        repair_request = self.complete.call_args_list[1].args[1]
        self.assertEqual(response.status_code, 200)
        self.assertIn("Required ScreenResponse JSON schema:", repair_request)
        self.assertIn("Return corrected JSON only.", repair_request)
        self.assertLessEqual(len(repair_request), 5000 + 5000)
        self.assertNotIn("x" * 4001, repair_request)

    def test_retry_exhaustion_never_exceeds_two_provider_calls(self) -> None:
        self.complete.side_effect = [
            failure(LLMTemporaryProviderError),
            failure(LLMTemporaryProviderError),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.complete.call_count, 2)

    def test_invalid_response_after_retry_does_not_trigger_a_third_call(self) -> None:
        self.complete.side_effect = [
            failure(LLMTemporaryProviderError),
            result("not json"),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def test_invalid_requirement_and_model_output_are_not_logged(self) -> None:
        private_requirement = "Create a patient screen containing private name."
        private_output = '{"invalid":"private output"}'
        self.complete.side_effect = [
            result(private_output),
            result(private_output),
        ]
        with self.assertLogs("app.services.screen_service", level="WARNING") as logs:
            self.client.post(ENDPOINT, json={"requirement": private_requirement})
        log_text = "\n".join(logs.output)
        self.assertNotIn(private_requirement, log_text)
        self.assertNotIn(private_output, log_text)
        self.assertIn("use_case_id=uc02", log_text)

    def test_pydantic_diagnostics_are_safe_and_repair_still_runs(self) -> None:
        private_requirement = "Create a patient booking screen with private details."
        private_key = "test-api-key-secret-marker"
        private_name = "MODEL_OUTPUT_SECRET_MARKER"
        private_variant = "INVALID_VARIANT_SECRET_MARKER"
        invalid = valid_payload()
        invalid["screen_name"] = private_name
        invalid["sections"][1]["components"][1]["variant"] = private_variant
        invalid_output = response_json(invalid)
        self.complete.side_effect = [
            result(invalid_output),
            result(response_json(valid_payload())),
        ]

        with (
            patch.dict("os.environ", {"LLM_API_KEY": private_key}),
            self.assertLogs("app.services.screen_service", level="WARNING") as logs,
        ):
            response = self.post(private_requirement)

        log_text = "\n".join(logs.output)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.assertIn("failure_category=pydantic_validation_failure", log_text)
        self.assertIn("attempt_number=1", log_text)
        self.assertIn("call_purpose=generation", log_text)
        self.assertIn(
            "validation_path=sections.1.components.1.variant",
            log_text,
        )
        self.assertIn("validation_type=literal_error", log_text)
        self.assertIn(
            "validation_message=Use primary, secondary, danger, or ghost "
            "for button variants.",
            log_text,
        )
        self.assertIn("effective_model=qwen/qwen3.8-27b", log_text)
        self.assertIn(f"response_character_count={len(invalid_output)}", log_text)
        self.assertIn("finish_reason=stop", log_text)
        self.assertNotIn(private_name, log_text)
        self.assertNotIn(private_variant, log_text)
        self.assertNotIn(private_requirement, log_text)
        self.assertNotIn(private_key, log_text)
        self.assertNotIn(invalid_output, log_text)
        self.assertNotIn("input_value", log_text)
        self.assertNotIn("ctx=", log_text)
        self.assertNotIn(self.complete.call_args_list[0].args[0], log_text)

        repair_request = self.complete.call_args_list[1].args[1]
        self.assertIn("Required ScreenResponse JSON schema:", repair_request)
        self.assertNotIn(private_requirement, repair_request)
        self.assertNotIn(SYSTEM_PROMPT, repair_request)

    def test_normalization_failure_has_distinct_safe_category(self) -> None:
        invalid = valid_payload()
        invalid["sections"][0]["id"] = " !!! "
        self.complete.side_effect = [
            result(response_json(invalid)),
            result(response_json(valid_payload())),
        ]

        with self.assertLogs(
            "app.services.screen_service",
            level="WARNING",
        ) as logs:
            response = self.post()

        log_text = "\n".join(logs.output)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.assertIn("failure_category=normalization_failure", log_text)
        self.assertIn("validation_path=payload", log_text)
        self.assertIn("validation_type=normalization_error", log_text)
        self.assertIn(
            "validation_message=Model output could not be normalized.",
            log_text,
        )


if __name__ == "__main__":
    unittest.main()
