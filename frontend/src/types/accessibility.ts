export type AccessibilityContentType = "screen" | "form" | "requirement";

export type AccessibilityContent =
  | string
  | Record<string, unknown>;

export interface AccessibilityReviewRequest {
  content_type: AccessibilityContentType;
  content: AccessibilityContent;
}

export type AccessibilitySeverity = "critical" | "high" | "medium" | "low";

export type AccessibilityCategory =
  | "structure"
  | "forms"
  | "labels"
  | "keyboard"
  | "focus"
  | "contrast"
  | "errors"
  | "instructions"
  | "responsive"
  | "semantics"
  | "status"
  | "content";

export interface AccessibilityReviewSummary {
  critical: number;
  high: number;
  medium: number;
  low: number;
}

export interface AccessibilityFinding {
  id: string;
  severity: AccessibilitySeverity;
  category: AccessibilityCategory;
  criterion: string;
  issue: string;
  impact: string;
  recommendation: string;
  component_id?: string | null;
  example_fix?: string | null;
}

export interface AccessibilityStrength {
  id: string;
  category: AccessibilityCategory;
  description: string;
}

export interface AccessibilityReviewResponse {
  review_name: string;
  review_disclaimer: string;
  accessibility_score: number;
  summary: AccessibilityReviewSummary;
  findings: AccessibilityFinding[];
  strengths: AccessibilityStrength[];
  reviewed_standards: string[];
}