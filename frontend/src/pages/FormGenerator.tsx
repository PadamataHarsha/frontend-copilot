import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { ArrowUpRight, FileText, RotateCcw, Sparkles } from "lucide-react";
import { AppHeader } from "../components/AppHeader";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { FormRenderer } from "../components/FormRenderer";
import { LoadingState } from "../components/LoadingState";
import { generateForm } from "../services/formApi";
import type { FormResponse } from "../types/form";

interface FormGeneratorProps {
  sidebar: ReactNode;
}

const quickStarts = [
  {
    label: "Personal loan application",
    requirement:
      "Create a responsive personal-loan application form with applicant details, contact information, employment details, monthly income, requested amount, repayment term, declarations, supporting documents, validation, save-draft, review, submit, and cancel actions.",
  },
  {
    label: "Employee onboarding",
    requirement:
      "Create a responsive employee-onboarding form with personal details, contact information, emergency contact, employment details, tax information, bank details, document uploads, policy consent, validation, save-draft, submit, and cancel actions.",
  },
  {
    label: "Insurance claim",
    requirement:
      "Create a responsive insurance-claim form with policy details, incident type, incident date, description, claim amount, supporting document uploads, declaration, validation, save-draft, submit, and cancel actions.",
  },
  {
    label: "Vendor registration",
    requirement:
      "Create a responsive vendor-registration form with company details, contact information, tax identifiers, payment details, service categories, document uploads, compliance declarations, validation, review, submit, and cancel actions.",
  },
];

export default function FormGenerator({ sidebar }: FormGeneratorProps) {
  const [requirement, setRequirement] = useState("");
  const [form, setForm] = useState<FormResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const submissionInProgress = useRef(false);

  const runGeneration = async () => {
    if (submissionInProgress.current || isLoading) return;

    const normalizedRequirement = requirement.trim();
    if (normalizedRequirement.length < 10 || normalizedRequirement.length > 10_000) {
      setError("Enter between 10 and 10,000 characters before generating a form.");
      return;
    }

    submissionInProgress.current = true;
    setError(null);
    setForm(null);
    setIsLoading(true);
    try {
      setForm(await generateForm(normalizedRequirement));
    } catch (caughtError: unknown) {
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "The form could not be generated. Try again.",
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
    setRequirement("");
    setForm(null);
    setError(null);
  };

  const isRequirementValid =
    requirement.trim().length >= 10 && requirement.trim().length <= 10_000;

  return (
    <>
      <AppHeader />
      <div className="workspace-layout">
        {sidebar}
        <main className="main-content" id="form-generator">
          <div className="page-heading">
            <nav className="breadcrumbs" aria-label="Breadcrumb">
              <span>Use cases</span>
              <span aria-hidden="true">/</span>
              <span aria-current="page">Requirement to Form</span>
            </nav>
            <div className="heading-row form-heading-row">
              <div>
                <p className="eyebrow">AI-POWERED FORM DESIGN</p>
                <h1>Requirement to Form</h1>
                <p className="page-description">
                  Turn a product requirement into a detailed form with fields,
                  validations, conditions, and actions.
                </p>
              </div>
              <aside className="form-helper-note">
                <span className="workflow-note-mark" aria-hidden="true">i</span>
                <div>
                  <strong>From requirement to validated form</strong>
                  <span>
                    Generate form sections, field rules, conditional logic,
                    actions, and responsive behavior.
                  </span>
                </div>
              </aside>
            </div>
          </div>

          <div className="workspace-grid form-workspace-grid">
            <section className="panel requirement-panel" aria-labelledby="form-requirement-title">
              <div className="panel-heading">
                <span className="panel-step" aria-hidden="true">01</span>
                <div>
                  <h2 id="form-requirement-title">Your requirement</h2>
                  <p>Describe the form and the information it should collect.</p>
                </div>
              </div>
              <form className="requirement-form" onSubmit={handleGenerate}>
                <label className="textarea-label" htmlFor="form-requirement">
                  Describe your product form
                </label>
                <textarea
                  id="form-requirement"
                  className="requirement-textarea form-requirement-textarea"
                  value={requirement}
                  onChange={(event) => setRequirement(event.target.value)}
                  minLength={10}
                  maxLength={10_000}
                  placeholder="Describe the users, fields, validation, actions, and responsive behavior you need."
                  aria-describedby="form-requirement-count"
                  required
                />
                <div className="textarea-meta" id="form-requirement-count">
                  <span>Use 10 to 10,000 characters.</span>
                  <span>{requirement.length}/10,000</span>
                </div>

                <div className="examples-block form-examples-block">
                  <p className="examples-label">
                    <FileText size={14} aria-hidden="true" /> Quick starts
                  </p>
                  <div className="example-grid">
                    {quickStarts.map((example) => (
                      <button
                        className="example-button"
                        key={example.label}
                        type="button"
                        onClick={() => setRequirement(example.requirement)}
                        disabled={isLoading}
                      >
                        <span>{example.label}</span>
                        <ArrowUpRight size={13} aria-hidden="true" />
                      </button>
                    ))}
                  </div>
                </div>

                <div className="form-actions">
                  <button
                    className="button button-primary"
                    type="submit"
                    disabled={!isRequirementValid || isLoading}
                  >
                    <Sparkles size={15} aria-hidden="true" />
                    {isLoading ? "Generating..." : "Generate form"}
                  </button>
                  <button
                    className="button button-secondary"
                    type="button"
                    onClick={handleClear}
                    disabled={isLoading || !requirement}
                  >
                    <RotateCcw size={14} aria-hidden="true" /> Clear
                  </button>
                </div>
              </form>
            </section>

            <section className="panel preview-panel form-preview-panel" aria-labelledby="form-preview-title">
              <div className="panel-heading preview-heading">
                <span className="panel-step" aria-hidden="true">02</span>
                <div>
                  <h2 id="form-preview-title">Form preview</h2>
                  <p>Review fields, validation rules, conditions, and actions.</p>
                </div>
                {form && <span className="result-badge"><span aria-hidden="true" /> Ready</span>}
              </div>
              <div className="preview-body" aria-live="polite" aria-busy={isLoading}>
                {isLoading && (
                  <LoadingState
                    title="Building your form"
                    description="Organizing form sections, fields, validation, and actions."
                  />
                )}
                {!isLoading && error && (
                  <>
                    <ErrorState message={error} title="We couldn't generate this form" />
                    <button
                      className="button button-secondary screen-retry"
                      type="button"
                      onClick={() => void runGeneration()}
                    >
                      <RotateCcw size={14} aria-hidden="true" /> Retry
                    </button>
                  </>
                )}
                {!isLoading && !error && form && <FormRenderer data={form} />}
                {!isLoading && !error && !form && (
                  <EmptyState
                    title="Your form canvas is ready"
                    description="Submit a requirement to preview a validated, responsive form specification."
                  />
                )}
              </div>
            </section>
          </div>

          <footer className="app-footer">
            <span>Frontend Copilot <span className="footer-separator">/</span> UI creation tools</span>
            <span>Form Generator <span className="footer-version">v1.0</span></span>
          </footer>
        </main>
      </div>
    </>
  );
}