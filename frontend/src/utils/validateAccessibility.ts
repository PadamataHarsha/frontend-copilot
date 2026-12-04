import type {
  AccessibilityCategory,
  AccessibilityFinding,
  AccessibilityReviewResponse,
  AccessibilityReviewSummary,
  AccessibilitySeverity,
  AccessibilityStrength,
} from "../types/accessibility";

const REVIEW_DISCLAIMER =
  "AI-assisted review; not a WCAG conformance certification.";

const SEVERITIES = new Set<AccessibilitySeverity>([
  "critical",
  "high",
  "medium",
  "low",
]);

const CATEGORIES = new Set<AccessibilityCategory>([
  "structure",
  "forms",
  "labels",
  "keyboard",
  "focus",
  "contrast",
  "errors",
  "instructions",
  "responsive",
  "semantics",
  "status",
  "content",
]);

const ID_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const SUMMARY_KEYS = ["critical", "high", "medium", "low"] as const;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNonblankString(value: unknown, maximumLength: number): value is string {
  return (
    typeof value === "string" &&
    value.trim().length > 0 &&
    value.length <= maximumLength
  );
}

function isId(value: unknown): value is string {
  return typeof value === "string" && ID_PATTERN.test(value);
}

function isCategory(value: unknown): value is AccessibilityCategory {
  return typeof value === "string" && CATEGORIES.has(value as AccessibilityCategory);
}

function isSeverity(value: unknown): value is AccessibilitySeverity {
  return typeof value === "string" && SEVERITIES.has(value as AccessibilitySeverity);
}

function isOptionalText(
  value: unknown,
  maximumLength: number,
): value is string | null | undefined {
  return (
    value === undefined ||
    value === null ||
    isNonblankString(value, maximumLength)
  );
}

function isSummary(value: unknown): value is AccessibilityReviewSummary {
  return (
    isRecord(value) &&
    SUMMARY_KEYS.every(
      (key) =>
        Number.isInteger(value[key]) &&
        typeof value[key] === "number" &&
        (value[key] as number) >= 0 &&
        (value[key] as number) <= 999,
    )
  );
}

function isFinding(value: unknown): value is AccessibilityFinding {
  return (
    isRecord(value) &&
    isId(value.id) &&
    isSeverity(value.severity) &&
    isCategory(value.category) &&
    isNonblankString(value.criterion, 160) &&
    isNonblankString(value.issue, 600) &&
    isNonblankString(value.impact, 600) &&
    isNonblankString(value.recommendation, 600) &&
    (value.component_id === undefined ||
      value.component_id === null ||
      isId(value.component_id)) &&
    isOptionalText(value.example_fix, 600)
  );
}

function isStrength(value: unknown): value is AccessibilityStrength {
  return (
    isRecord(value) &&
    isId(value.id) &&
    isCategory(value.category) &&
    isNonblankString(value.description, 400)
  );
}

export function isAccessibilityReviewResponse(
  value: unknown,
): value is AccessibilityReviewResponse {
  if (
    !isRecord(value) ||
    !isNonblankString(value.review_name, 150) ||
    value.review_disclaimer !== REVIEW_DISCLAIMER ||
    !Number.isInteger(value.accessibility_score) ||
    typeof value.accessibility_score !== "number" ||
    value.accessibility_score < 0 ||
    value.accessibility_score > 100 ||
    !isSummary(value.summary) ||
    !Array.isArray(value.findings) ||
    value.findings.length > 50 ||
    !value.findings.every(isFinding) ||
    !Array.isArray(value.strengths) ||
    value.strengths.length > 20 ||
    !value.strengths.every(isStrength) ||
    !Array.isArray(value.reviewed_standards) ||
    value.reviewed_standards.length < 1 ||
    value.reviewed_standards.length > 5 ||
    !value.reviewed_standards.every((standard) => isNonblankString(standard, Number.MAX_SAFE_INTEGER))
  ) {
    return false;
  }

  const findings = value.findings as AccessibilityFinding[];
  const strengths = value.strengths as AccessibilityStrength[];
  const summary = value.summary as AccessibilityReviewSummary;
  const standards = value.reviewed_standards as string[];
  const findingIds = findings.map((finding) => finding.id);
  const strengthIds = strengths.map((strength) => strength.id);

  if (
    new Set(findingIds).size !== findingIds.length ||
    new Set(strengthIds).size !== strengthIds.length ||
    findingIds.some((id) => strengthIds.includes(id)) ||
    new Set(standards.map((standard) => standard.trim())).size !== standards.length
  ) {
    return false;
  }

  const counts: AccessibilityReviewSummary = {
    critical: findings.filter((finding) => finding.severity === "critical").length,
    high: findings.filter((finding) => finding.severity === "high").length,
    medium: findings.filter((finding) => finding.severity === "medium").length,
    low: findings.filter((finding) => finding.severity === "low").length,
  };

  return SUMMARY_KEYS.every((key) => summary[key] === counts[key]);
}

export function validateAccessibilityReviewResponse(
  value: unknown,
): AccessibilityReviewResponse {
  if (!isAccessibilityReviewResponse(value)) {
    throw new Error("The backend returned an invalid UC6 accessibility review.");
  }

  return value;
}