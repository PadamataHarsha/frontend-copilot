import type { UITestCase } from "../types/uiTest";

interface UITestCaseCardProps {
  testCase: UITestCase;
  expanded?: boolean;
}

export function UITestCaseCard({
  testCase,
  expanded = false,
}: UITestCaseCardProps) {
  return (
    <details className="uc13-test-card" open={expanded}>
      <summary className="uc13-test-card-summary">
        <span className="uc13-test-id">{testCase.id}</span>
        <span className="uc13-test-title">{testCase.title}</span>
        <span className={`uc13-badge uc13-priority-${testCase.priority}`}>
          {testCase.priority} priority
        </span>
        <span className="uc13-expand-indicator" aria-hidden="true">⌄</span>
      </summary>
      <div className="uc13-test-card-content">
        <p className="uc13-test-description">{testCase.description}</p>
        <div className="uc13-test-badges">
          <span className="uc13-badge uc13-category-badge">{testCase.category}</span>
          <span className="uc13-badge uc13-level-badge">{testCase.level}</span>
        </div>

        {testCase.source_ids && testCase.source_ids.length > 0 && (
          <section className="uc13-card-section" aria-label="Source components">
            <h4>Source IDs</h4>
            <ul className="uc13-chip-list">
              {testCase.source_ids.map((sourceId) => (
                <li className="uc13-id-chip" key={sourceId}>{sourceId}</li>
              ))}
            </ul>
          </section>
        )}

        {testCase.preconditions.length > 0 && (
          <section className="uc13-card-section">
            <h4>Preconditions</h4>
            <ul>
              {testCase.preconditions.map((precondition, index) => (
                <li key={`${testCase.id}-precondition-${index}`}>{precondition}</li>
              ))}
            </ul>
          </section>
        )}

        {testCase.test_data.length > 0 && (
          <section className="uc13-card-section">
            <h4>Test data</h4>
            <div className="uc13-data-table-wrap">
              <table className="uc13-data-table">
                <thead>
                  <tr><th scope="col">Name</th><th scope="col">Value</th><th scope="col">Description</th></tr>
                </thead>
                <tbody>
                  {testCase.test_data.map((item, index) => (
                    <tr key={`${testCase.id}-data-${index}`}>
                      <th scope="row">{item.name}</th>
                      <td>{item.value}</td>
                      <td>{item.description}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}

        <section className="uc13-card-section">
          <h4>Steps</h4>
          <ol>
            {testCase.steps.map((step, index) => (
              <li key={`${testCase.id}-step-${index}`}>{step}</li>
            ))}
          </ol>
        </section>

        <section className="uc13-card-section">
          <h4>Expected results</h4>
          <ul className="uc13-expected-results">
            {testCase.expected_results.map((expectedResult, index) => (
              <li key={`${testCase.id}-result-${index}`}>{expectedResult}</li>
            ))}
          </ul>
        </section>

        <section className="uc13-card-section">
          <h4>Tags</h4>
          <ul className="uc13-chip-list">
            {testCase.tags.map((tag) => (
              <li className="uc13-tag-chip" key={tag}>{tag}</li>
            ))}
          </ul>
        </section>
      </div>
    </details>
  );
}
