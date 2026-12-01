import { FormFieldRenderer } from "./FormFieldRenderer";
import type { FormSection } from "../types/form";

interface FormSectionRendererProps {
  section: FormSection;
}

export function FormSectionRenderer({ section }: FormSectionRendererProps) {
  return (
    <section className="form-section" aria-labelledby={`${section.id}-title`}>
      <header className="form-section-heading">
        <h3 id={`${section.id}-title`}>{section.title}</h3>
        {section.description && <p>{section.description}</p>}
      </header>
      <div className={`form-field-grid${section.fields.length > 1 ? " form-field-grid--two" : ""}`}>
        {section.fields.map((field) => (
          <FormFieldRenderer key={field.id} field={field} />
        ))}
      </div>
    </section>
  );
}