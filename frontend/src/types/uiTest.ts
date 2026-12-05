export type UITestContentType = "requirement" | "screen" | "form";

export type UITestContent =
  | string
  | Record<string, unknown>;

export type UITestFocus =
  | "functional"
  | "validation"
  | "negative"
  | "boundary"
  | "conditional"
  | "accessibility"
  | "responsive"
  | "file-upload"
  | "keyboard"
  | "status";

export interface UITestSuiteRequest {
  content_type: UITestContentType;
  content: UITestContent;
  test_focus?: UITestFocus[];
}

export type UITestCategory =
  | "positive"
  | "negative"
  | "boundary"
  | "validation"
  | "conditional"
  | "accessibility"
  | "responsive"
  | "file-upload"
  | "keyboard"
  | "status";

export type UITestPriority = "critical" | "high" | "medium" | "low";

export type UITestLevel =
  | "unit"
  | "component"
  | "integration"
  | "end-to-end";

export interface UITestSuiteSummary {
  total: number;
  critical_priority: number;
  high_priority: number;
  medium_priority: number;
  low_priority: number;
  positive: number;
  negative: number;
  boundary: number;
  validation: number;
  conditional: number;
  accessibility: number;
  responsive: number;
  file_upload: number;
  keyboard: number;
  status: number;
}

export interface UITestDataItem {
  name: string;
  value: string;
  description: string;
}

export interface UITestCase {
  id: string;
  title: string;
  description: string;
  category: UITestCategory;
  priority: UITestPriority;
  level: UITestLevel;
  source_ids?: string[];
  preconditions: string[];
  test_data: UITestDataItem[];
  steps: string[];
  expected_results: string[];
  tags: string[];
}

export interface UITestSuiteResponse {
  suite_name: string;
  suite_description: string;
  source_type: UITestContentType;
  summary: UITestSuiteSummary;
  test_cases: UITestCase[];
  coverage_notes: string[];
  generation_disclaimer: "Generated test specifications require review before execution.";
}
