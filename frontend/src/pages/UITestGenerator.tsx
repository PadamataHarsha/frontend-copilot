import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { ArrowUpRight, FileText, RotateCcw, Sparkles } from "lucide-react";
import { AppHeader } from "../components/AppHeader";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { UITestSuiteRenderer } from "../components/UITestSuiteRenderer";
import { generateUITestSuite } from "../services/uiTestApi";
import type {
  UITestContentType,
  UITestFocus,
  UITestSuiteRequest,
  UITestSuiteResponse,
} from "../types/uiTest";

interface UITestGeneratorProps {
  sidebar: ReactNode;
}

interface QuickStart {
  label: string;
  contentType: UITestContentType;
  content: string;
  testFocus: UITestFocus[];
}

const DISCLAIMER =
  "Generated test specifications require review before execution.";
const FOCUS_OPTIONS: Array<{ value: UITestFocus; label: string }> = [
  { value: "functional", label: "Functional" },
  { value: "validation", label: "Validation" },
  { value: "negative", label: "Negative" },
  { value: "boundary", label: "Boundary" },
  { value: "conditional", label: "Conditional" },
  { value: "accessibility", label: "Accessibility" },
  { value: "responsive", label: "Responsive" },
  { value: "file-upload", label: "File upload" },
  { value: "keyboard", label: "Keyboard" },
  { value: "status", label: "Status" },
];
const CONTENT_TYPE_LABELS: Record<UITestContentType, string> = {
  requirement: "Requirement",
  screen: "Screen JSON",
  form: "Form JSON",
};
const QUICK_STARTS: QuickStart[] = [
  {
    label: "Customer deposit requirement",
    contentType: "requirement",
    content:
      "Create a customer deposit form with account number, currency, deposit amount, optional reference notes, confirmation, validation, submit, cancel, announced result, keyboard navigation, and responsive mobile behavior.",
    testFocus: ["functional", "validation", "boundary", "keyboard", "responsive"],
  },
  {
    label: "Domestic fund-transfer screen",
    contentType: "screen",
    content: JSON.stringify(
      {
        screen_name: "Domestic Fund Transfer",
        sections: [
          {
            id: "transfer-details",
            title: "Transfer details",
            components: [
              { id: "source-account", type: "Select", label: "Source account" },
              { id: "beneficiary", type: "Select", label: "Registered beneficiary" },
              { id: "available-balance", type: "SummaryCard", label: "Available balance" },
              { id: "transfer-amount", type: "NumberInput", label: "Transfer amount" },
              { id: "remarks", type: "TextInput", label: "Remarks" },
            ],
          },
          {
            id: "transfer-review",
            title: "Review transfer",
            components: [{ id: "review-summary", type: "SummaryCard", label: "Review summary" }],
          },
        ],
        actions: [
          { id: "confirm-transfer", label: "Confirm transfer" },
          { id: "cancel-transfer", label: "Cancel" },
        ],
        alerts: [{ id: "transfer-result", type: "status", label: "Transfer result" }],
        responsive_behavior: "Reflow to a single column on narrow screens.",
      },
      null,
      2,
    ),
    testFocus: [
      "functional",
      "validation",
      "negative",
      "boundary",
      "accessibility",
      "keyboard",
      "status",
      "responsive",
    ],
  },
  {
    label: "Equipment-maintenance form",
    contentType: "form",
    content: JSON.stringify(
      {
        form_name: "Equipment Maintenance Request",
        sections: [
          {
            id: "equipment-details",
            title: "Equipment details",
            fields: [
              { id: "equipment-category", type: "Select", label: "Equipment category" },
              { id: "equipment-id", type: "TextInput", label: "Equipment ID" },
              { id: "location", type: "TextInput", label: "Location" },
              { id: "issue-description", type: "TextArea", label: "Issue description" },
              { id: "urgency", type: "RadioGroup", label: "Urgency" },
              { id: "supporting-evidence", type: "FileUpload", label: "Supporting evidence" },
            ],
          },
        ],
        actions: [
          { id: "submit-maintenance-request", label: "Submit request" },
          { id: "cancel-maintenance-request", label: "Cancel" },
        ],
        responsive_rules: [{ breakpoint: "768px", behavior: "Stack fields vertically." }],
      },
      null,
      2,
    ),
    testFocus: [
      "functional",
      "validation",
      "file-upload",
      "accessibility",
      "responsive",
    ],
  },
];

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function getSerializedContentLength(content: Record<string, unknown>): number {
  const serializedContent = JSON.stringify(content);
  let serializedLength = 0;
  for (const character of serializedContent) {
    const codePoint = character.codePointAt(0) ?? 0;
    serializedLength += codePoint <= 0x7f ? 1 : character.length * 6;
  }
  return serializedLength;
}

function getRequestFromInput(
  contentType: UITestContentType,
  content: string,
  testFocus: UITestFocus[],
): { request: UITestSuiteRequest | null; error: string | null } {
  if (contentType === "requirement") {
    const requirement = content.trim();
    if (requirement.length < 10 || requirement.length > 10_000) {
      return {
        request: null,
        error: requirement
          ? "Enter a requirement between 10 and 10,000 characters."
          : null,
      };
    }
    return {
      request: {
        content_type: "requirement",
        content: requirement,
        test_focus: testFocus,
      },
      error: null,
    };
  }

  if (!content.trim()) return { request: null, error: null };
  let parsedContent: unknown;
  try {
    parsedContent = JSON.parse(content);
  } catch {
    return { request: null, error: "Enter a valid nonempty JSON object." };
  }
  if (!isRecord(parsedContent) || Object.keys(parsedContent).length === 0) {
    return { request: null, error: "Enter a valid nonempty JSON object." };
  }
  if (getSerializedContentLength(parsedContent) > 100_000) {
    return {
      request: null,
      error: "Structured content must not exceed 100,000 characters.",
    };
  }
  return {
    request: {
      content_type: contentType,
      content: parsedContent as Record<string, unknown>,
      test_focus: testFocus,
    },
    error: null,
  };
}

export default function UITestGenerator({ sidebar }: UITestGeneratorProps) {
  const [contentType, setContentType] = useState<UITestContentType>("requirement");
  const [content, setContent] = useState("");
  const [testFocus, setTestFocus] = useState<UITestFocus[]>([
    "functional",
    "validation",
    "accessibility",
    "responsive",
  ]);
  const [suite, setSuite] = useState<UITestSuiteResponse | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const submissionInProgress = useRef(false);

  const candidate = getRequestFromInput(contentType, content, testFocus);
  const characterLimit = contentType === "requirement" ? 10_000 : 100_000;
  const canSubmit = candidate.request !== null && !isLoading;

  const updateContent = (nextContent: string) => {
    setContent(nextContent);
    setSuite(null);
    setApiError(null);
  };

  const runGeneration = async () => {
    if (submissionInProgress.current || isLoading) return;
    const currentCandidate = getRequestFromInput(contentType, content, testFocus);
    if (!currentCandidate.request) return;

    submissionInProgress.current = true;
    setApiError(null);
    setSuite(null);
    setIsLoading(true);
    try {
      setSuite(await generateUITestSuite(currentCandidate.request));
    } catch (caughtError: unknown) {
      setApiError(
        caughtError instanceof Error
          ? caughtError.message
          : "The UI test suite could not be generated. Try again.",
      );
    } finally {
      submissionInProgress.current = false;
      setIsLoading(false);
    }
  };

  const handleGenerate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void runGeneration();
  };

  const handleClear = () => {
    if (isLoading) return;
    setContent("");
    setSuite(null);
    setApiError(null);
    setTestFocus([]);
  };

  const clearFocus = () => {
    setTestFocus([]);
    setSuite(null);
    setApiError(null);
  };

  const handleContentTypeChange = (nextType: UITestContentType) => {
    setContentType(nextType);
    setContent("");
    setSuite(null);
    setApiError(null);
  };

  const handleFocusChange = (focus: UITestFocus, checked: boolean) => {
    setTestFocus((current) =>
      checked
        ? current.includes(focus) ? current : [...current, focus]
        : current.filter((value) => value !== focus),
    );
    setSuite(null);
    setApiError(null);
  };

  const applyQuickStart = (quickStart: QuickStart) => {
    setContentType(quickStart.contentType);
    setContent(quickStart.content);
    setTestFocus(quickStart.testFocus);
    setSuite(null);
    setApiError(null);
  };

  return (
    <div className="app-shell">
      <AppHeader />
      <div className="workspace-layout">
        {sidebar}
        <main className="main-content" id="ui-test-generator">
          <div className="page-heading">
            <nav className="breadcrumbs" aria-label="Breadcrumb">
              <span>Use cases</span>
              <span aria-hidden="true">/</span>
              <span aria-current="page">UI Test Case Generator</span>
            </nav>
            <div className="heading-row uc13-heading-row">
              <div>
                <p className="eyebrow">AI-ASSISTED UI TEST DESIGN</p>
                <h1>UI Test Case Generator</h1>
                <p className="page-description">
                  Convert a requirement or structured UI specification into reviewable
                  test cases for behavior, validation, accessibility, and responsive design.
                </p>
              </div>
              <aside className="uc13-helper-note">
                <strong>From specification to test coverage</strong>
                <span>
                  Generate structured positive, negative, boundary, validation,
                  keyboard, accessibility, and responsive test scenarios.
                </span>
              </aside>
            </div>
            <p className="uc13-header-disclaimer" role="note">{DISCLAIMER}</p>
          </div>

          <div className="workspace-grid uc13-workspace-grid">
            <section
              className="panel requirement-panel uc13-input-panel"
              aria-labelledby="uc13-input-title"
            >
              <div className="panel-heading">
                <span className="panel-step" aria-hidden="true">01</span>
                <div>
                  <h2 id="uc13-input-title">Test source</h2>
                  <p>Provide a requirement or structured UI specification.</p>
                </div>
              </div>
              <form className="requirement-form" onSubmit={handleGenerate}>
                <label className="textarea-label" htmlFor="uc13-content-type">
                  Content type
                </label>
                <select
                  id="uc13-content-type"
                  className="uc13-content-type"
                  value={contentType}
                  onChange={(event) =>
                    handleContentTypeChange(event.target.value as UITestContentType)
                  }
                  disabled={isLoading}
                >
                  <option value="requirement">Requirement</option>
                  <option value="screen">Screen JSON</option>
                  <option value="form">Form JSON</option>
                </select>

                <label className="textarea-label uc13-content-label" htmlFor="uc13-content">
                  {CONTENT_TYPE_LABELS[contentType]}
                </label>
                <textarea
                  id="uc13-content"
                  className="requirement-textarea uc13-content-textarea"
                  value={content}
                  onChange={(event) => updateContent(event.target.value)}
                  maxLength={characterLimit}
                  placeholder={
                    contentType === "requirement"
                      ? "Describe the interface, its users, and expected interactions."
                      : "Paste a JSON object describing the screen or form."
                  }
                  aria-describedby="uc13-content-count uc13-local-validation"
                  aria-invalid={candidate.error !== null}
                  disabled={isLoading}
                />
                <div className="textarea-meta" id="uc13-content-count">
                  <span>
                    {contentType === "requirement"
                      ? "Use 10 to 10,000 characters."
                      : "Use a nonempty JSON object, up to 100,000 serialized characters."}
                  </span>
                  <span>{content.length.toLocaleString()}/{characterLimit.toLocaleString()}</span>
                </div>
                <p
                  className="uc13-local-validation"
                  id="uc13-local-validation"
                  role="status"
                  aria-live="polite"
                >
                  {candidate.error ?? ""}
                </p>

                <fieldset className="uc13-focus-group" disabled={isLoading}>
                  <legend>Test-focus areas <span>(optional)</span></legend>
                  <div className="uc13-focus-options">
                    {FOCUS_OPTIONS.map(({ value, label }) => (
                      <label className="uc13-focus-option" key={value}>
                        <input
                          type="checkbox"
                          checked={testFocus.includes(value)}
                          onChange={(event) =>
                            handleFocusChange(value, event.target.checked)
                          }
                        />
                        <span>{label}</span>
                      </label>
                    ))}
                  </div>
                  <button
                    className="uc13-clear-focus"
                    type="button"
                    onClick={clearFocus}
                    disabled={testFocus.length === 0}
                  >
                    Clear focus
                  </button>
                </fieldset>

                <div className="examples-block uc13-quick-starts">
                  <p className="examples-label">
                    <FileText size={14} aria-hidden="true" /> Quick starts
                  </p>
                  <div className="uc13-quick-start-list">
                    {QUICK_STARTS.map((quickStart) => (
                      <button
                        className="example-button"
                        key={quickStart.label}
                        type="button"
                        onClick={() => applyQuickStart(quickStart)}
                        disabled={isLoading}
                      >
                        <span>{quickStart.label}</span>
                        <ArrowUpRight size={13} aria-hidden="true" />
                      </button>
                    ))}
                  </div>
                </div>

                <div className="form-actions">
                  <button
                    className="button button-primary"
                    type="submit"
                    disabled={!canSubmit}
                  >
                    <Sparkles size={15} aria-hidden="true" />
                    {isLoading ? "Generating..." : "Generate test suite"}
                  </button>
                  <button
                    className="button button-secondary"
                    type="button"
                    onClick={handleClear}
                    disabled={isLoading || (!content && !suite && !apiError && testFocus.length === 0)}
                  >
                    <RotateCcw size={14} aria-hidden="true" /> Clear
                  </button>
                </div>
              </form>
              <p className="uc13-input-disclaimer">{DISCLAIMER}</p>
            </section>

            <section
              className="panel preview-panel uc13-results-panel"
              aria-labelledby="uc13-results-title"
            >
              <div className="panel-heading preview-heading">
                <span className="panel-step" aria-hidden="true">02</span>
                <div>
                  <h2 id="uc13-results-title">Generated test suite</h2>
                  <p>Review the structured test specifications.</p>
                </div>
                {suite && <span className="result-badge"><span aria-hidden="true" /> Ready</span>}
              </div>
              <div className="preview-body uc13-results-body" aria-live="polite" aria-busy={isLoading}>
                {isLoading && (
                  <LoadingState
                    title="Building your test suite"
                    description="Structuring test cases, priorities, and coverage."
                  />
                )}
                {!isLoading && apiError && (
                  <div className="uc13-api-error">
                    <ErrorState message={apiError} title="Test suite unavailable" />
                    <button
                      className="button button-secondary uc13-retry"
                      type="button"
                      onClick={() => void runGeneration()}
                    >
                      <RotateCcw size={14} aria-hidden="true" /> Retry
                    </button>
                  </div>
                )}
                {!isLoading && !apiError && suite && (
                  <UITestSuiteRenderer data={suite} />
                )}
                {!isLoading && !apiError && !suite && (
                  <EmptyState
                    title="Your test suite will appear here"
                    description="Choose a source, select optional focus areas, and generate a reviewable test specification."
                  />
                )}
              </div>
            </section>
          </div>

          <footer className="app-footer">
            <span>Frontend Copilot <span className="footer-separator">/</span> Quality &amp; Testing</span>
            <span>UI Test Case Generator <span className="footer-version">UC13</span></span>
          </footer>
        </main>
      </div>
    </div>
  );
}
