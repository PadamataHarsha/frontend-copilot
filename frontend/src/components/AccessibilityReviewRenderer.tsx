import { AccessibilityFindingCard } from "./AccessibilityFindingCard";
import { JsonPreview } from "./JsonPreview";
import type {
  AccessibilityReviewResponse,
  AccessibilitySeverity,
} from "../types/accessibility";

interface AccessibilityReviewRendererProps {
  data: AccessibilityReviewResponse;
}

const SEVERITY_ORDER: AccessibilitySeverity[] = [
  "critical",
  "high",
  "medium",
  "low",
];

const SCORE_BANDS = [
  { minimum: 90, label: "Strong" },
  { minimum: 75, label: "Good with improvements" },
  { minimum: 50, label: "Needs attention" },
  { minimum: 0, label: "Significant risks" },
];

function getScoreBand(score: number): string {
  return SCORE_BANDS.find((band) => score >= band.minimum)?.label ?? "Needs attention";
}

export function AccessibilityReviewRenderer({
  data,
}: AccessibilityReviewRendererProps) {
  const orderedFindings = data.findings
    .map((finding, sourceIndex) => ({ finding, sourceIndex }))
    .sort((left, right) => {
      const severityOrder =
        SEVERITY_ORDER.indexOf(left.finding.severity) -
        SEVERITY_ORDER.indexOf(right.finding.severity);
      return severityOrder || left.sourceIndex - right.sourceIndex;
    })
    .map(({ finding }) => finding);

  const scoreBand = getScoreBand(data.accessibility_score);

  return (
    <div className="a11y-review-result">
      <header className="a11y-review-header">
        <div>
          <p className="a11y-result-kicker">ACCESSIBILITY REVIEW</p>
          <h2>{data.review_name}</h2>
          <ul className="a11y-standards" aria-label="Reviewed standards">
            {data.reviewed_standards.map((standard) => (
              <li key={standard}>{standard}</li>
            ))}
          </ul>
        </div>
        <div className="a11y-score" aria-label={`Score ${data.accessibility_score} out of 100. ${scoreBand}.`}>
          <span className="a11y-score-value">{data.accessibility_score}</span>
          <span className="a11y-score-denominator">/ 100</span>
          <span className="a11y-score-band">{scoreBand}</span>
        </div>
        <p className="a11y-disclaimer">{data.review_disclaimer}</p>
      </header>

      <section className="a11y-summary" aria-labelledby="a11y-summary-title">
        <div className="a11y-section-heading">
          <h3 id="a11y-summary-title">Severity summary</h3>
          <span>{data.findings.length} findings</span>
        </div>
        <dl className="a11y-summary-grid">
          {SEVERITY_ORDER.map((severity) => (
            <div className={`a11y-summary-item a11y-summary-item--${severity}`} key={severity}>
              <dt>{severity}</dt>
              <dd>{data.summary[severity]}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="a11y-findings-section" aria-labelledby="a11y-findings-title">
        <div className="a11y-section-heading">
          <h3 id="a11y-findings-title">Findings</h3>
          <span>Ordered by severity</span>
        </div>
        {orderedFindings.length > 0 ? (
          <div className="a11y-findings-list">
            {orderedFindings.map((finding) => (
              <AccessibilityFindingCard finding={finding} key={finding.id} />
            ))}
          </div>
        ) : (
          <p className="a11y-no-findings">No potential accessibility issues were identified.</p>
        )}
      </section>

      <section className="a11y-strengths-section" aria-labelledby="a11y-strengths-title">
        <div className="a11y-section-heading">
          <h3 id="a11y-strengths-title">Accessibility strengths</h3>
        </div>
        <ul className="a11y-strengths-list">
          {data.strengths.map((strength) => (
            <li key={strength.id}>
              <span className="a11y-category">{strength.category}</span>
              <p>{strength.description}</p>
              <span className="a11y-strength-id">{strength.id}</span>
            </li>
          ))}
        </ul>
      </section>

      <JsonPreview data={data} />
    </div>
  );
}