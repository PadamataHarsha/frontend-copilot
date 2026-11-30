import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { ArrowUpRight, FileText, RotateCcw, Sparkles } from "lucide-react";
import { AppHeader } from "../components/AppHeader";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { LoadingState } from "../components/LoadingState";
import { ScreenRenderer } from "../components/ScreenRenderer";
import { generateScreen } from "../services/screenApi";
import type { ScreenResponse } from "../types/screen";

interface ScreenGeneratorProps {
  sidebar: ReactNode;
}

const quickStarts = [
  {
    label: "Fund transfer",
    requirement: "Create an internet-banking domestic fund-transfer screen. Let the customer select a source account and registered beneficiary, view the available balance, enter an amount and optional remarks, review transfer details, confirm or cancel the transfer, and see a success or failure result.",
  },
  {
    label: "Patient appointment",
    requirement: "Create a patient appointment-booking screen. Let the patient select a medical specialty and doctor, choose an appointment date and available time slot, enter an optional visit reason, review the appointment, confirm or cancel, and see the booking result.",
  },
  {
    label: "Customer registration",
    requirement: "Create a customer-registration screen. Collect full name, email, mobile number, date of birth, residential address, password and password confirmation, and terms acceptance. Include required-field validation, register and cancel actions, and a registration result.",
  },
  {
    label: "E-commerce checkout",
    requirement: "Create an e-commerce checkout screen. Let customers review cart items and update quantities, provide a delivery address, choose delivery and payment methods, review order totals, place or cancel the order, and see an order confirmation.",
  },
];

export default function ScreenGenerator({ sidebar }: ScreenGeneratorProps) {
  const [requirement, setRequirement] = useState("");
  const [screen, setScreen] = useState<ScreenResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const submissionInProgress = useRef(false);

  const runGeneration = async () => {
    if (submissionInProgress.current || isLoading) return;
    const normalizedRequirement = requirement.trim();
    if (normalizedRequirement.length < 10 || normalizedRequirement.length > 10_000) {
      setError("Enter between 10 and 10,000 characters before generating a screen.");
      return;
    }

    submissionInProgress.current = true;
    setError(null);
    setScreen(null);
    setIsLoading(true);
    try {
      setScreen(await generateScreen(normalizedRequirement));
    } catch (caughtError: unknown) {
      setError(caughtError instanceof Error ? caughtError.message : "The screen could not be generated. Try again.");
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
    setScreen(null);
    setError(null);
  };

  const isRequirementValid = requirement.trim().length >= 10 && requirement.length <= 10_000;

  return (
    <>
      <AppHeader />
      <div className="workspace-layout">
        {sidebar}
        <main className="main-content" id="screen-generator">
          <div className="page-heading">
            <nav className="breadcrumbs" aria-label="Breadcrumb"><span>Use cases</span><span aria-hidden="true">/</span><span aria-current="page">Requirement to Screen</span></nav>
            <div className="heading-row">
              <div><p className="eyebrow">AI-POWERED SCREEN DESIGN</p><h1>Requirement to Screen</h1><p className="page-description">Turn a product requirement into a detailed, responsive screen design.</p></div>
              <div className="workflow-note"><span className="workflow-note-mark" aria-hidden="true">i</span><div><strong>From requirement to visual screen</strong><span>Generate hierarchy, labels, actions, layout, and responsive behavior.</span></div></div>
            </div>
          </div>
          <div className="workspace-grid screen-workspace-grid">
            <section className="panel requirement-panel" aria-labelledby="screen-requirement-title">
              <div className="panel-heading"><span className="panel-step" aria-hidden="true">01</span><div><h2 id="screen-requirement-title">Your requirement</h2><p>Describe the screen or experience you need.</p></div></div>
              <form className="requirement-form" onSubmit={handleGenerate}>
                <label className="textarea-label" htmlFor="screen-requirement">Describe your product screen</label>
                <textarea id="screen-requirement" className="requirement-textarea screen-requirement-textarea" value={requirement} onChange={(event) => setRequirement(event.target.value)} minLength={10} maxLength={10_000} placeholder="Describe the users, information, actions, and expected result for your screen." aria-describedby="screen-requirement-count" required />
                <div className="textarea-meta" id="screen-requirement-count"><span>Use 10 to 10,000 characters.</span><span>{requirement.length}/10,000</span></div>
                <div className="examples-block"><p className="examples-label"><FileText size={14} aria-hidden="true" /> Quick starts</p><div className="example-grid">{quickStarts.map((example) => <button className="example-button" key={example.label} type="button" onClick={() => setRequirement(example.requirement)}><span>{example.label}</span><ArrowUpRight size={13} aria-hidden="true" /></button>)}</div></div>
                <div className="form-actions"><button className="button button-primary" type="submit" disabled={!isRequirementValid || isLoading}><Sparkles size={15} aria-hidden="true" />{isLoading ? "Generating..." : "Generate screen"}</button><button className="button button-secondary" type="button" onClick={handleClear} disabled={isLoading || !requirement}><RotateCcw size={14} aria-hidden="true" /> Clear</button></div>
              </form>
            </section>
            <section className="panel preview-panel screen-preview-panel" aria-labelledby="screen-preview-title">
              <div className="panel-heading preview-heading"><span className="panel-step" aria-hidden="true">02</span><div><h2 id="screen-preview-title">Screen preview</h2><p>Review labels, actions, hierarchy, and responsive behavior.</p></div>{screen && <span className="result-badge"><span aria-hidden="true" /> Ready</span>}</div>
              <div className="preview-body" aria-live="polite" aria-busy={isLoading}>
                {isLoading && <LoadingState title="Building your screen" description="Organizing the screen hierarchy, fields, actions, and responsive rules." />}
                {!isLoading && error && <><ErrorState message={error} title="We couldn't generate this screen" /><button className="button button-secondary screen-retry" type="button" onClick={() => void runGeneration()}><RotateCcw size={14} aria-hidden="true" /> Retry</button></>}
                {!isLoading && !error && screen && <ScreenRenderer data={screen} />}
                {!isLoading && !error && !screen && <EmptyState title="Your screen canvas is ready" description="Submit a requirement to preview a detailed, responsive screen specification." />}
              </div>
            </section>
          </div>
          <footer className="app-footer"><span>Frontend Copilot <span className="footer-separator">/</span> Product design tools</span><span>Screen Generator <span className="footer-version">v1.0</span></span></footer>
        </main>
      </div>
    </>
  );
}