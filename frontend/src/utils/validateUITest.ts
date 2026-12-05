import type {
  UITestCase,
  UITestCategory,
  UITestContentType,
  UITestDataItem,
  UITestLevel,
  UITestPriority,
  UITestSuiteResponse,
  UITestSuiteSummary,
} from "../types/uiTest";

const DISCLAIMER =
  "Generated test specifications require review before execution.";
const ID_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const CONTENT_TYPES = new Set<UITestContentType>([
  "requirement",
  "screen",
  "form",
]);
const CATEGORIES = new Set<UITestCategory>([
  "positive",
  "negative",
  "boundary",
  "validation",
  "conditional",
  "accessibility",
  "responsive",
  "file-upload",
  "keyboard",
  "status",
]);
const PRIORITIES = new Set<UITestPriority>([
  "critical",
  "high",
  "medium",
  "low",
]);
const LEVELS = new Set<UITestLevel>([
  "unit",
  "component",
  "integration",
  "end-to-end",
]);
const SUMMARY_KEYS = [
  "total",
  "critical_priority",
  "high_priority",
  "medium_priority",
  "low_priority",
  "positive",
  "negative",
  "boundary",
  "validation",
  "conditional",
  "accessibility",
  "responsive",
  "file_upload",
  "keyboard",
  "status",
] as const satisfies readonly (keyof UITestSuiteSummary)[];
const PRIORITY_KEYS = [
  "critical_priority",
  "high_priority",
  "medium_priority",
  "low_priority",
] as const;
const CATEGORY_KEYS = [
  "positive",
  "negative",
  "boundary",
  "validation",
  "conditional",
  "accessibility",
  "responsive",
  "file_upload",
  "keyboard",
  "status",
] as const;
const EXECUTABLE_OR_SENSITIVE_PATTERN =
  /<\s*\/?\s*[a-z][^>]*>|javascript\s*:|data\s*:\s*text\/html|\b(?:eval|exec)\s*\(|\b(?:sudo|curl|wget|powershell|cmd\.exe)\b|^\s*(?:echo|cat|rm|mkdir|touch|chmod|bash|sh|zsh|python3?|node|npm|powershell|cmd(?:\.exe)?)\s+|\brm\s+-rf\b|\b(?:select\s+.+\s+from|insert\s+into|update\s+\w+\s+set|delete\s+from|drop\s+(?:table|database)|alter\s+table)\b|\b(?:api[_ -]?key|password|secret|token|authorization|bearer)\s*[:=]\s*\S+/i;
const SENSITIVE_VALUE_PATTERN =
  /\b\d{7,}\b|\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|(?<!\d)(?:\+?1[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}(?!\d)|\bbearer\s+[A-Z0-9._~-]{12,}/i;
const EXECUTION_CLAIM_PATTERN =
  /\b(?:has|have|was|were|already)\s+(?:been\s+)?(?:passed|executed|run successfully)\b|\bpassed successfully\b|\b(?:test|tests|test case|test suite)\s+(?:has\s+)?(?:passed|executed|ran)\b/i;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isText(value: unknown, maximum: number): value is string {
  return (
    typeof value === "string" &&
    value.trim().length > 0 &&
    value.length <= maximum &&
    !EXECUTABLE_OR_SENSITIVE_PATTERN.test(value) &&
    !EXECUTION_CLAIM_PATTERN.test(value)
  );
}

function isUniqueTextArray(
  value: unknown,
  minimum: number,
  maximum: number,
  maxLength: number,
  unique = true,
): value is string[] {
  if (
    !Array.isArray(value) ||
    value.length < minimum ||
    value.length > maximum ||
    !value.every((item) => isText(item, maxLength))
  ) {
    return false;
  }
  if (!unique) return true;
  const normalized = value.map((item) => item.trim().toLowerCase());
  return new Set(normalized).size === normalized.length;
}

function isIdArray(
  value: unknown,
  maximum: number,
  optional: boolean,
): value is string[] | undefined {
  if (value === undefined && optional) return true;
  if (!Array.isArray(value) || value.length > maximum) return false;
  if (
    !value.every(
      (item) => typeof item === "string" && ID_PATTERN.test(item),
    )
  ) {
    return false;
  }
  return new Set(value).size === value.length;
}

function isTestDataItem(value: unknown): value is UITestDataItem {
  return (
    isRecord(value) &&
    isText(value.name, 80) &&
    isText(value.value, 500) &&
    isText(value.description, 300) &&
    !SENSITIVE_VALUE_PATTERN.test(value.name) &&
    !SENSITIVE_VALUE_PATTERN.test(value.value) &&
    !SENSITIVE_VALUE_PATTERN.test(value.description)
  );
}

function isTestCase(value: unknown): value is UITestCase {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    ID_PATTERN.test(value.id) &&
    isText(value.title, 160) &&
    isText(value.description, 500) &&
    typeof value.category === "string" &&
    CATEGORIES.has(value.category as UITestCategory) &&
    typeof value.priority === "string" &&
    PRIORITIES.has(value.priority as UITestPriority) &&
    typeof value.level === "string" &&
    LEVELS.has(value.level as UITestLevel) &&
    isIdArray(value.source_ids, 20, true) &&
    isUniqueTextArray(value.preconditions, 0, 15, Number.MAX_SAFE_INTEGER) &&
    Array.isArray(value.test_data) &&
    value.test_data.length <= 20 &&
    value.test_data.every(isTestDataItem) &&
    isUniqueTextArray(value.steps, 1, 30, Number.MAX_SAFE_INTEGER, false) &&
    isUniqueTextArray(
      value.expected_results,
      1,
      20,
      Number.MAX_SAFE_INTEGER,
      false,
    ) &&
    isUniqueTextArray(value.tags, 1, 15, Number.MAX_SAFE_INTEGER) &&
    value.tags.every((tag) => ID_PATTERN.test(tag))
  );
}

function isSummary(value: unknown): value is UITestSuiteSummary {
  return (
    isRecord(value) &&
    SUMMARY_KEYS.every(
      (key) =>
        typeof value[key] === "number" &&
        Number.isInteger(value[key]) &&
        (value[key] as number) >= 0 &&
        (value[key] as number) <= 999,
    )
  );
}

export function isUITestSuiteResponse(
  value: unknown,
): value is UITestSuiteResponse {
  if (
    !isRecord(value) ||
    !isText(value.suite_name, 160) ||
    !isText(value.suite_description, 500) ||
    typeof value.source_type !== "string" ||
    !CONTENT_TYPES.has(value.source_type as UITestContentType) ||
    value.generation_disclaimer !== DISCLAIMER ||
    !isSummary(value.summary) ||
    !Array.isArray(value.test_cases) ||
    value.test_cases.length < 1 ||
    value.test_cases.length > 50 ||
    !value.test_cases.every(isTestCase) ||
    !isUniqueTextArray(value.coverage_notes, 1, 20, 400)
  ) {
    return false;
  }

  const cases = value.test_cases as UITestCase[];
  const ids = cases.map((testCase) => testCase.id);
  if (new Set(ids).size !== ids.length) return false;

  const summary = value.summary as UITestSuiteSummary;
  const priorityCounts: Record<(typeof PRIORITY_KEYS)[number], number> = {
    critical_priority: cases.filter((testCase) => testCase.priority === "critical").length,
    high_priority: cases.filter((testCase) => testCase.priority === "high").length,
    medium_priority: cases.filter((testCase) => testCase.priority === "medium").length,
    low_priority: cases.filter((testCase) => testCase.priority === "low").length,
  };
  const categoryCounts: Record<(typeof CATEGORY_KEYS)[number], number> = {
    positive: cases.filter((testCase) => testCase.category === "positive").length,
    negative: cases.filter((testCase) => testCase.category === "negative").length,
    boundary: cases.filter((testCase) => testCase.category === "boundary").length,
    validation: cases.filter((testCase) => testCase.category === "validation").length,
    conditional: cases.filter((testCase) => testCase.category === "conditional").length,
    accessibility: cases.filter((testCase) => testCase.category === "accessibility").length,
    responsive: cases.filter((testCase) => testCase.category === "responsive").length,
    file_upload: cases.filter((testCase) => testCase.category === "file-upload").length,
    keyboard: cases.filter((testCase) => testCase.category === "keyboard").length,
    status: cases.filter((testCase) => testCase.category === "status").length,
  };

  return (
    summary.total === cases.length &&
    PRIORITY_KEYS.reduce((total, key) => total + summary[key], 0) ===
      summary.total &&
    CATEGORY_KEYS.reduce((total, key) => total + summary[key], 0) ===
      summary.total &&
    PRIORITY_KEYS.every((key) => summary[key] === priorityCounts[key]) &&
    CATEGORY_KEYS.every((key) => summary[key] === categoryCounts[key])
  );
}

export function validateUITestSuiteResponse(
  value: unknown,
): UITestSuiteResponse {
  if (!isUITestSuiteResponse(value)) {
    throw new Error("The backend returned an invalid UC13 UI test suite.");
  }
  return value;
}
