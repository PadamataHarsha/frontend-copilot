import assert from "node:assert/strict";
import test from "node:test";

import {
  getUITestSuiteResponseValidationFailure,
  isUITestSuiteResponse,
  validateUITestSuiteResponse,
} from "../src/utils/validateUITest.ts";
import {
  fileUploadResponse,
  formResponse,
  repairedResponse,
  requirementResponse,
  screenResponse,
  screenSubmittedIds,
} from "./fixtures/uitestResponses.mjs";

const fixtures = [
  ["requirement with empty source IDs and test data", requirementResponse],
  ["screen with grounded source IDs", screenResponse],
  ["form with safe structured test data", formResponse],
  ["repaired natural-language response", repairedResponse],
  ["file-upload category and summary", fileUploadResponse],
];

for (const [name, response] of fixtures) {
  test(`accepts ${name}`, () => {
    assert.equal(isUITestSuiteResponse(response), true);
    assert.equal(validateUITestSuiteResponse(response), response);
  });
}

test("screen source IDs are grounded in submitted control IDs", () => {
  assert.deepEqual(
    screenResponse.test_cases[0].source_ids,
    screenSubmittedIds,
  );
});

test("reports safe failure details without exposing text", () => {
  const invalidResponse = structuredClone(requirementResponse);
  invalidResponse.test_cases[0].steps[0] = "rm -rf /PRIVATE_TEST_VALUE";

  assert.deepEqual(getUITestSuiteResponseValidationFailure(invalidResponse), {
    path: "test_cases[0].steps[0]",
    expected: "safe natural-language text",
    actual: "string",
  });
  assert.throws(
    () => validateUITestSuiteResponse(invalidResponse),
    { message: "The backend returned an invalid UC13 UI test suite." },
  );
});

test("requires source_ids because FastAPI serializes its default list", () => {
  const missingSourceIds = structuredClone(requirementResponse);
  delete missingSourceIds.test_cases[0].source_ids;

  assert.equal(
    getUITestSuiteResponseValidationFailure(missingSourceIds)?.path,
    "test_cases[0].source_ids",
  );
});

test("keeps non-reserved email domains unsafe in test data", () => {
  const invalidResponse = structuredClone(formResponse);
  invalidResponse.test_cases[0].test_data[0].value = "employee@example.com";

  assert.equal(
    getUITestSuiteResponseValidationFailure(invalidResponse)?.path,
    "test_cases[0].test_data[0].value",
  );
});