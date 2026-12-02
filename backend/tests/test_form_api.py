import json
import os
from copy import deepcopy
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.clients.llm_client import (
    LLMAuthenticationError,
    LLMBadRequestError,
    LLMCallResult,
    LLMConnectionError,
    LLMEmptyResponseError,
    LLMModelNotFoundError,
    LLMRateLimitError,
    LLMMalformedJSONError,
    LLMTemporaryProviderError,
    LLMTimeoutError,
)
from app.core.config import LLMConfig, LLMConfigurationError, UC3LLMConfig
from app.prompts.form_prompt import SYSTEM_PROMPT
from app.schemas.form import FormField, FormRequest, FormResponse
from app.services.form_service import (
    MAX_REPAIR_OUTPUT_CHARACTERS,
    REPAIR_SYSTEM_PROMPT,
    FormService,
)

ENDPOINT = "/api/v1/use-cases/uc03/generate"
FORM_ENV = {
    "UC3_LLM_PROVIDER": "gemini",
    "UC3_LLM_MAX_OUTPUT_TOKENS": "3500",
    "GEMINI_API_KEY": "private-test-key",
    "GEMINI_MODEL": "configured-test-model",
    "GEMINI_TIMEOUT_SECONDS": "60",
}


def valid_form() -> dict:
    return {
        "form_name": "Sample Application",
        "form_description": "A sample form for validation tests.",
        "sections": [
            {
                "id": "applicant-details",
                "title": "Applicant Details",
                "fields": [
                    {
                        "id": "email-address",
                        "type": "EmailInput",
                        "label": "Email address",
                        "required": True,
                    }
                ],
            }
        ],
        "actions": [{"id": "submit-form", "label": "Submit", "variant": "primary"}],
        "responsive_rules": [{"breakpoint": "768px", "behavior": "Stack fields."}],
    }


def valid_field(**overrides) -> dict:
    field = {
        "id": "email-address",
        "type": "EmailInput",
        "label": "Email address",
        "required": True,
    }
    field.update(overrides)
    return field


def valid_generated_form(form_name: str = "Employee Onboarding") -> dict:
    return {
        "form_name": form_name,
        "form_description": "Collect employee setup details.",
        "sections": [
            {
                "id": "Applicant Details",
                "title": " Applicant details ",
                "description": " Contact and work information ",
                "fields": [
                    {
                        "id": "Employment Type",
                        "type": "Dropdown",
                        "label": " Employment type ",
                        "placeholder": " Choose a type ",
                        "help_text": " Select the closest match ",
                        "required": True,
                        "options": [" Salaried ", "", "Contractor", "salaried"],
                        "validation_rules": [
                            {
                                "type": " REQUIRED ",
                                "value": None,
                                "message": " Employment type is required ",
                            }
                        ],
                    },
                    {
                        "id": "Employer Name",
                        "type": "TextField",
                        "label": " Employer name ",
                        "placeholder": " Enter employer name ",
                        "help_text": None,
                        "required": True,
                        "options": [],
                        "validation_rules": [
                            {
                                "type": "required",
                                "value": None,
                                "message": " Employer name is required ",
                            }
                        ],
                        "conditional_rule": {
                            "depends_on": "Employment Type",
                            "operator": " EQUALS ",
                            "value": " Salaried ",
                        },
                    },
                    {
                        "id": "Email Address",
                        "type": "EmailField",
                        "label": "Email address",
                        "required": True,
                        "options": [],
                        "validation_rules": [
                            {
                                "type": "email",
                                "value": None,
                                "message": "Enter a valid email address.",
                            }
                        ],
                    },
                ]
            },
            {
                "id": "Loan details",
                "title": "Loan details",
                "description": None,
                "fields": [
                    {
                        "id": "Requested Amount",
                        "type": "AmountInput",
                        "label": "Requested amount",
                        "required": True,
                        "options": [],
                        "validation_rules": [
                            {
                                "type": "min_value",
                                "value": 100,
                                "message": "Enter an amount above zero.",
                            }
                        ],
                    }
                ]
            }
        ],
        "actions": [
            {"id": " Save Draft ", "label": " Save draft ", "variant": " SECONDARY "},
            {"id": "Submit Application", "label": "Submit application", "variant": "primary"},
        ],
        "responsive_rules": [
            {"breakpoint": " 768px ", "behavior": " Stack fields vertically. "}
        ],
    }


def llm_result(content: str, *, model: str = "configured-test-model") -> LLMCallResult:
    return LLMCallResult(
        content=content,
        model=model,
        duration_seconds=0.01,
        response_character_count=len(content),
        request_id="gemini-request-test",
        finish_reason="STOP",
    )


def provider_failure(error_type, *, status=None, retry_after=None):
    return error_type(
        exception_class="MockGeminiError",
        model="configured-test-model",
        duration_seconds=0.01,
        provider_status=status,
        request_id="gemini-request-test",
        retry_after=retry_after,
    )


class FormRequestTests(unittest.TestCase):
    def test_requirement_is_trimmed(self) -> None:
        request = FormRequest(requirement="  Create a form  ")
        self.assertEqual(request.requirement, "Create a form")

    def test_valid_requirement_is_accepted(self) -> None:
        self.assertEqual(
            FormRequest(requirement="Create a responsive form").requirement,
            "Create a responsive form",
        )

    def test_empty_requirement_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            FormRequest(requirement="")

    def test_too_short_requirement_is_rejected_after_trimming(self) -> None:
        with self.assertRaises(ValidationError):
            FormRequest(requirement="   short   ")

    def test_too_long_requirement_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            FormRequest(requirement="x" * 10_001)


class FormSchemaTests(unittest.TestCase):
    def assert_invalid(self, payload: dict) -> None:
        with self.assertRaises(ValidationError):
            FormResponse.model_validate(payload)

    def test_valid_complete_form_is_accepted(self) -> None:
        response = FormResponse.model_validate(valid_form())
        self.assertEqual(response.form_name, "Sample Application")

    def test_blank_form_name_is_rejected(self) -> None:
        payload = valid_form()
        payload["form_name"] = "   "
        self.assert_invalid(payload)

    def test_form_name_over_100_characters_is_rejected(self) -> None:
        payload = valid_form()
        payload["form_name"] = "x" * 101
        self.assert_invalid(payload)

    def test_form_description_over_300_characters_is_rejected(self) -> None:
        payload = valid_form()
        payload["form_description"] = "x" * 301
        self.assert_invalid(payload)

    def test_no_sections_is_rejected(self) -> None:
        payload = valid_form()
        payload["sections"] = []
        self.assert_invalid(payload)

    def test_more_than_eight_sections_is_rejected(self) -> None:
        payload = valid_form()
        payload["sections"] = [
            {
                "id": f"section-{index}",
                "title": f"Section {index}",
                "fields": [valid_field(id=f"field-{index}")],
            }
            for index in range(9)
        ]
        self.assert_invalid(payload)

    def test_empty_section_fields_are_rejected(self) -> None:
        payload = valid_form()
        payload["sections"][0]["fields"] = []
        self.assert_invalid(payload)

    def test_more_than_fifteen_fields_are_rejected(self) -> None:
        payload = valid_form()
        payload["sections"][0]["fields"] = [
            valid_field(id=f"field-{index}") for index in range(16)
        ]
        self.assert_invalid(payload)

    def test_duplicate_section_ids_are_rejected(self) -> None:
        payload = valid_form()
        duplicate = deepcopy(payload["sections"][0])
        duplicate["fields"][0]["id"] = "another-field"
        payload["sections"].append(duplicate)
        self.assert_invalid(payload)

    def test_duplicate_field_ids_across_sections_are_rejected(self) -> None:
        payload = valid_form()
        payload["sections"].append(
            {
                "id": "contact-details",
                "title": "Contact Details",
                "fields": [valid_field()],
            }
        )
        self.assert_invalid(payload)

    def test_duplicate_action_ids_are_rejected(self) -> None:
        payload = valid_form()
        payload["actions"].append(deepcopy(payload["actions"][0]))
        self.assert_invalid(payload)

    def test_invalid_field_type_is_rejected(self) -> None:
        payload = valid_form()
        payload["sections"][0]["fields"][0]["type"] = "UrlInput"
        self.assert_invalid(payload)

    def test_invalid_validation_rule_type_is_rejected(self) -> None:
        payload = valid_form()
        payload["sections"][0]["fields"][0]["validation_rules"] = [
            {"type": "unknown", "message": "Invalid rule."}
        ]
        self.assert_invalid(payload)

    def test_invalid_action_variant_is_rejected(self) -> None:
        payload = valid_form()
        payload["actions"][0]["variant"] = "tertiary"
        self.assert_invalid(payload)

    def test_more_than_six_actions_are_rejected(self) -> None:
        payload = valid_form()
        payload["actions"] = [
            {"id": f"action-{index}", "label": "Action", "variant": "secondary"}
            for index in range(7)
        ]
        self.assert_invalid(payload)

    def test_more_than_five_responsive_rules_are_rejected(self) -> None:
        payload = valid_form()
        payload["responsive_rules"] *= 6
        self.assert_invalid(payload)

    def test_blank_options_are_removed_and_strings_trimmed(self) -> None:
        field = FormField.model_validate(
            valid_field(
                id="employment-type",
                type="Select",
                label=" Employment type ",
                options=[" Salaried ", "", " Self-employed ", "   "],
            )
        )
        self.assertEqual(field.label, "Employment type")
        self.assertEqual(field.options, ["Salaried", "Self-employed"])

    def test_duplicate_normalized_options_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            FormField.model_validate(
                valid_field(
                    id="employment-type",
                    type="Select",
                    label="Employment type",
                    options=["Salaried", " salaried "],
                )
            )

    def test_select_without_options_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            FormField.model_validate(
                valid_field(id="employment-type", type="Select", label="Employment type")
            )

    def test_radio_group_without_options_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            FormField.model_validate(
                valid_field(id="contact-choice", type="RadioGroup", label="Contact choice")
            )

    def test_file_validation_rules_on_non_file_field_are_rejected(self) -> None:
        payload = valid_form()
        payload["sections"][0]["fields"][0]["validation_rules"] = [
            {"type": "file_type", "value": "pdf", "message": "Use a PDF."}
        ]
        self.assert_invalid(payload)

    def test_conditional_dependency_must_exist(self) -> None:
        payload = valid_form()
        payload["sections"][0]["fields"][0]["conditional_rule"] = {
            "depends_on": "missing-field",
            "operator": "equals",
            "value": "yes",
        }
        self.assert_invalid(payload)

    def test_conditional_field_cannot_depend_on_itself(self) -> None:
        payload = valid_form()
        payload["sections"][0]["fields"][0]["conditional_rule"] = {
            "depends_on": "email-address",
            "operator": "equals",
            "value": "yes",
        }
        self.assert_invalid(payload)

    def test_missing_required_property_is_not_invented(self) -> None:
        payload = valid_form()
        del payload["sections"][0]["fields"][0]["required"]
        self.assert_invalid(payload)


class FormApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        env = patch.dict(os.environ, FORM_ENV)
        env.start()
        self.addCleanup(env.stop)
        complete = patch(
            "app.services.form_service.GeminiClient.complete",
            return_value=llm_result(json.dumps(valid_generated_form())),
        )
        self.complete = complete.start()
        self.addCleanup(complete.stop)

    def test_uc3_route_appears_in_openapi(self) -> None:
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertIn(ENDPOINT, paths)

    def test_valid_request_returns_http_200(self) -> None:
        response = self.client.post(
            ENDPOINT,
            json={"requirement": "Create a personal loan application form."},
        )
        self.assertEqual(response.status_code, 200)

    def test_invalid_request_returns_http_422(self) -> None:
        response = self.client.post(
            ENDPOINT,
            json={"requirement": "short"},
        )
        self.assertEqual(response.status_code, 422)
        self.complete.assert_not_called()

    def test_response_contains_validated_dynamic_form_contract(self) -> None:
        response = self.client.post(
            ENDPOINT,
            json={"requirement": "Create an employee onboarding form."},
        )
        payload = response.json()
        self.assertEqual(payload["form_name"], "Employee Onboarding")
        FormResponse.model_validate(payload)
        self.assertEqual(
            [section["id"] for section in payload["sections"]],
            ["applicant-details", "loan-details"],
        )

        fields = {
            field["id"]: field
            for section in payload["sections"]
            for field in section["fields"]
        }
        self.assertEqual(fields["email-address"]["type"], "EmailInput")
        self.assertIn("email", [rule["type"] for rule in fields["email-address"]["validation_rules"]])
        self.assertEqual(
            fields["employer-name"]["conditional_rule"]["depends_on"],
            "employment-type",
        )
        self.assertEqual(fields["requested-amount"]["type"], "NumberInput")
        self.assertEqual(len(payload["actions"]), 2)
        self.assertEqual(payload["responsive_rules"][0]["breakpoint"], "768px")

    def test_different_requirements_can_produce_different_forms(self) -> None:
        self.complete.side_effect = [
            llm_result(json.dumps(valid_generated_form("Employee Onboarding"))),
            llm_result(json.dumps(valid_generated_form("Insurance Claim"))),
        ]
        first = self.client.post(
            ENDPOINT,
            json={"requirement": "Create an employee onboarding form."},
        )
        second = self.client.post(
            ENDPOINT,
            json={"requirement": "Create an insurance claim form."},
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertNotEqual(first.json()["form_name"], second.json()["form_name"])
        self.assertEqual(self.complete.call_count, 2)

    def test_deterministic_personal_loan_is_not_returned_automatically(self) -> None:
        response = self.client.post(
            ENDPOINT,
            json={"requirement": "Create a vendor registration form."},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.json()["form_name"], "Personal Loan Application")

    def test_uc1_and_uc2_routes_remain_available(self) -> None:
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertIn("/wireframe/generate", paths)
        self.assertIn("/api/v1/use-cases/uc02/generate", paths)


class UC3ConfigurationTests(unittest.TestCase):
    def test_uc3_provider_defaults_to_gemini(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}, clear=True):
            config = UC3LLMConfig.from_env()
        self.assertEqual(config.provider, "gemini")

    def test_uc3_requires_gemini_key(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=True):
            with self.assertRaises(LLMConfigurationError) as raised:
                UC3LLMConfig.from_env()
        self.assertEqual(str(raised.exception), "GEMINI_API_KEY is not configured")

    def test_uc3_gemini_model_is_configurable(self) -> None:
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "configured-model"},
            clear=True,
        ):
            config = UC3LLMConfig.from_env()
        self.assertEqual(config.model, "configured-model")

    def test_uc3_output_token_limit_is_configurable(self) -> None:
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "test-key", "UC3_LLM_MAX_OUTPUT_TOKENS": "2400"},
            clear=True,
        ):
            config = UC3LLMConfig.from_env()
        self.assertEqual(config.max_output_tokens, 2400)

    def test_uc3_rejects_non_gemini_provider(self) -> None:
        with patch.dict(
            os.environ,
            {"GEMINI_API_KEY": "test-key", "UC3_LLM_PROVIDER": "groq"},
            clear=True,
        ):
            with self.assertRaises(LLMConfigurationError):
                UC3LLMConfig.from_env()

    def test_uc1_groq_config_does_not_require_gemini_key(self) -> None:
        with patch.dict(
            os.environ,
            {"LLM_API_KEY": "groq-test-key", "GEMINI_API_KEY": ""},
            clear=True,
        ):
            self.assertEqual(LLMConfig.from_env().api_key, "groq-test-key")


class FormGenerationTests(unittest.TestCase):
    def setUp(self) -> None:
        env = patch.dict(os.environ, FORM_ENV, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app)
        complete = patch(
            "app.services.form_service.GeminiClient.complete",
            return_value=llm_result(json.dumps(valid_generated_form())),
        )
        self.complete = complete.start()
        self.addCleanup(complete.stop)
        sleep = patch("app.services.form_service.time.sleep")
        self.sleep = sleep.start()
        self.addCleanup(sleep.stop)
        jitter = patch("app.services.form_service.random.uniform", return_value=0.25)
        self.jitter = jitter.start()
        self.addCleanup(jitter.stop)

    def post(self, requirement: str = "Create an employee onboarding form."):
        return self.client.post(ENDPOINT, json={"requirement": requirement})

    def assert_invalid_output(self, payload: dict) -> None:
        content = json.dumps(payload)
        self.complete.side_effect = [llm_result(content), llm_result(content)]
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def assert_retry_succeeds(self, error, expected_delay: float | None = None) -> None:
        self.complete.side_effect = [error, llm_result(json.dumps(valid_generated_form()))]
        response = self.post()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.sleep.assert_called_once()
        if expected_delay is not None:
            self.assertEqual(self.sleep.call_args.args[0], expected_delay)

    def test_gemini_prompt_requirement_and_uc3_token_limit_are_used(self) -> None:
        requirement = "Create an employee onboarding form."
        response = self.post(f"  {requirement}  ")
        self.assertEqual(response.status_code, 200)
        self.complete.assert_called_once_with(
            SYSTEM_PROMPT,
            requirement,
            max_output_tokens=3500,
        )

    def test_valid_gemini_json_returns_a_validated_form(self) -> None:
        response = self.post()
        self.assertEqual(response.status_code, 200)
        validated = FormResponse.model_validate(response.json())
        self.assertEqual(validated.form_name, "Employee Onboarding")

    def test_gemini_result_is_dynamic_not_the_phase_one_mock(self) -> None:
        response = self.post("Create an insurance claim form.")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["form_name"], "Employee Onboarding")
        self.assertNotEqual(response.json()["form_name"], "Personal Loan Application")

    def test_distinct_mocked_requirements_can_return_distinct_forms(self) -> None:
        self.complete.side_effect = [
            llm_result(json.dumps(valid_generated_form("Employee Onboarding"))),
            llm_result(json.dumps(valid_generated_form("Vendor Registration"))),
        ]
        first = self.post("Create an employee onboarding form.")
        second = self.post("Create a vendor registration form.")
        self.assertNotEqual(first.json()["form_name"], second.json()["form_name"])
        self.assertEqual(self.complete.call_count, 2)

    def test_strings_ids_aliases_options_rules_and_conditionals_are_normalized(self) -> None:
        response = self.post()
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["sections"][0]["id"], "applicant-details")
        self.assertEqual(body["sections"][0]["title"], "Applicant details")
        fields = body["sections"][0]["fields"]
        self.assertEqual(fields[0]["id"], "employment-type")
        self.assertEqual(fields[0]["type"], "Select")
        self.assertEqual(fields[0]["label"], "Employment type")
        self.assertEqual(fields[0]["placeholder"], "Choose a type")
        self.assertEqual(fields[0]["help_text"], "Select the closest match")
        self.assertEqual(fields[0]["options"], ["Salaried", "Contractor"])
        self.assertEqual(fields[0]["validation_rules"][0]["message"], "Employment type is required")
        self.assertEqual(fields[1]["conditional_rule"]["depends_on"], "employment-type")
        self.assertEqual(fields[1]["conditional_rule"]["operator"], "equals")
        self.assertEqual(fields[1]["conditional_rule"]["value"], "Salaried")
        self.assertEqual(body["actions"][0]["id"], "save-draft")
        self.assertEqual(body["actions"][0]["variant"], "secondary")
        self.assertEqual(body["responsive_rules"][0]["behavior"], "Stack fields vertically.")

    def test_validation_rule_string_values_are_trimmed(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["fields"][0]["validation_rules"][0]["value"] = "  2  "
        normalized = FormService.normalize_payload(payload)
        value = normalized["sections"][0]["fields"][0]["validation_rules"][0]["value"]
        self.assertEqual(value, "2")

    def test_blank_optional_text_becomes_null(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["description"] = "   "
        payload["sections"][0]["fields"][0]["placeholder"] = "  "
        normalized = FormService.normalize_payload(payload)
        self.assertIsNone(normalized["sections"][0]["description"])
        self.assertIsNone(normalized["sections"][0]["fields"][0]["placeholder"])

    def test_extra_gemini_keys_are_removed_during_normalization(self) -> None:
        payload = valid_generated_form()
        payload["unexpected_top_level"] = {"ignored": True}
        payload["sections"][0]["unexpected_section"] = "ignored"
        payload["sections"][0]["fields"][0]["unexpected_field"] = "ignored"
        payload["sections"][0]["fields"][0]["validation_rules"][0]["unexpected_rule"] = True
        payload["actions"][0]["unexpected_action"] = "ignored"
        payload["responsive_rules"][0]["unexpected_rule"] = "ignored"
        normalized = FormService.normalize_payload(payload)
        FormResponse.model_validate(normalized)
        self.assertNotIn("unexpected_top_level", normalized)
        self.assertNotIn("unexpected_section", normalized["sections"][0])
        self.assertNotIn("unexpected_field", normalized["sections"][0]["fields"][0])
        self.assertNotIn("unexpected_action", normalized["actions"][0])
    def test_non_string_options_are_removed_during_normalization(
        self,
    ) -> None:
        payload = valid_generated_form()

        payload["sections"][0]["fields"][0]["options"] = [
            " Salaried ",
            None,
            123,
            {"label": "Contractor"},
            ["Temporary"],
            False,
            "Contractor",
            "salaried",
            "",
            "   ",
        ]

        normalized = FormService.normalize_payload(payload)

        options = normalized["sections"][0]["fields"][0]["options"]

        self.assertEqual(
            options,
            [
                "Salaried",
                "Contractor",
            ],
        )
    def test_field_and_section_order_are_preserved(self) -> None:
        payload = valid_generated_form()
        normalized = FormService.normalize_payload(payload)
        self.assertEqual([section["title"].strip() for section in normalized["sections"]], ["Applicant details", "Loan details"])
        self.assertEqual(
            [field["id"] for field in normalized["sections"][0]["fields"]],
            ["employment-type", "employer-name", "email-address"],
        )

    def test_repeated_field_types_are_preserved(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["fields"][2]["type"] = "Input"
        normalized = FormService.normalize_payload(payload)
        self.assertEqual(
            [field["type"] for field in normalized["sections"][0]["fields"]],
            ["Select", "TextInput", "TextInput"],
        )

    def test_field_type_aliases_normalize_case_insensitively(self) -> None:
        aliases = {
            "INPUT": "TextInput",
            "TextField": "TextInput",
            "AmountInput": "NumberInput",
            "NumberField": "NumberInput",
            "EmailField": "EmailInput",
            "PasswordField": "PasswordInput",
            "Textarea": "TextArea",
            "Dropdown": "Select",
            "Combobox": "Select",
            "DateField": "DatePicker",
            "TimeField": "TimePicker",
            "Upload": "FileUpload",
            "FileInput": "FileUpload",
            "CheckBox": "Checkbox",
            "Radio": "RadioGroup",
            "Switch": "Toggle",
            "Message": "Alert",
            "InfoCard": "SummaryCard",
        }
        for alias, expected in aliases.items():
            with self.subTest(alias=alias):
                payload = valid_generated_form()
                payload["sections"][0]["fields"][0]["type"] = alias.swapcase()
                normalized = FormService.normalize_payload(payload)
                self.assertEqual(normalized["sections"][0]["fields"][0]["type"], expected)

    def test_unknown_field_type_is_not_rewritten(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["fields"][0]["type"] = "CustomWidget"
        normalized = FormService.normalize_payload(payload)
        self.assertEqual(normalized["sections"][0]["fields"][0]["type"], "CustomWidget")

    def test_duplicate_ids_after_normalization_are_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["fields"][1]["id"] = " employment-type "
        self.assert_invalid_output(payload)

    def test_blank_form_name_is_rejected(self) -> None:
        self.assert_invalid_output(valid_generated_form("  "))

    def test_blank_form_description_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["form_description"] = "  "
        self.assert_invalid_output(payload)

    def test_no_sections_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"] = []
        self.assert_invalid_output(payload)

    def test_more_than_eight_sections_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"] = [
            {"id": f"section-{index}", "title": "Section", "fields": [valid_field(id=f"field-{index}")]}
            for index in range(9)
        ]
        self.assert_invalid_output(payload)

    def test_section_without_fields_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["fields"] = []
        self.assert_invalid_output(payload)

    def test_more_than_fifteen_fields_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["fields"] = [
            valid_field(id=f"field-{index}") for index in range(16)
        ]
        self.assert_invalid_output(payload)

    def test_duplicate_section_ids_are_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"][1]["id"] = payload["sections"][0]["id"]
        self.assert_invalid_output(payload)

    def test_duplicate_global_field_ids_are_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"][1]["fields"][0]["id"] = "Employment Type"
        self.assert_invalid_output(payload)

    def test_invalid_field_type_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["fields"][0]["type"] = "UnsupportedWidget"
        self.assert_invalid_output(payload)

    def test_invalid_validation_type_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["fields"][0]["validation_rules"][0]["type"] = "unknown"
        self.assert_invalid_output(payload)

    def test_file_rule_on_non_upload_field_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["fields"][0]["validation_rules"] = [
            {"type": "file_type", "value": "pdf", "message": "Use a PDF."}
        ]
        self.assert_invalid_output(payload)

    def test_missing_conditional_dependency_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["fields"][1]["conditional_rule"]["depends_on"] = "Missing field"
        self.assert_invalid_output(payload)

    def test_self_dependency_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["fields"][1]["conditional_rule"]["depends_on"] = "Employer Name"
        self.assert_invalid_output(payload)

    def test_conditional_dependency_cycle_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["sections"][0]["fields"][0]["conditional_rule"] = {
            "depends_on": "Employer Name", "operator": "equals", "value": "x"
        }
        self.assert_invalid_output(payload)

    def test_invalid_action_variant_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["actions"][0]["variant"] = "tertiary"
        self.assert_invalid_output(payload)

    def test_duplicate_action_ids_are_rejected(self) -> None:
        payload = valid_generated_form()
        payload["actions"][1]["id"] = " Save Draft "
        self.assert_invalid_output(payload)

    def test_more_than_six_actions_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["actions"] = [
            {"id": f"action-{index}", "label": "Action", "variant": "secondary"}
            for index in range(7)
        ]
        self.assert_invalid_output(payload)

    def test_more_than_five_responsive_rules_is_rejected(self) -> None:
        payload = valid_generated_form()
        payload["responsive_rules"] *= 6
        self.assert_invalid_output(payload)

    def test_temporary_provider_failure_retries_once_then_succeeds(self) -> None:
        self.assert_retry_succeeds(
            provider_failure(LLMTemporaryProviderError, status=503, retry_after="0"),
            0.0,
        )

    def test_rate_limit_retries_once_then_succeeds(self) -> None:
        self.assert_retry_succeeds(provider_failure(LLMRateLimitError, status=429))

    def test_timeout_retries_once_then_succeeds(self) -> None:
        self.assert_retry_succeeds(provider_failure(LLMTimeoutError))

    def test_connection_failure_retries_once_then_succeeds(self) -> None:
        self.assert_retry_succeeds(provider_failure(LLMConnectionError))

    def test_http_408_and_500_through_504_retry(self) -> None:
        for status in (408, 500, 502, 503, 504):
            with self.subTest(status=status):
                self.complete.reset_mock(side_effect=True)
                self.sleep.reset_mock()
                self.complete.side_effect = [
                    provider_failure(LLMTemporaryProviderError, status=status),
                    llm_result(json.dumps(valid_generated_form())),
                ]
                self.assertEqual(self.post().status_code, 200)
                self.assertEqual(self.complete.call_count, 2)

    def test_exhausted_http_408_returns_504(self) -> None:
        self.complete.side_effect = [
            provider_failure(LLMTemporaryProviderError, status=408, retry_after="0"),
            provider_failure(LLMTemporaryProviderError, status=408, retry_after="0"),
        ]
        response = self.post()
        self.assertEqual(response.status_code, 504)
        self.assertEqual(self.complete.call_count, 2)

    def test_retry_after_is_honored_within_bound(self) -> None:
        self.assert_retry_succeeds(
            provider_failure(LLMTemporaryProviderError, status=503, retry_after="3"),
            3.0,
        )

    def test_retry_after_above_bound_uses_bounded_jitter(self) -> None:
        self.assert_retry_succeeds(
            provider_failure(LLMTemporaryProviderError, status=503, retry_after="30"),
            2.25,
        )

    def test_invalid_retry_after_uses_bounded_jitter(self) -> None:
        self.assert_retry_succeeds(
            provider_failure(LLMTemporaryProviderError, status=503, retry_after="invalid"),
            2.25,
        )

    def test_authentication_failure_does_not_retry(self) -> None:
        self.complete.side_effect = provider_failure(LLMAuthenticationError, status=403)
        self.assertEqual(self.post().status_code, 502)
        self.assertEqual(self.complete.call_count, 1)
        self.sleep.assert_not_called()

    def test_model_not_found_does_not_retry(self) -> None:
        self.complete.side_effect = provider_failure(LLMModelNotFoundError, status=404)
        self.assertEqual(self.post().status_code, 502)
        self.assertEqual(self.complete.call_count, 1)

    def test_permanent_bad_request_does_not_retry(self) -> None:
        self.complete.side_effect = provider_failure(LLMBadRequestError, status=400)
        self.assertEqual(self.post().status_code, 502)
        self.assertEqual(self.complete.call_count, 1)

    def test_empty_response_is_repaired_once(self) -> None:
        self.complete.side_effect = [llm_result(""), llm_result(json.dumps(valid_generated_form()))]
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.assertIn("Repair this UC3 form response", self.complete.call_args_list[1].args[0])

    def test_malformed_json_is_repaired_once(self) -> None:
        self.complete.side_effect = [llm_result("{malformed"), llm_result(json.dumps(valid_generated_form()))]
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_schema_invalid_json_is_repaired_once(self) -> None:
        invalid = valid_generated_form()
        invalid["sections"] = []
        self.complete.side_effect = [llm_result(json.dumps(invalid)), llm_result(json.dumps(valid_generated_form()))]
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_invalid_repair_returns_502_without_third_call(self) -> None:
        self.complete.side_effect = [llm_result(""), llm_result("not-json")]
        self.assertEqual(self.post().status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def test_empty_choice_options_are_repaired(self) -> None:
        invalid = valid_generated_form()
        invalid_field = invalid["sections"][0]["fields"][0]
        invalid_field["type"] = "Select"
        invalid_field["options"] = []

        repaired = valid_generated_form()
        repaired_field = repaired["sections"][0]["fields"][0]
        repaired_field["type"] = "Select"
        repaired_field["options"] = ["Business", "Leisure"]

        self.complete.side_effect = [
            llm_result(json.dumps(invalid)),
            llm_result(json.dumps(repaired)),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sections"][0]["fields"][0]["options"], ["Business", "Leisure"])
        self.assertEqual(self.complete.call_count, 2)
        repair_system_prompt, repair_content = self.complete.call_args_list[1].args
        self.assertEqual(repair_system_prompt, REPAIR_SYSTEM_PROMPT)
        self.assertIn("Every Select and RadioGroup must contain 2 to 6 nonblank plain-string", repair_system_prompt)
        self.assertIn("Choice-field requirements", repair_content)

    def test_retry_followed_by_invalid_output_does_not_repair(self) -> None:
        self.complete.side_effect = [
            provider_failure(LLMTemporaryProviderError, status=503, retry_after="0"),
            llm_result("not-json"),
        ]
        self.assertEqual(self.post().status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def test_repair_payload_is_compact_and_excludes_requirement_and_system_prompt(self) -> None:
        private_requirement = "Create a private employee onboarding form for sensitive-person."
        private_output = "x" * 5000
        self.complete.side_effect = [llm_result(private_output), llm_result(json.dumps(valid_generated_form()))]
        self.assertEqual(self.post(private_requirement).status_code, 200)
        repair_prompt, repair_content = self.complete.call_args_list[1].args
        self.assertIn("FormResponse shape", repair_content)
        self.assertIn("Choice-field requirements", repair_content)
        self.assertNotIn(private_requirement, repair_content)
        self.assertNotIn(SYSTEM_PROMPT, repair_content)
        self.assertNotIn(private_requirement, repair_prompt)
        self.assertIn("x" * MAX_REPAIR_OUTPUT_CHARACTERS, repair_content)
        self.assertNotIn("x" * (MAX_REPAIR_OUTPUT_CHARACTERS + 1), repair_content)
        self.assertLessEqual(len(repair_content), MAX_REPAIR_OUTPUT_CHARACTERS + 3000)

    def test_failure_logs_and_http_errors_exclude_sensitive_values(self) -> None:
        private_requirement = "Create a private employee form with SECRET_NAME_MARKER."
        private_output = '{"private":"SECRET_OUTPUT_MARKER"}'
        self.complete.side_effect = [llm_result(private_output), llm_result(private_output)]
        with self.assertLogs("app.services.form_service", level="WARNING") as logs:
            response = self.post(private_requirement)
        log_text = "\n".join(logs.output)
        self.assertEqual(response.status_code, 502)
        self.assertIn("use_case_id=uc03", log_text)
        self.assertNotIn(private_requirement, log_text)
        self.assertNotIn(private_output, log_text)
        self.assertNotIn("private-test-key", log_text)

    def test_field_pydantic_diagnostics_are_safe_and_logged(self) -> None:
        private_requirement = "Create a form with SECRET_REQUIREMENT_MARKER."
        invalid = valid_generated_form()
        invalid_field = invalid["sections"][0]["fields"][0]
        invalid_field["type"] = "Select"
        invalid_field["label"] = "SECRET_PROVIDER_FIELD_MARKER"
        invalid_field["options"] = []
        private_output = json.dumps(invalid)

        self.complete.side_effect = [llm_result(private_output), llm_result(private_output)]
        with self.assertLogs("app.services.form_service", level="WARNING") as logs:
            response = self.post(private_requirement)

        log_text = "\n".join(logs.output)
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json(), {"detail": "The AI returned an invalid result."})
        self.assertEqual(self.complete.call_count, 2)
        self.assertIn("validation_path=sections.0.fields.0", log_text)
        self.assertIn("validation_type=value_error", log_text)
        self.assertIn(
            "validation_message=Value error, Select fields must include at least one option.",
            log_text,
        )
        self.assertNotIn("SECRET_PROVIDER_FIELD_MARKER", log_text)
        self.assertNotIn(private_output, log_text)
        self.assertNotIn(private_requirement, log_text)
        self.assertNotIn("private-test-key", log_text)

    def test_missing_gemini_configuration_returns_safe_500(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private-test-key", response.text)
        self.complete.assert_not_called()

    def test_provider_failure_never_returns_the_phase_one_form(self) -> None:
        self.complete.side_effect = [
            provider_failure(LLMTemporaryProviderError, status=503, retry_after="0"),
            provider_failure(LLMTemporaryProviderError, status=503, retry_after="0"),
        ]
        response = self.post("Create a vendor registration form.")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("Personal Loan Application", response.text)
        self.assertEqual(self.complete.call_count, 2)

    def test_provider_repair_call_uses_uc3_output_token_limit(self) -> None:
        self.complete.side_effect = [llm_result(""), llm_result(json.dumps(valid_generated_form()))]
        self.assertEqual(self.post().status_code, 200)
        self.assertEqual(self.complete.call_args_list[1].kwargs["max_output_tokens"], 3500)

    def test_system_prompt_contains_contract_and_safety_rules(self) -> None:
        for phrase in (
            "Generate only the requested form",
            "Return JSON only",
            "no extra top-level fields",
            "Every Select and RadioGroup must contain",
            "Never return a Select or RadioGroup with options set to [] or null",
            "Every option must be a plain string",
            "FileUpload",
            "Use conditional operators:",
            "equals, not_equals, contains, greater_than, less_than, is_checked",
            "unique lowercase kebab-case IDs",
            "Never return executable code",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, SYSTEM_PROMPT)
