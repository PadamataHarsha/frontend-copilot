import type {
  UITestCase,
  UITestCategory,
  UITestContentType,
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
const UNSAFE_NATURAL_LANGUAGE_PATTERN =
  /<\s*script\b[^>]*>|<\/\s*script\s*>|javascript\s*:|data\s*:\s*text\/html|\b(?:eval|exec)\s*\(|(?:^|[\n;&|]\s*)(?:sudo\s+)?(?:curl|wget|powershell|cmd\.exe|echo|cat|rm|mkdir|touch|chmod|bash|sh|zsh|python3?|node|npm)\s+|\brm\s+-rf\b|\b(?:update\s+\w+\s+set|delete\s+from|drop\s+(?:table|database)|truncate\s+table|alter\s+table)\b|(?:^|[\n;&|]\s*)(?:pytest|jest|vitest|mocha)\b|\b(?:npx\s+playwright\s+test|playwright\s+test|cypress\s+run|npm\s+test|python\s+-m\s+(?:pytest|unittest))\b|\b(?:describe|it|test|expect)\s*\(/i;
const EXECUTABLE_OR_SENSITIVE_PATTERN =
  /<\s*\/?\s*[a-z][^>]*>|javascript\s*:|data\s*:\s*text\/html|\b(?:eval|exec)\s*\(|\b(?:sudo|curl|wget|powershell|cmd\.exe)\b|\bAIza[0-9A-Za-z_-]{30,}\b|^\s*(?:echo|cat|rm|mkdir|touch|chmod|bash|sh|zsh|python3?|node|npm|powershell|cmd(?:\.exe)?)\s+|\brm\s+-rf\b|\b(?:update\s+\w+\s+set|delete\s+from|drop\s+(?:table|database)|alter\s+table)\b|\b(?:api[_ -]?key|password|secret|token|authorization|bearer)\s*[:=]\s*\S+/i;
const SQL_SELECT_PATTERN = /\bselect\s+.+\s+from\b/i;
const UI_DROPDOWN_SELECTION_PATTERN =
  /^\s*select\s+(?:(?:a|an|the|valid|your)\s+)?[\w-]+(?:\s+[\w-]+)*\s+from\s+(?:the\s+)?[\w-]+(?:\s+[\w-]+)*\s+dropdown\.?\s*$/i;
const SENSITIVE_VALUE_PATTERN =
  /\b\d{7,}\b|\b(?!(?:[A-Z0-9._%+-]+@[A-Z0-9.-]+\.test)(?![A-Z0-9.-])\b)[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b|(?<!\d)(?:\+?1[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}(?!\d)|\b(?:bearer\s+)[A-Z0-9._~-]{12,}/i;
const EXECUTION_CLAIM_PATTERN =
  /\b(?:run|execute|automate|invoke)\s+(?:(?:the|a|an)\s+)?(?:automated\s+)?(?:tests?|test\s+(?:script|suite|case|runner))\b|\b(?:(?:the|all)\s+)?(?:generated\s+)?(?:tests?|test\s+(?:script|suite|case)|suite)\s+(?:(?:has|have|was|were)\s+)?(?:been\s+)?(?:run|ran|executed|passed|failed|succeeded|completed)\b/i;

export interface UITestSuiteValidationFailure {
  path: string;
  expected: string;
  actual: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function actualType(value: unknown): string {
  if (value === null) return "null";
  if (Array.isArray(value)) return "array";
  return typeof value;
}

function failure(
  path: string,
  expected: string,
  value: unknown,
): UITestSuiteValidationFailure {
  return { path, expected, actual: actualType(value) };
}

function textFailure(
  value: unknown,
  path: string,
  minimum: number,
  maximum: number,
  rule: "natural" | "test-data-value" = "natural",
): UITestSuiteValidationFailure | null {
  if (typeof value !== "string") {
    return failure(path, "string", value);
  }
  const normalized = value.trim();
  if (normalized.length < minimum) {
    return failure(path, "nonblank string", value);
  }
  if ([...normalized].length > maximum) {
    return failure(path, `string of at most ${maximum} characters`, value);
  }
  if (rule === "natural") {
    return UNSAFE_NATURAL_LANGUAGE_PATTERN.test(normalized)
      ? failure(path, "safe natural-language text", value)
      : null;
  }
  if (
    EXECUTABLE_OR_SENSITIVE_PATTERN.test(normalized) ||
    (SQL_SELECT_PATTERN.test(normalized) &&
      !UI_DROPDOWN_SELECTION_PATTERN.test(normalized)) ||
    EXECUTION_CLAIM_PATTERN.test(normalized) ||
    SENSITIVE_VALUE_PATTERN.test(normalized)
  ) {
    return failure(path, "safe synthetic test-data value", value);
  }
  return null;
}

function textArrayFailure(
  value: unknown,
  path: string,
  minimum: number,
  maximum: number,
  maxItemLength: number,
  unique: boolean,
): UITestSuiteValidationFailure | null {
  if (!Array.isArray(value)) {
    return failure(path, "array of strings", value);
  }
  if (value.length < minimum || value.length > maximum) {
    return failure(path, `array length ${minimum}..${maximum}`, value);
  }
  const seen = new Set<string>();
  for (const [index, item] of value.entries()) {
    const itemFailure = textFailure(item, `${path}[${index}]`, 1, maxItemLength);
    if (itemFailure) return itemFailure;
    if (unique && typeof item === "string") {
      const normalized = item.trim().toLowerCase();
      if (seen.has(normalized)) {
        return failure(`${path}[${index}]`, "unique string", item);
      }
      seen.add(normalized);
    }
  }
  return null;
}

function idArrayFailure(
  value: unknown,
  path: string,
  maximum: number,
): UITestSuiteValidationFailure | null {
  if (!Array.isArray(value)) return failure(path, "array of IDs", value);
  if (value.length > maximum) {
    return failure(path, `array of at most ${maximum} IDs`, value);
  }
  const seen = new Set<string>();
  for (const [index, item] of value.entries()) {
    if (typeof item !== "string" || !ID_PATTERN.test(item)) {
      return failure(`${path}[${index}]`, "lowercase kebab-case ID", item);
    }
    if (seen.has(item)) {
      return failure(`${path}[${index}]`, "unique ID", item);
    }
    seen.add(item);
  }
  return null;
}

function caseFailure(
  value: unknown,
  path: string,
): UITestSuiteValidationFailure | null {
  if (!isRecord(value)) return failure(path, "object", value);
  const idFailure = textFailure(value.id, `${path}.id`, 1, Number.MAX_SAFE_INTEGER);
  if (idFailure || typeof value.id !== "string" || !ID_PATTERN.test(value.id)) {
    return idFailure ?? failure(`${path}.id`, "lowercase kebab-case ID", value.id);
  }
  for (const [key, maximum] of [["title", 160], ["description", 500]] as const) {
    const textResult = textFailure(value[key], `${path}.${key}`, 1, maximum);
    if (textResult) return textResult;
  }
  if (typeof value.category !== "string" || !CATEGORIES.has(value.category as UITestCategory)) {
    return failure(`${path}.category`, "supported category", value.category);
  }
  if (typeof value.priority !== "string" || !PRIORITIES.has(value.priority as UITestPriority)) {
    return failure(`${path}.priority`, "supported priority", value.priority);
  }
  if (typeof value.level !== "string" || !LEVELS.has(value.level as UITestLevel)) {
    return failure(`${path}.level`, "supported test level", value.level);
  }
  const sourceFailure = idArrayFailure(value.source_ids, `${path}.source_ids`, 20);
  if (sourceFailure) return sourceFailure;
  const preconditionFailure = textArrayFailure(
    value.preconditions,
    `${path}.preconditions`,
    0,
    15,
    Number.MAX_SAFE_INTEGER,
    true,
  );
  if (preconditionFailure) return preconditionFailure;
  if (!Array.isArray(value.test_data) || value.test_data.length > 20) {
    return failure(`${path}.test_data`, "array with at most 20 items", value.test_data);
  }
  for (const [index, item] of value.test_data.entries()) {
    const itemPath = `${path}.test_data[${index}]`;
    if (!isRecord(item)) return failure(itemPath, "test-data object", item);
    if (Object.keys(item).some((key) => !["name", "value", "description"].includes(key))) {
      return failure(itemPath, "object with only name, value, description", item);
    }
    for (const [key, maximum] of [["name", 80], ["description", 300]] as const) {
      const textResult = textFailure(item[key], `${itemPath}.${key}`, 1, maximum);
      if (textResult) return textResult;
    }
    const valueFailure = textFailure(item.value, `${itemPath}.value`, 1, 500, "test-data-value");
    if (valueFailure) return valueFailure;
  }
  const stepFailure = textArrayFailure(
    value.steps,
    `${path}.steps`,
    1,
    30,
    Number.MAX_SAFE_INTEGER,
    false,
  );
  if (stepFailure) return stepFailure;
  const resultFailure = textArrayFailure(
    value.expected_results,
    `${path}.expected_results`,
    1,
    20,
    Number.MAX_SAFE_INTEGER,
    false,
  );
  if (resultFailure) return resultFailure;
  const tagFailure = idArrayFailure(value.tags, `${path}.tags`, 15);
  if (tagFailure) return tagFailure;
  if (!Array.isArray(value.tags) || value.tags.length < 1) {
    return failure(`${path}.tags`, "array with at least one tag", value.tags);
  }
  return null;
}

function summaryFailure(value: unknown): UITestSuiteValidationFailure | null {
  if (!isRecord(value)) return failure("summary", "object", value);
  for (const key of SUMMARY_KEYS) {
    const count = value[key];
    if (typeof count !== "number" || !Number.isInteger(count) || count < 0 || count > 999) {
      return failure(`summary.${key}`, "integer from 0 to 999", count);
    }
  }
  return null;
}

export function isUITestSuiteResponse(
  value: unknown,
): value is UITestSuiteResponse {
  return getUITestSuiteResponseValidationFailure(value) === null;
}

export function getUITestSuiteResponseValidationFailure(
  value: unknown,
): UITestSuiteValidationFailure | null {
  if (!isRecord(value)) return failure("$", "object", value);

  const suiteNameFailure = textFailure(value.suite_name, "suite_name", 1, 160);
  if (suiteNameFailure) return suiteNameFailure;
  const suiteDescriptionFailure = textFailure(
    value.suite_description,
    "suite_description",
    1,
    500,
  );
  if (suiteDescriptionFailure) return suiteDescriptionFailure;
  if (typeof value.source_type !== "string" || !CONTENT_TYPES.has(value.source_type as UITestContentType)) {
    return failure("source_type", "requirement, screen, or form", value.source_type);
  }
  if (value.generation_disclaimer !== DISCLAIMER) {
    return failure("generation_disclaimer", "exact required disclaimer", value.generation_disclaimer);
  }

  const summaryResult = summaryFailure(value.summary);
  if (summaryResult) return summaryResult;
  if (!Array.isArray(value.test_cases)) {
    return failure("test_cases", "array of test cases", value.test_cases);
  }
  if (value.test_cases.length < 1 || value.test_cases.length > 50) {
    return failure("test_cases", "array length 1..50", value.test_cases);
  }
  for (const [index, testCase] of value.test_cases.entries()) {
    const caseResult = caseFailure(testCase, `test_cases[${index}]`);
    if (caseResult) return caseResult;
  }
  const coverageResult = textArrayFailure(
    value.coverage_notes,
    "coverage_notes",
    1,
    20,
    Number.MAX_SAFE_INTEGER,
    true,
  );
  if (coverageResult) return coverageResult;

  const cases = value.test_cases as UITestCase[];
  const ids = cases.map((testCase) => testCase.id);
  if (new Set(ids).size !== ids.length) {
    return failure("test_cases", "unique test-case IDs", value.test_cases);
  }
  const summary = value.summary as UITestSuiteSummary;
  if (summary.total !== cases.length) {
    return failure("summary.total", "number of test cases", summary.total);
  }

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
  if (PRIORITY_KEYS.reduce((total, key) => total + summary[key], 0) !== summary.total) {
    return failure("summary", "priority counts sum to total", value.summary);
  }
  if (CATEGORY_KEYS.reduce((total, key) => total + summary[key], 0) !== summary.total) {
    return failure("summary", "category counts sum to total", value.summary);
  }
  for (const key of PRIORITY_KEYS) {
    if (summary[key] !== priorityCounts[key]) {
      return failure(`summary.${key}`, "count matching test cases", summary[key]);
    }
  }
  for (const key of CATEGORY_KEYS) {
    if (summary[key] !== categoryCounts[key]) {
      return failure(`summary.${key}`, "count matching test cases", summary[key]);
    }
  }
  return null;
}

export function getUITestSuiteResponseFailurePath(
  value: unknown,
): string | null {
  return getUITestSuiteResponseValidationFailure(value)?.path ?? null;
}

export function validateUITestSuiteResponse(
  value: unknown,
): UITestSuiteResponse {
  if (getUITestSuiteResponseValidationFailure(value) !== null) {
    throw new Error("The backend returned an invalid UC13 UI test suite.");
  }
  return value as UITestSuiteResponse;
}
