from copy import deepcopy
import unittest

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.schemas.form import FormField, FormRequest, FormResponse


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

	def test_uc3_route_appears_in_openapi(self) -> None:
		paths = self.client.get("/openapi.json").json()["paths"]
		self.assertIn("/api/v1/use-cases/uc03/generate", paths)

	def test_valid_request_returns_http_200(self) -> None:
		response = self.client.post(
			"/api/v1/use-cases/uc03/generate",
			json={"requirement": "Create a personal loan application form."},
		)
		self.assertEqual(response.status_code, 200)

	def test_invalid_request_returns_http_422(self) -> None:
		response = self.client.post(
			"/api/v1/use-cases/uc03/generate",
			json={"requirement": "short"},
		)
		self.assertEqual(response.status_code, 422)

	def test_response_contains_personal_loan_form_contract(self) -> None:
		response = self.client.post(
			"/api/v1/use-cases/uc03/generate",
			json={"requirement": "Create a personal loan application form."},
		)
		payload = response.json()
		self.assertEqual(payload["form_name"], "Personal Loan Application")
		self.assertEqual(
			[section["id"] for section in payload["sections"]],
			[
				"applicant-details",
				"employment-details",
				"loan-details",
				"supporting-documents",
				"declarations",
			],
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
		self.assertEqual(fields["income-proof"]["type"], "FileUpload")
		self.assertEqual(len(payload["actions"]), 4)
		self.assertEqual(payload["responsive_rules"][0]["breakpoint"], "768px")

	def test_mock_response_is_deterministic_for_different_requirements(self) -> None:
		first = self.client.post(
			"/api/v1/use-cases/uc03/generate",
			json={"requirement": "Create a personal loan application form."},
		)
		second = self.client.post(
			"/api/v1/use-cases/uc03/generate",
			json={"requirement": "Build a responsive loan request form."},
		)
		self.assertEqual(first.json(), second.json())

	def test_uc1_and_uc2_routes_remain_available(self) -> None:
		paths = self.client.get("/openapi.json").json()["paths"]
		self.assertIn("/wireframe/generate", paths)
		self.assertIn("/api/v1/use-cases/uc02/generate", paths)
