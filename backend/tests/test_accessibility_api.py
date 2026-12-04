import copy
import unittest

from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import app
from app.schemas.accessibility import (
    REVIEW_DISCLAIMER,
    AccessibilityReviewRequest,
    AccessibilityReviewResponse,
)
from app.services.accessibility_service import AccessibilityService


ENDPOINT = "/api/v1/use-cases/uc06/review"
VALID_REQUIREMENT = "Review the customer deposit form for accessibility."


def valid_response_payload() -> dict:
    return AccessibilityService.review(
        AccessibilityReviewRequest(
            content_type="form",
            content={"form_name": "Customer Deposit", "sections": []},
        )
    ).model_dump()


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


class AccessibilityApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)

    def post(self, content_type: str = "form", content: object | None = None):
        if content is None:
            content = {"form_name": "Customer Deposit", "sections": []}
        return self.client.post(
            ENDPOINT,
            json={"content_type": content_type, "content": content},
        )

    def test_uc06_route_is_in_openapi(self) -> None:
        paths = self.client.get("/openapi.json").json()["paths"]
        self.assertIn(ENDPOINT, paths)

    def test_valid_request_returns_http_200(self) -> None:
        response = self.post()
        self.assertEqual(response.status_code, 200)

    def test_invalid_request_returns_http_422(self) -> None:
        response = self.post(content={})
        self.assertEqual(response.status_code, 422)

    def test_response_score_is_74(self) -> None:
        self.assertEqual(self.post().json()["accessibility_score"], 74)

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


if __name__ == "__main__":
    unittest.main()