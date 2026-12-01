import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from google.genai.errors import APIError
from httpx import ConnectError, TimeoutException

from app.clients.gemini_client import GeminiClient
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
from app.core.config import (
    LLMConfig,
    LLMConfigurationError,
    UC2LLMConfig,
)
from app.main import app
from app.schemas.screen import ScreenResponse

ENDPOINT = "/api/v1/use-cases/uc02/generate"
REQUIREMENT = "Create an appointment booking screen with date and time selection."
SYSTEM_PROMPT = "System prompt test"


def valid_payload(screen_name: str = "Appointment Booking") -> dict:
    return {
        "screen_name": screen_name,
        "screen_description": "Choose a suitable appointment time.",
        "layout": {
            "type": "single-column",
            "max_width": "960px",
            "section_gap": "24px",
        },
        "sections": [
            {
                "id": "appointment-details",
                "title": "Appointment details",
                "description": "Choose a date and time.",
                "layout": "two-column",
                "components": [
                    {
                        "id": "appointment-date",
                        "type": "DatePicker",
                        "label": "Appointment date",
                        "placeholder": "Choose a date",
                        "value": None,
                        "required": True,
                        "options": [],
                        "variant": None,
                    },
                    {
                        "id": "appointment-time",
                        "type": "Select",
                        "label": "Appointment time",
                        "placeholder": "Choose a time",
                        "value": None,
                        "required": True,
                        "options": ["Morning", "Afternoon"],
                        "variant": None,
                    },
                ],
            },
            {
                "id": "booking-actions",
                "title": "Confirm booking",
                "description": None,
                "layout": "single-column",
                "components": [
                    {
                        "id": "confirm-appointment",
                        "type": "Button",
                        "label": "Confirm appointment",
                        "placeholder": None,
                        "value": None,
                        "required": False,
                        "options": [],
                        "variant": "primary",
                    }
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
                "behavior": "Stack date and time fields vertically.",
            }
        ],
    }


def result(content: str, *, model: str = "gemini-test-model") -> LLMCallResult:
    return LLMCallResult(
        content=content,
        model=model,
        duration_seconds=0.01,
        response_character_count=len(content),
        request_id="gemini-request-test",
        finish_reason="STOP",
    )


def failure(error_type, *, status=None, retry_after=None):
    return error_type(
        exception_class="MockGeminiError",
        model="gemini-test-model",
        duration_seconds=0.01,
        provider_status=status,
        request_id="gemini-request-test",
        retry_after=retry_after,
    )


class GeminiConfigurationTests(unittest.TestCase):
    def test_uc2_gemini_settings_are_trimmed_and_configurable(self) -> None:
        with patch.dict(
            os.environ,
            {
                "UC2_LLM_PROVIDER": " gemini ",
                "GEMINI_API_KEY": "  private-test-key  ",
                "GEMINI_MODEL": "  configured-test-model  ",
                "GEMINI_TIMEOUT_SECONDS": " 45 ",
                "UC2_LLM_MAX_OUTPUT_TOKENS": " 2750 ",
            },
        ):
            config = UC2LLMConfig.from_env()

        self.assertEqual(config.provider, "gemini")
        self.assertEqual(config.api_key, "private-test-key")
        self.assertEqual(config.model, "configured-test-model")
        self.assertEqual(config.timeout_seconds, 45)
        self.assertEqual(config.max_output_tokens, 2750)

    def test_gemini_provider_requires_key_without_exposing_it(self) -> None:
        with patch.dict(
            os.environ,
            {"UC2_LLM_PROVIDER": "gemini", "GEMINI_API_KEY": ""},
        ):
            with self.assertRaises(LLMConfigurationError) as raised:
                UC2LLMConfig.from_env()

        self.assertEqual(str(raised.exception), "GEMINI_API_KEY is not configured")

    def test_uc1_groq_config_does_not_require_gemini_key(self) -> None:
        with patch.dict(
            os.environ,
            {
                "LLM_API_KEY": "groq-test-key",
                "LLM_MODEL": "qwen/qwen3.8-27b",
                "GEMINI_API_KEY": "",
            },
        ):
            config = LLMConfig.from_env()

        self.assertEqual(config.model, "qwen/qwen3.8-27b")
        self.assertEqual(config.max_output_tokens, 700)

    def test_gemini_default_model_and_token_ceiling(self) -> None:
        with patch.dict(
            os.environ,
            {
                "UC2_LLM_PROVIDER": "gemini",
                "GEMINI_API_KEY": "private-test-key",
                "GEMINI_MODEL": "",
                "UC2_LLM_MAX_OUTPUT_TOKENS": "",
            },
        ):
            with self.assertRaises(LLMConfigurationError):
                UC2LLMConfig.from_env()

        with patch.dict(
            os.environ,
            {
                "UC2_LLM_PROVIDER": "gemini",
                "GEMINI_API_KEY": "private-test-key",
            },
            clear=True,
        ):
            config = UC2LLMConfig.from_env()

        self.assertEqual(config.model, "gemini-3.5-flash-lite")
        self.assertEqual(config.max_output_tokens, 3000)


class GeminiClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.config = UC2LLMConfig(
            provider="gemini",
            model="configured-test-model",
            api_key="private-test-key",
            timeout_seconds=60,
            max_output_tokens=3000,
        )

    def client_mock(self, response=None, side_effect=None):
        sdk_client = Mock()
        sdk_client.models.generate_content.return_value = response
        if side_effect is not None:
            sdk_client.models.generate_content.side_effect = side_effect
        sdk_context = Mock()
        sdk_context.__enter__ = Mock(return_value=sdk_client)
        sdk_context.__exit__ = Mock(return_value=None)
        return sdk_context, sdk_client

    @patch("app.clients.gemini_client.genai.Client")
    def test_json_output_configuration_and_metadata(self, genai_client):
        payload = valid_payload()
        response = SimpleNamespace(
            text=json.dumps(payload),
            parsed=ScreenResponse.model_validate(payload),
            response_id="response-id",
            candidates=[SimpleNamespace(finish_reason="STOP")],
        )
        sdk_context, sdk_client = self.client_mock(response=response)
        genai_client.return_value = sdk_context

        output = GeminiClient(self.config).complete(
            SYSTEM_PROMPT,
            REQUIREMENT,
            max_output_tokens=2750,
        )

        genai_client.assert_called_once()
        sdk_client.models.generate_content.assert_called_once()
        kwargs = sdk_client.models.generate_content.call_args.kwargs
        config = kwargs["config"]
        self.assertEqual(kwargs["model"], "configured-test-model")
        self.assertEqual(kwargs["contents"], REQUIREMENT)
        self.assertEqual(config.system_instruction, SYSTEM_PROMPT)
        self.assertEqual(config.temperature, 0.1)
        self.assertEqual(config.max_output_tokens, 2750)
        self.assertFalse(config.automatic_continuation)
        self.assertEqual(config.response_mime_type, "application/json")
        config_fields = config.model_dump(exclude_none=True)
        self.assertNotIn("response_schema", config_fields)
        self.assertNotIn("response_json_schema", config_fields)
        self.assertEqual(
            genai_client.call_args.kwargs["http_options"].timeout,
            60_000,
        )
        self.assertEqual(
            genai_client.call_args.kwargs["http_options"].retry_options.attempts,
            1,
        )
        self.assertEqual(output.model, "configured-test-model")
        self.assertEqual(output.response_character_count, len(output.content))
        self.assertEqual(output.request_id, "response-id")
        self.assertEqual(output.finish_reason, "STOP")
        ScreenResponse.model_validate_json(output.content)

    @patch("app.clients.gemini_client.genai.Client")
    def test_parsed_pydantic_response_is_validated_when_text_is_empty(
        self,
        genai_client,
    ):
        payload = valid_payload()
        response = SimpleNamespace(
            text="",
            parsed=ScreenResponse.model_validate(payload),
            response_id=None,
            candidates=[],
        )
        sdk_context, _ = self.client_mock(response=response)
        genai_client.return_value = sdk_context

        output = GeminiClient(self.config).complete(SYSTEM_PROMPT, REQUIREMENT)

        ScreenResponse.model_validate_json(output.content)

    def test_api_statuses_map_to_safe_provider_exceptions(self) -> None:
        cases = (
            (401, LLMAuthenticationError),
            (403, LLMAuthenticationError),
            (404, LLMModelNotFoundError),
            (429, LLMRateLimitError),
            (408, LLMTemporaryProviderError),
            (500, LLMTemporaryProviderError),
            (502, LLMTemporaryProviderError),
            (503, LLMTemporaryProviderError),
            (504, LLMTemporaryProviderError),
            (400, LLMBadRequestError),
        )
        for status, error_type in cases:
            with self.subTest(status=status):
                sdk_error = APIError(
                    status,
                    {"error": {"message": "provider-private-message"}},
                )
                sdk_context, _ = self.client_mock(side_effect=sdk_error)
                with patch(
                    "app.clients.gemini_client.genai.Client",
                    return_value=sdk_context,
                ):
                    with self.assertRaises(error_type) as raised:
                        GeminiClient(self.config).complete(
                            SYSTEM_PROMPT,
                            REQUIREMENT,
                        )
                self.assertNotIn("provider-private-message", str(raised.exception))

    @patch("app.clients.gemini_client.genai.Client")
    def test_timeout_and_connection_errors_are_mapped(self, genai_client):
        cases = (
            (TimeoutException("private timeout detail"), LLMTimeoutError),
            (ConnectError("private connection detail"), LLMConnectionError),
        )
        for exception, error_type in cases:
            with self.subTest(error_type=error_type.__name__):
                sdk_context, _ = self.client_mock(side_effect=exception)
                genai_client.return_value = sdk_context
                with self.assertRaises(error_type):
                    GeminiClient(self.config).complete(
                        SYSTEM_PROMPT,
                        REQUIREMENT,
                    )


class GeminiServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env = patch.dict(
            os.environ,
            {
                "UC2_LLM_PROVIDER": "gemini",
                "GEMINI_API_KEY": "private-test-key",
                "GEMINI_MODEL": "configured-test-model",
                "GEMINI_TIMEOUT_SECONDS": "60",
                "UC2_LLM_MAX_OUTPUT_TOKENS": "3000",
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(app)
        self.complete_patcher = patch(
            "app.services.screen_service.GeminiClient.complete",
            return_value=result(json.dumps(valid_payload())),
        )
        self.complete = self.complete_patcher.start()
        self.addCleanup(self.complete_patcher.stop)
        self.groq_patcher = patch("app.services.screen_service.LLMClient.complete")
        self.groq_complete = self.groq_patcher.start()
        self.addCleanup(self.groq_patcher.stop)
        self.sleep_patcher = patch("app.services.screen_service.time.sleep")
        self.sleep = self.sleep_patcher.start()
        self.addCleanup(self.sleep_patcher.stop)
        self.jitter_patcher = patch(
            "app.services.screen_service.random.uniform",
            return_value=0.25,
        )
        self.jitter = self.jitter_patcher.start()
        self.addCleanup(self.jitter_patcher.stop)

    def post(self, requirement: str = REQUIREMENT):
        return self.client.post(ENDPOINT, json={"requirement": requirement})

    def test_gemini_provider_returns_normalized_valid_screen_and_token_limit(self):
        payload = valid_payload()
        payload["sections"][0]["id"] = " Appointment Details "
        payload["sections"][0]["components"][0].update(
            {
                "id": " Appointment Date ",
                "type": " StartDatePicker ",
            }
        )
        payload["sections"][0]["components"][1]["options"] = [
            " Morning ",
            "",
            "Afternoon",
            "Morning",
        ]
        self.complete.return_value = result(json.dumps(payload))

        with self.assertLogs("app.services.screen_service", level="INFO") as logs:
            response = self.post()

        self.assertEqual(response.status_code, 200)
        body = response.json()
        ScreenResponse.model_validate(body)
        self.assertEqual(body["sections"][0]["id"], "appointment-details")
        self.assertEqual(
            body["sections"][0]["components"][0]["type"],
            "DatePicker",
        )
        self.assertEqual(
            body["sections"][0]["components"][1]["options"],
            ["Morning", "Afternoon"],
        )
        self.assertEqual(body["sections"][0]["layout"], "two-column")
        self.assertEqual(
            body["sections"][1]["components"][0]["variant"],
            "primary",
        )
        self.assertEqual(body["design_tokens"]["primary_color"], "#2563EB")
        self.assertEqual(body["responsive_rules"][0]["breakpoint"], "768px")
        self.assertEqual(
            self.complete.call_args.kwargs["max_output_tokens"],
            3000,
        )
        self.groq_complete.assert_not_called()
        self.assertIn("provider=gemini", "\n".join(logs.output))
        self.sleep.assert_not_called()

    def assert_retried_after(self, first_failure, expected_delay: float) -> None:
        self.complete.side_effect = [
            first_failure,
            result(json.dumps(valid_payload())),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.sleep.assert_called_once_with(expected_delay)

    def test_distinct_requirements_can_produce_distinct_screens(self):
        first = valid_payload("Appointment Booking")
        second = valid_payload("Customer Registration")
        self.complete.side_effect = [
            result(json.dumps(first)),
            result(json.dumps(second)),
        ]

        appointment = self.post(REQUIREMENT)
        registration = self.post(
            "Create a customer registration screen with contact details."
        )

        self.assertEqual(appointment.status_code, 200)
        self.assertEqual(registration.status_code, 200)
        self.assertEqual(appointment.json()["screen_name"], "Appointment Booking")
        self.assertEqual(
            registration.json()["screen_name"],
            "Customer Registration",
        )
        self.assertEqual(self.complete.call_count, 2)

    def test_missing_gemini_key_returns_safe_configuration_error(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            response = self.post()

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private-test-key", response.text)
        self.complete.assert_not_called()

    def test_temporary_failure_retries_once_then_succeeds(self):
        self.complete.side_effect = [
            failure(LLMTemporaryProviderError, status=503, retry_after="0"),
            result(json.dumps(valid_payload())),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.sleep.assert_called_once_with(0.0)

    def test_gemini_503_without_retry_after_uses_bounded_jitter(self):
        self.complete.side_effect = [
            failure(LLMTemporaryProviderError, status=503),
            result(json.dumps(valid_payload())),
        ]

        with self.assertLogs("app.services.screen_service", level="INFO") as logs:
            response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.sleep.assert_called_once()
        delay = self.sleep.call_args.args[0]
        self.assertGreaterEqual(delay, 2.0)
        self.assertLessEqual(delay, 2.5)
        self.assertIn("use_case_id=uc02 provider=gemini", "\n".join(logs.output))
        self.assertIn("retry_delay_ms=2250", "\n".join(logs.output))
        self.assertIn("retry_reason=temporary_provider_error", "\n".join(logs.output))
        self.assertIn("next_attempt=2", "\n".join(logs.output))

    def test_gemini_408_retries_after_bounded_jitter(self):
        self.assert_retried_after(
            failure(LLMTemporaryProviderError, status=408),
            2.25,
        )

    def test_rate_limit_retries_once_then_succeeds(self):
        self.complete.side_effect = [
            failure(LLMRateLimitError, status=429),
            result(json.dumps(valid_payload())),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.assertGreaterEqual(self.sleep.call_args.args[0], 2.0)
        self.assertLessEqual(self.sleep.call_args.args[0], 2.5)

    def test_timeout_retries_once_then_succeeds(self):
        self.complete.side_effect = [
            failure(LLMTimeoutError),
            result(json.dumps(valid_payload())),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.assertGreaterEqual(self.sleep.call_args.args[0], 2.0)
        self.assertLessEqual(self.sleep.call_args.args[0], 2.5)

    def test_connection_failure_retries_after_bounded_jitter(self):
        self.assert_retried_after(
            failure(LLMConnectionError),
            2.25,
        )

    def test_valid_retry_after_three_seconds_is_honored(self):
        self.assert_retried_after(
            failure(LLMTemporaryProviderError, status=503, retry_after="3"),
            3.0,
        )

    def test_retry_after_above_limit_uses_bounded_jitter(self):
        self.assert_retried_after(
            failure(LLMTemporaryProviderError, status=503, retry_after="30"),
            2.25,
        )

    def test_invalid_retry_after_uses_bounded_jitter(self):
        self.assert_retried_after(
            failure(LLMTemporaryProviderError, status=503, retry_after="invalid"),
            2.25,
        )

    def test_temporary_failure_twice_returns_503(self):
        self.complete.side_effect = [
            failure(LLMTemporaryProviderError, status=503),
            failure(LLMTemporaryProviderError, status=503),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.complete.call_count, 2)
        self.sleep.assert_called_once_with(2.25)

    def test_timeout_twice_returns_504(self):
        self.complete.side_effect = [
            failure(LLMTimeoutError),
            failure(LLMTimeoutError),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 504)
        self.assertEqual(self.complete.call_count, 2)
        self.sleep.assert_called_once_with(2.25)

    def test_authentication_error_does_not_retry(self):
        self.complete.side_effect = failure(LLMAuthenticationError, status=403)

        response = self.post()

        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 1)
        self.sleep.assert_not_called()

    def test_model_not_found_does_not_retry(self):
        self.complete.side_effect = failure(LLMModelNotFoundError, status=404)

        response = self.post()

        self.assertEqual(response.status_code, 502)
        self.assertIn("model is unavailable", response.json()["detail"])
        self.assertEqual(self.complete.call_count, 1)
        self.sleep.assert_not_called()

    def test_permanent_bad_request_does_not_retry(self):
        self.complete.side_effect = failure(LLMBadRequestError, status=400)

        response = self.post()

        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 1)
        self.sleep.assert_not_called()

    def test_empty_output_is_repaired_once(self):
        self.complete.side_effect = [
            result(""),
            result(json.dumps(valid_payload())),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)
        self.assertIn("Repair this UC2 screen response", self.complete.call_args_list[1].args[0])

    def test_invalid_structured_output_is_repaired_once(self):
        invalid = valid_payload()
        invalid["sections"][0]["components"][0]["variant"] = "not-a-variant"
        self.complete.side_effect = [
            result(json.dumps(invalid)),
            result(json.dumps(valid_payload())),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.complete.call_count, 2)

    def test_invalid_repair_returns_502_without_a_third_call(self):
        self.complete.side_effect = [
            result(""),
            result("{invalid repair"),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def test_failed_retry_does_not_trigger_a_third_repair_call(self):
        self.complete.side_effect = [
            failure(LLMTemporaryProviderError, status=503),
            result("not-json"),
        ]

        response = self.post()

        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.complete.call_count, 2)

    def test_logs_and_errors_do_not_expose_sensitive_content(self):
        private_requirement = "Create a patient screen containing private name."
        private_output = '{"invalid":"private output"}'
        self.complete.side_effect = [
            result(private_output),
            result(private_output),
        ]

        with self.assertLogs(
            "app.services.screen_service",
            level="WARNING",
        ) as logs:
            response = self.post(private_requirement)

        log_text = "\n".join(logs.output)
        self.assertEqual(response.status_code, 502)
        self.assertNotIn(private_requirement, log_text)
        self.assertNotIn(private_output, log_text)
        self.assertNotIn("private-test-key", log_text)
        self.assertIn("provider=gemini", log_text)


if __name__ == "__main__":
    unittest.main()
