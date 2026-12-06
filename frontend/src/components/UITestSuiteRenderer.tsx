import { useMemo, useState } from "react";
import { JsonPreview } from "./JsonPreview";
import { UITestCaseCard } from "./UITestCaseCard";
import type {
  UITestCategory,
  UITestPriority,
  UITestSuiteResponse,
} from "../types/uiTest";

interface UITestSuiteRendererProps {
  data: UITestSuiteResponse;
}

const CATEGORIES: UITestCategory[] = [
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
];
const PRIORITIES: UITestPriority[] = ["critical", "high", "medium", "low"];

const CATEGORY_SUMMARY: Array<{
  label: string;
  key: keyof UITestSuiteResponse["summary"];
}> = [
  { label: "Positive", key: "positive" },
  { label: "Negative", key: "negative" },
  { label: "Boundary", key: "boundary" },
  { label: "Validation", key: "validation" },
  { label: "Conditional", key: "conditional" },
  { label: "Accessibility", key: "accessibility" },
  { label: "Responsive", key: "responsive" },
  { label: "File upload", key: "file_upload" },
  { label: "Keyboard", key: "keyboard" },
  { label: "Status", key: "status" },
];

export function UITestSuiteRenderer({ data }: UITestSuiteRendererProps) {
  const [priorityFilter, setPriorityFilter] = useState<"all" | UITestPriority>("all");
  const [categoryFilter, setCategoryFilter] = useState<"all" | UITestCategory>("all");

  const visibleCases = useMemo(
    () =>
      data.test_cases.filter(
        (testCase) =>
          (priorityFilter === "all" || testCase.priority === priorityFilter) &&
          (categoryFilter === "all" || testCase.category === categoryFilter),
      ),
    [categoryFilter, data.test_cases, priorityFilter],
  );

  const clearFilters = () => {
    setPriorityFilter("all");
    setCategoryFilter("all");
  };

  return (
    <div className="uc13-suite">
      <header className="uc13-suite-header">
        <div>
          <p className="uc13-source-label">Source: {data.source_type}</p>
          <h3>{data.suite_name}</h3>
          <p>{data.suite_description}</p>
        </div>
        <span className="uc13-suite-count">{data.summary.total} test cases</span>
      </header>

      <p className="uc13-disclaimer" role="note">{data.generation_disclaimer}</p>

      <section className="uc13-summary-section" aria-labelledby="uc13-summary-title">
        <h4 id="uc13-summary-title">Suite summary</h4>
        <div className="uc13-priority-summary">
          {([
            ["Critical", data.summary.critical_priority, "critical"],
            ["High", data.summary.high_priority, "high"],
            ["Medium", data.summary.medium_priority, "medium"],
            ["Low", data.summary.low_priority, "low"],
          ] as const).map(([label, count, priority]) => (
            <div className={`uc13-summary-card uc13-summary-${priority}`} key={priority}>
              <span>{label} priority</span>
              <strong>{count}</strong>
            </div>
          ))}
        </div>
        <dl className="uc13-category-summary">
          {CATEGORY_SUMMARY.map(({ key, label }) => (
            <div key={key}>
              <dt>{label}</dt>
              <dd>{data.summary[key]}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="uc13-filter-panel" aria-label="Filter test cases">
        <div>
          <label htmlFor="uc13-priority-filter">Priority</label>
          <select
            id="uc13-priority-filter"
            value={priorityFilter}
            onChange={(event) =>
              setPriorityFilter(event.target.value as "all" | UITestPriority)
            }
          >
            <option value="all">All priorities</option>
            {PRIORITIES.map((priority) => (
              <option value={priority} key={priority}>
                {priority.charAt(0).toUpperCase() + priority.slice(1)}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="uc13-category-filter">Category</label>
          <select
            id="uc13-category-filter"
            value={categoryFilter}
            onChange={(event) =>
              setCategoryFilter(event.target.value as "all" | UITestCategory)
            }
          >
            <option value="all">All categories</option>
            {CATEGORIES.map((category) => (
              <option value={category} key={category}>{category}</option>
            ))}
          </select>
        </div>
        <p className="uc13-visible-count" aria-live="polite">
          Showing {visibleCases.length} of {data.test_cases.length} test cases
        </p>
        <button
          className="button button-secondary uc13-clear-filters"
          type="button"
          onClick={clearFilters}
          disabled={priorityFilter === "all" && categoryFilter === "all"}
        >
          Clear filters
        </button>
      </section>

      <section className="uc13-test-list" aria-label="Generated test specifications">
        {visibleCases.length > 0 ? (
          visibleCases.map((testCase, index) => (
            <UITestCaseCard
              key={testCase.id}
              testCase={testCase}
              expanded={index === 0}
            />
          ))
        ) : (
          <p className="uc13-filter-empty">
            No test cases match these filters. Change or clear the selected filters.
          </p>
        )}
      </section>

      <section className="uc13-coverage" aria-labelledby="uc13-coverage-title">
        <h4 id="uc13-coverage-title">Coverage notes</h4>
        <ul>
          {data.coverage_notes.map((note) => <li key={note}>{note}</li>)}
        </ul>
      </section>

      <JsonPreview data={data} />
    </div>
  );
}
