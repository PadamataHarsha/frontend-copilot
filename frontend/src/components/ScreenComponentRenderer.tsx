import type { ScreenComponent } from "../types/screen";

interface ScreenComponentRendererProps {
  component: ScreenComponent;
}

function RequiredMarker({ required }: { required: boolean }) {
  return required ? <span className="screen-required" aria-label="required">*</span> : null;
}

function ComponentLabel({ component }: ScreenComponentRendererProps) {
  return <span className="screen-component-label">{component.label}<RequiredMarker required={component.required} /></span>;
}

function FieldPreview({ component, inputType = "text" }: { component: ScreenComponent; inputType?: string }) {
  return (
    <div className="screen-field">
      <label htmlFor={`preview-${component.id}`}><ComponentLabel component={component} /></label>
      <input id={`preview-${component.id}`} type={inputType} value={component.value ?? ""} placeholder={component.placeholder ?? undefined} readOnly aria-required={component.required} />
    </div>
  );
}

function OptionsPreview({ component }: ScreenComponentRendererProps) {
  return (
    <div className="screen-options" aria-label={`${component.label} options`}>
      {component.options.map((option) => <span className="screen-option" key={option}>{option}</span>)}
    </div>
  );
}

function SummaryPreview({ component }: ScreenComponentRendererProps) {
  return (
    <div className="screen-summary-card">
      <ComponentLabel component={component} />
      {component.value && <strong>{component.value}</strong>}
      {component.options.length > 0 && <dl>{component.options.map((item, index) => <div key={`${item}-${index}`}><dt>{item}</dt><dd>{index === 0 && component.value ? component.value : "—"}</dd></div>)}</dl>}
    </div>
  );
}

export function ScreenComponentRenderer({ component }: ScreenComponentRendererProps) {
  const type = component.type.replace(/[-_\s]/g, "").toLowerCase();

  switch (type) {
    case "heading":
      return <div className="screen-component screen-heading-preview"><ComponentLabel component={component} />{component.value && <h4>{component.value}</h4>}</div>;
    case "text":
      return <div className="screen-component screen-text-preview"><ComponentLabel component={component} /><p>{component.value ?? component.placeholder ?? "Text content"}</p></div>;
    case "summarycard":
      return <SummaryPreview component={component} />;
    case "card":
      return <div className="screen-generic-card"><ComponentLabel component={component} />{component.value && <p>{component.value}</p>}{component.options.length > 0 && <OptionsPreview component={component} />}</div>;
    case "form":
      return <div className="screen-form-preview"><ComponentLabel component={component} /><p>{component.placeholder ?? "Form fields"}</p></div>;
    case "textinput":
    case "searchinput":
      return <FieldPreview component={component} />;
    case "numberinput":
      return <FieldPreview component={component} inputType="number" />;
    case "emailinput":
      return <FieldPreview component={component} inputType="email" />;
    case "passwordinput":
      return <FieldPreview component={component} inputType="password" />;
    case "textarea":
      return <div className="screen-field"><label htmlFor={`preview-${component.id}`}><ComponentLabel component={component} /></label><textarea id={`preview-${component.id}`} value={component.value ?? ""} placeholder={component.placeholder ?? undefined} readOnly aria-required={component.required} rows={3} /></div>;
    case "datepicker":
      return <FieldPreview component={component} inputType="date" />;
    case "timepicker":
      return <FieldPreview component={component} inputType="time" />;
    case "select":
      return <div className="screen-field"><label htmlFor={`preview-${component.id}`}><ComponentLabel component={component} /></label><select id={`preview-${component.id}`} value={component.value ?? ""} disabled aria-required={component.required}><option value="">{component.placeholder ?? "Select an option"}</option>{component.options.map((option) => <option key={option}>{option}</option>)}</select></div>;
    case "checkbox":
      return <label className="screen-choice"><input type="checkbox" checked={component.value?.toLowerCase() === "true"} disabled aria-required={component.required} /><ComponentLabel component={component} /></label>;
    case "radiogroup":
      return <fieldset className="screen-choice-group"><legend><ComponentLabel component={component} /></legend>{component.options.map((option, index) => <label className="screen-choice" key={option}><input type="radio" name={`preview-${component.id}`} checked={component.value === option} disabled readOnly aria-required={component.required} />{option}{index === 0 && component.options.length === 0 ? component.placeholder : ""}</label>)}</fieldset>;
    case "toggle":
      return <label className="screen-choice"><input type="checkbox" role="switch" checked={component.value?.toLowerCase() === "true"} disabled aria-required={component.required} /><ComponentLabel component={component} /></label>;
    case "button":
      return <div className="screen-action-preview"><ComponentLabel component={component} /><button className={`screen-action screen-action--${component.variant ?? "secondary"}`} type="button" disabled>{component.value ?? component.placeholder ?? component.label}</button></div>;
    case "table":
      return <div className="screen-table-preview"><ComponentLabel component={component} /><table><thead><tr>{(component.options.length ? component.options : [component.label]).map((option) => <th key={option} scope="col">{option}</th>)}</tr></thead><tbody><tr><td colSpan={Math.max(component.options.length, 1)}>{component.value ?? component.placeholder ?? "Table data"}</td></tr></tbody></table></div>;
    case "list":
      return <div className="screen-list-preview"><ComponentLabel component={component} /><ul>{(component.options.length ? component.options : [component.value ?? component.placeholder ?? "List item"]).map((item) => <li key={item}>{item}</li>)}</ul></div>;
    case "tabs":
      return <div className="screen-tabs-preview"><ComponentLabel component={component} /><div role="tablist" aria-label={component.label}>{component.options.map((option, index) => <button key={option} type="button" role="tab" aria-selected={index === 0} disabled>{option}</button>)}</div></div>;
    case "stepper":
      return <div className="screen-stepper-preview"><ComponentLabel component={component} /><ol>{component.options.map((option, index) => <li key={option} aria-current={index === 0 ? "step" : undefined}><span>{index + 1}</span>{option}</li>)}</ol></div>;
    case "alert":
      return <div className="screen-alert-preview" role="note"><ComponentLabel component={component} /><p>{component.value ?? component.placeholder ?? "Important information"}</p></div>;
    case "modal":
      return <div className="screen-modal-preview"><ComponentLabel component={component} /><p>{component.value ?? component.placeholder ?? "Dialog content"}</p></div>;
    case "pagination":
      return <div className="screen-pagination-preview"><ComponentLabel component={component} /><button type="button" disabled aria-label="Previous page">‹</button><span>{component.value ?? "1"}</span><button type="button" disabled aria-label="Next page">›</button></div>;
    case "statusbadge":
      return <div className="screen-status-preview"><ComponentLabel component={component} /><span>{component.value ?? component.placeholder ?? "Status"}</span></div>;
    case "fileupload":
      return <div className="screen-field"><label htmlFor={`preview-${component.id}`}><ComponentLabel component={component} /></label><input id={`preview-${component.id}`} type="file" disabled aria-required={component.required} /><span className="screen-placeholder">{component.placeholder ?? "Choose a file"}</span></div>;
    case "divider":
      return <div className="screen-divider-preview"><hr /><ComponentLabel component={component} /></div>;
    case "avatar":
      return <div className="screen-avatar-preview"><span aria-hidden="true">{(component.value ?? component.label).trim().slice(0, 2).toUpperCase()}</span><ComponentLabel component={component} /></div>;
    default:
      return <div className="screen-generic-card"><ComponentLabel component={component} /><span className="screen-component-type">{component.type}</span>{component.value && <p>{component.value}</p>}{component.placeholder && <span className="screen-placeholder">{component.placeholder}</span>}{component.options.length > 0 && <OptionsPreview component={component} />}</div>;
  }
}