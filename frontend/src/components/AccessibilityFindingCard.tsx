import type { AccessibilityFinding } from "../types/accessibility";

interface AccessibilityFindingCardProps {
  finding: AccessibilityFinding;
}

export function AccessibilityFindingCard({
  finding,
}: AccessibilityFindingCardProps) {
  return (
    <article className={`a11y-finding a11y-finding--${finding.severity}`}>
      <div className="a11y-finding-meta">
        <span className={`a11y-severity a11y-severity--${finding.severity}`}>
          {finding.severity}
        </span>
        <span className="a11y-category">{finding.category}</span>
        {finding.component_id && (
          <span className="a11y-component-id">{finding.component_id}</span>
        )}
      </div>
      <h3 className="a11y-criterion">{finding.criterion}</h3>
      <dl className="a11y-finding-details">
        <div>
          <dt>Issue</dt>
          <dd>{finding.issue}</dd>
        </div>
        <div>
          <dt>Impact</dt>
          <dd>{finding.impact}</dd>
        </div>
        <div>
          <dt>Recommendation</dt>
          <dd>{finding.recommendation}</dd>
        </div>
        {finding.example_fix && (
          <div>
            <dt>Example fix</dt>
            <dd>{finding.example_fix}</dd>
          </div>
        )}
      </dl>
      <span className="a11y-finding-id">Finding {finding.id}</span>
    </article>
  );
}