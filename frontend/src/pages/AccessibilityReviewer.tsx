import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { ArrowUpRight, FileText, RotateCcw, ShieldCheck, Sparkles } from "lucide-react";
import { AccessibilityReviewRenderer } from "../components/AccessibilityReviewRenderer";
import { AppHeader } from "../components/AppHeader";
import { EmptyState } from "../components/EmptyState";
import { LoadingState } from "../components/LoadingState";
import {
  getSerializedContentLength,
  reviewAccessibility,
} from "../services/accessibilityApi";
import type {
  AccessibilityContentType,
  AccessibilityReviewRequest,
  AccessibilityReviewResponse,
} from "../types/accessibility";

interface AccessibilityReviewerProps {
  sidebar: ReactNode;
}

interface QuickStart {
  label: string;
  contentType: AccessibilityContentType;
  content: string;
}

const DISCLAIMER = "AI-assisted review; not a WCAG conformance certification.";

const QUICK_STARTS: QuickStart[] = [
  {
    label: "Customer deposit form",
    contentType: "form",
    content: JSON.stringify(
      {
        form_name: "Customer Deposit",
        sections: [
          {
            id: "account-details",
            title: "Account Details",
            fields: [
              {
                id: "account-number",
                type: "TextInput",
                label: "Account Number",
                required: true,
              },
              {
                id: "deposit-amount",
                type: "NumberInput",
                label: "Deposit Amount",
                required: true,
              },
            ],
          },
        ],
        actions: [
          { id: "submit-deposit", label: "Submit Deposit", variant: "primary" },
          { id: "cancel", label: "Cancel", variant: "danger" },
        ],
      },
      null,
      2,
    ),
  },
  {
    label: "Appointment screen",
    contentType: "screen",
    content: JSON.stringify(
      {
        screen_name: "Appointment Booking",
        fields: [
          { id: "appointment-date", label: "Appointment date", type: "DatePicker" },
          { id: "time-slot", label: "Time slot", type: "Select" },
        ],
        actions: [
          { id: "confirm-appointment", label: "Confirm", variant: "primary" },
          { id: "cancel", label: "Cancel", variant: "secondary" },
        ],
        responsive_behavior: "Stack fields and actions on narrow screens.",
      },
      null,
      2,
    ),
  },
  {
    label: "Requirement text",
    contentType: "requirement",
    content:
      "Design a responsive customer-registration form with visible labels, required-field instructions, email and phone validation, keyboard-accessible actions, announced submission status, clear focus styling, and mobile reflow without horizontal scrolling.",
  },
];

const CONTENT_TYPE_LABELS: Record<AccessibilityContentType, string> = {
  requirement: "Requirement text",
  screen: "Screen JSON",
  form: "Form JSON",
};

function getRequestFromInput(
  contentType: AccessibilityContentType,
  content: string,
): { request: AccessibilityReviewRequest | null; error: string | null } {
  if (contentType === "requirement") {
    const requirement = content.trim();
    if (requirement.length < 10 || requirement.length > 10_000) {
      return {
        request: null,
        error: content.trim()
          ? "Enter a requirement between 10 and 10,000 characters."
          : null,
      };
    }
    return {
      request: { content_type: "requirement", content: requirement },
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

  if (
    typeof parsedContent !== "object" ||
    parsedContent === null ||
    Array.isArray(parsedContent) ||
    Object.keys(parsedContent).length === 0
  ) {
    return { request: null, error: "Enter a valid nonempty JSON object." };
  }

  if (
    getSerializedContentLength(parsedContent as Record<string, unknown>) >
    100_000
  ) {
    return { request: null, error: "Structured content must not exceed 100,000 characters." };
  }

  return {
    request: {
      content_type: contentType,
      content: parsedContent as Record<string, unknown>,
    },
    error: null,
  };
}

export default function AccessibilityReviewer({
  sidebar,
}: AccessibilityReviewerProps) {
  const [contentType, setContentType] = useState<AccessibilityContentType>("requirement");
  const [content, setContent] = useState("");
  const [review, setReview] = useState<AccessibilityReviewResponse | null>(null);
  const [apiError, setApiError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const submissionInProgress = useRef(false);

  const candidate = getRequestFromInput(contentType, content);
  const characterLimit = contentType === "requirement" ? 10_000 : 100_000;
  const canSubmit = candidate.request !== null && !isLoading;

  const runReview = async () => {
    if (submissionInProgress.current || isLoading) return;
    const currentCandidate = getRequestFromInput(contentType, content);
    if (!currentCandidate.request) return;

    submissionInProgress.current = true;
    setApiError(null);
    setReview(null);
    setIsLoading(true);
    try {
      setReview(await reviewAccessibility(currentCandidate.request));
    } catch (caughtError: unknown) {
      setApiError(
        caughtError instanceof Error
          ? caughtError.message
          : "The accessibility review could not be completed. Try again.",
      );
    } finally {
      submissionInProgress.current = false;
      setIsLoading(false);
    }
  };

  const handleReview = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void runReview();
  };

  const handleClear = () => {
    if (isLoading) return;
    setContent("");
    setReview(null);
    setApiError(null);
  };

  const handleContentTypeChange = (nextType: AccessibilityContentType) => {
    setContentType(nextType);
    setContent("");
    setReview(null);
    setApiError(null);
  };

  const applyQuickStart = (quickStart: QuickStart) => {
    setContentType(quickStart.contentType);
    setContent(quickStart.content);
    setReview(null);
    setApiError(null);
  };

  return (
    <div className="app-shell">
      <AppHeader />
      <div className="workspace-layout">
        {sidebar}
        <main className="main-content" id="accessibility-reviewer">
          <div className="page-heading">
            <nav className="breadcrumbs" aria-label="Breadcrumb">
              <span>Use cases</span>
              <span aria-hidden="true">/</span>
              <span aria-current="page">Accessibility Reviewer</span>
            </nav>
            <div className="heading-row a11y-heading-row">
              <div>
                <p className="eyebrow">AI-ASSISTED ACCESSIBILITY REVIEW</p>
                <h1>Accessibility Reviewer</h1>
                <p className="page-description">
                  Review a requirement or structured UI specification for potential
                  accessibility risks, strengths, and remediation guidance.
                </p>
              </div>
              <aside className="a11y-helper-note">
                <span className="a11y-helper-icon" aria-hidden="true">
                  <ShieldCheck size={17} />
                </span>
                <div>
                  <strong>Review before implementation</strong>
                  <span>
                    Identify possible issues related to labels, instructions, errors,
                    focus, status messages, keyboard use, and responsive reflow.
                  </span>
                </div>
              </aside>
            </div>
            <p className="a11y-page-disclaimer" role="note">{DISCLAIMER}</p>
          </div>

          <div className="workspace-grid a11y-workspace-grid">
            <section className="panel requirement-panel a11y-input-panel" aria-labelledby="a11y-input-title">
              <div className="panel-heading">
                <span className="panel-step" aria-hidden="true">01</span>
                <div>
                  <h2 id="a11y-input-title">Content to review</h2>
                  <p>Provide a requirement or structured UI specification.</p>
                </div>
              </div>
              <form className="requirement-form" onSubmit={handleReview}>
                <label className="textarea-label" htmlFor="a11y-content-type">
                  Content type
                </label>
                <select
                  id="a11y-content-type"
                  className="a11y-content-type"
                  value={contentType}
                  onChange={(event) =>
                    handleContentTypeChange(event.target.value as AccessibilityContentType)
                  }
                  disabled={isLoading}
                >
                  <option value="requirement">Requirement</option>
                  <option value="screen">Screen JSON</option>
                  <option value="form">Form JSON</option>
                </select>

                <label className="textarea-label a11y-content-label" htmlFor="a11y-content">
                  {CONTENT_TYPE_LABELS[contentType]}
                </label>
                <textarea
                  id="a11y-content"
                  className="requirement-textarea a11y-content-textarea"
                  value={content}
                  onChange={(event) => {
                    setContent(event.target.value);
                    setApiError(null);
                  }}
                  maxLength={characterLimit}
                  placeholder={
                    contentType === "requirement"
                      ? "Describe the interface, its users, and expected interactions."
                      : "Paste a JSON object describing the screen or form."
                  }
                  aria-describedby="a11y-content-count a11y-local-validation"
                  aria-invalid={candidate.error !== null}
                  disabled={isLoading}
                />
                <div className="textarea-meta" id="a11y-content-count">
                  <span>
                    {contentType === "requirement"
                      ? "Use 10 to 10,000 characters."
                      : "Use a nonempty JSON object, up to 100,000 serialized characters."}
                  </span>
                  <span>{content.length.toLocaleString()}/{characterLimit.toLocaleString()}</span>
                </div>
                <p
                  className="a11y-local-validation"
                  id="a11y-local-validation"
                  role="status"
                  aria-live="polite"
                >
                  {candidate.error ?? ""}
                </p>

                <div className="examples-block a11y-quick-starts">
                  <p className="examples-label">
                    <FileText size={14} aria-hidden="true" /> Quick starts
                  </p>
                  <div className="a11y-quick-start-list">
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
                    {isLoading ? "Reviewing..." : "Review accessibility"}
                  </button>
                  <button
                    className="button button-secondary"
                    type="button"
                    onClick={handleClear}
                    disabled={isLoading || (!content && !review && !apiError)}
                  >
                    <RotateCcw size={14} aria-hidden="true" /> Clear
                  </button>
                </div>
              </form>
              <p className="a11y-input-disclaimer">{DISCLAIMER}</p>
            </section>

            <section className="panel preview-panel a11y-results-panel" aria-labelledby="a11y-results-title">
              <div className="panel-heading preview-heading">
                <span className="panel-step" aria-hidden="true">02</span>
                <div>
                  <h2 id="a11y-results-title">Review results</h2>
                  <p>Potential risks and strengths in the submitted specification.</p>
                </div>
                {review && <span className="result-badge"><span aria-hidden="true" /> Ready</span>}
              </div>
              <div className="preview-body a11y-results-body" aria-live="polite" aria-busy={isLoading}>
                {isLoading && (
                  <LoadingState
                    title="Reviewing accessibility"
                    description="Checking the specification for potential risks and strengths."
                  />
                )}
                {!isLoading && apiError && (
                  <div className="a11y-api-error" role="alert" aria-live="assertive">
                    <strong>Review unavailable</strong>
                    <p>{apiError}</p>
                    <button
                      className="button button-secondary"
                      type="button"
                      onClick={() => void runReview()}
                    >
                      <RotateCcw size={14} aria-hidden="true" /> Retry
                    </button>
                  </div>
                )}
                {!isLoading && !apiError && review && (
                  <AccessibilityReviewRenderer data={review} />
                )}
                {!isLoading && !apiError && !review && (
                  <EmptyState
                    title="Your review results will appear here"
                    description="Choose a content type, provide a specification, and review potential accessibility findings."
                  />
                )}
              </div>
            </section>
          </div>

          <footer className="app-footer">
            <span>Frontend Copilot <span className="footer-separator">/</span> Quality &amp; Compliance</span>
            <span>Accessibility Reviewer <span className="footer-version">UC6</span></span>
          </footer>
        </main>
      </div>
    </div>
  );
}