import { JsonPreview } from "./JsonPreview";
import { FormSectionRenderer } from "./FormSectionRenderer";
import type { FormResponse } from "../types/form";

interface FormRendererProps {
  data: FormResponse;
}

export function FormRenderer({ data }: FormRendererProps) {
  const fields = data.sections.flatMap((section) => section.fields);
  const requiredCount = fields.filter((field) => field.required).length;
  const conditionalCount = fields.filter((field) => field.conditional_rule != null).length;
  const validationCount = fields.reduce(
    (total, field) => total + field.validation_rules.length,
    0,
  );

  return (
    <div className="form-result">
      <section className="form-metadata" aria-labelledby="form-result-title">
        <p className="form-result-kicker">FORM SPECIFICATION</p>
        <h2 id="form-result-title">{data.form_name}</h2>
        <p>{data.form_description}</p>
      </section>

      <dl className="form-stats" aria-label="Form summary">
        <div><dt>Sections</dt><dd>{data.sections.length}</dd></div>
        <div><dt>Fields</dt><dd>{fields.length}</dd></div>
        <div><dt>Required</dt><dd>{requiredCount}</dd></div>
        <div><dt>Conditional</dt><dd>{conditionalCount}</dd></div>
        <div><dt>Rules</dt><dd>{validationCount}</dd></div>
      </dl>

      <div className="form-sections">
        {data.sections.map((section) => (
          <FormSectionRenderer key={section.id} section={section} />
        ))}
      </div>

      <section className="form-action-preview" aria-labelledby="form-actions-title">
        <h3 id="form-actions-title">Form actions</h3>
        <div className="form-action-list">
          {data.actions.map((action) => (
            <button
              className={`form-action form-action--${action.variant}`}
              key={action.id}
              type="button"
              disabled
            >
              {action.label}
            </button>
          ))}
        </div>
      </section>

      <section className="form-responsive" aria-labelledby="form-responsive-title">
        <h3 id="form-responsive-title">Responsive behavior</h3>
        <ul>
          {data.responsive_rules.map((rule) => (
            <li key={`${rule.breakpoint}-${rule.behavior}`}>
              <strong>{rule.breakpoint}</strong>
              <span>{rule.behavior}</span>
            </li>
          ))}
        </ul>
      </section>

      <JsonPreview data={data} />
    </div>
  );
}