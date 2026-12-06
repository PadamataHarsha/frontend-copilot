const DISCLAIMER =
  "Generated test specifications require review before execution.";

const baseCase = {
  id: "tc-001",
  title: "Review the submitted request",
  description: "Verify that the submitted request can be reviewed.",
  category: "positive",
  priority: "high",
  level: "component",
  source_ids: [],
  preconditions: [],
  test_data: [],
  steps: ["Select Submit Request"],
  expected_results: ["The request is submitted."],
  tags: ["functional"],
};

function makeSummary(testCase) {
  const summary = {
    total: 1,
    critical_priority: 0,
    high_priority: 0,
    medium_priority: 0,
    low_priority: 0,
    positive: 0,
    negative: 0,
    boundary: 0,
    validation: 0,
    conditional: 0,
    accessibility: 0,
    responsive: 0,
    file_upload: 0,
    keyboard: 0,
    status: 0,
  };
  summary[`${testCase.priority}_priority`] = 1;
  summary[testCase.category.replaceAll("-", "_")] = 1;
  return summary;
}

function makeResponse(sourceType, testCase) {
  return {
    suite_name: "Request UI Test Suite",
    suite_description: "Tests for reviewing a submitted request.",
    source_type: sourceType,
    summary: makeSummary(testCase),
    test_cases: [testCase],
    coverage_notes: ["Covers request submission and status."],
    generation_disclaimer: DISCLAIMER,
  };
}

export const requirementResponse = makeResponse("requirement", {
  ...baseCase,
  steps: ["Select a valid leave type from the leave type dropdown"],
});

export const screenSubmittedIds = ["leave-type", "submit-request"];

export const screenResponse = makeResponse("screen", {
  ...baseCase,
  source_ids: screenSubmittedIds,
});

export const formResponse = makeResponse("form", {
  ...baseCase,
  test_data: [
    {
      name: "contact-email",
      value: "employee@example.test",
      description: "Reserved synthetic email",
    },
  ],
});

export const repairedResponse = makeResponse("requirement", {
  ...baseCase,
  steps: ["Select a leave type from the available leave type dropdown."],
  expected_results: [
    "The leave request is completed and its status is announced.",
  ],
});

export const fileUploadResponse = makeResponse("form", {
  ...baseCase,
  category: "file-upload",
  tags: ["file-upload"],
});