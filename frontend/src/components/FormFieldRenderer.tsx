import { FileUp } from "lucide-react";
import type { FormField, RuleValue, ValidationRule } from "../types/form";

interface FormFieldRendererProps {
  field: FormField;
}

function displayValue(value: RuleValue | undefined): string {
  if (value === undefined || value === null) return "";
  return String(value);
}

function formatRule(rule: ValidationRule): string {
  switch (rule.type) {
    case "required":
      return "Required";
    case "min_length":
      return `Minimum length: ${displayValue(rule.value)}`;
    case "max_length":
      return `Maximum length: ${displayValue(rule.value)}`;
    case "min_value":
      return `Minimum value: ${displayValue(rule.value)}`;
    case "max_value":
      return `Maximum amount: ${displayValue(rule.value)}`;
    case "pattern":
      return "Format validation";
    case "email":
      return "Valid email";
    case "phone":
      return "Valid phone number";
    case "date":
      return "Valid date";
    case "date_range":
      return "Valid date range";
    case "file_type":
      return `File types: ${displayValue(rule.value)
        .split(/[,.\s]+/)
        .filter(Boolean)
        .map((type) => type.toUpperCase())
        .join(", ")}`;
    case "file_size":
      return `Maximum file size: ${displayValue(rule.value)} MB`;
    case "custom":
      return rule.message;
  }
}

function conditionalDescription(field: FormField): string | null {
  const condition = field.conditional_rule;
  if (!condition) return null;

  const fieldName = condition.depends_on.replace(/-/g, " ");
  const formattedFieldName = fieldName.charAt(0).toUpperCase() + fieldName.slice(1);
  const operator = condition.operator.replace(/_/g, " ");
  const value = displayValue(condition.value);
  return value
    ? `Shown when ${formattedFieldName} ${operator} ${value}`
    : `Shown when ${formattedFieldName} ${operator}`;
}

function FilePreview({ field }: FormFieldRendererProps) {
  const fileTypes = field.validation_rules.find((rule) => rule.type === "file_type");
  const fileSize = field.validation_rules.find((rule) => rule.type === "file_size");
  const acceptedTypes = fileTypes ? displayValue(fileTypes.value).toUpperCase() : null;
  const maximumSize = fileSize ? `${displayValue(fileSize.value)} MB maximum` : null;

  return (
    <div className="form-file-preview" aria-label={`${field.label} upload requirements`}>
      <FileUp size={19} aria-hidden="true" />
      <span>{field.placeholder || "File upload preview; file selection is unavailable."}</span>
      {(acceptedTypes || maximumSize) && (
        <small>{[acceptedTypes, maximumSize].filter(Boolean).join(" · ")}</small>
      )}
    </div>
  );
}

export function FormFieldRenderer({ field }: FormFieldRendererProps) {
  const fullWidthTypes = new Set([
    "TextArea",
    "FileUpload",
    "Heading",
    "Text",
    "Alert",
    "SummaryCard",
    "Divider",
  ]);
  const fullWidth = fullWidthTypes.has(field.type);
  const condition = conditionalDescription(field);
  const controlId = `form-preview-${field.id}`;

  const renderControl = () => {
    switch (field.type) {
      case "TextInput":
      case "NumberInput":
      case "EmailInput":
      case "PasswordInput":
      case "DatePicker":
      case "TimePicker":
      case "SearchInput": {
        const inputType = {
          TextInput: "text",
          NumberInput: "number",
          EmailInput: "email",
          PasswordInput: "password",
          DatePicker: "date",
          TimePicker: "time",
          SearchInput: "search",
        }[field.type];
        return (
          <input
            id={controlId}
            type={inputType}
            placeholder={field.placeholder ?? ""}
            readOnly
            aria-readonly="true"
            aria-label={field.label}
          />
        );
      }
      case "TextArea":
        return (
          <textarea
            id={controlId}
            placeholder={field.placeholder ?? ""}
            readOnly
            aria-readonly="true"
            aria-label={field.label}
          />
        );
      case "Select":
        return (
          <select id={controlId} disabled aria-label={field.label}>
            <option value="">{field.placeholder || "Select an option"}</option>
            {field.options.map((option) => <option key={option}>{option}</option>)}
          </select>
        );
      case "RadioGroup":
        return (
          <fieldset className="form-choice-list" disabled>
            <legend className="visually-hidden">{field.label}</legend>
            {field.options.map((option, index) => (
              <label className="form-choice" key={option}>
                <input type="radio" name={controlId} value={option} checked={index === 0} readOnly />
                <span>{option}</span>
              </label>
            ))}
          </fieldset>
        );
      case "Checkbox":
        return (
          <label className="form-choice form-single-choice">
            <input id={controlId} type="checkbox" aria-label={field.label} disabled />
            <span>{field.placeholder || field.label}</span>
          </label>
        );
      case "Toggle":
        return (
          <label className="form-choice form-single-choice">
            <input id={controlId} type="checkbox" role="switch" aria-label={field.label} disabled />
            <span>{field.placeholder || field.label}</span>
          </label>
        );
      case "FileUpload":
        return <FilePreview field={field} />;
      case "Heading":
        return <h4 className="form-display-heading">{field.label}</h4>;
      case "Text":
        return <p className="form-display-text">{field.placeholder || field.label}</p>;
      case "Alert":
        return <aside className="form-display-alert" role="note">{field.placeholder || field.label}</aside>;
      case "SummaryCard":
        return (
          <article className="form-display-summary">
            <h4>{field.label}</h4>
            <p>{field.placeholder || "Summary preview"}</p>
          </article>
        );
      case "Divider":
        return <hr className="form-display-divider" aria-label={field.label} />;
      default:
        return (
          <div className="form-unknown-field" role="note">
            Preview unavailable for field type: {String(field.type)}
          </div>
        );
    }
  };

  const isInputLike = [
    "TextInput",
    "NumberInput",
    "EmailInput",
    "PasswordInput",
    "DatePicker",
    "TimePicker",
    "SearchInput",
    "TextArea",
    "Select",
  ].includes(field.type);
  const displayField = ["Heading", "Text", "Alert", "SummaryCard", "Divider"].includes(field.type);

  return (
    <article
      className={`form-field-card${fullWidth ? " form-field-card--full" : ""}${displayField ? " form-field-card--display" : ""}`}
      id={field.id}
    >
      {isInputLike && (
        <label className="form-field-label" htmlFor={controlId}>
          {field.label}
          {field.required && <span className="form-required">* Required</span>}
        </label>
      )}
      {!isInputLike && field.type !== "Divider" && (
        <div className="form-field-label form-field-label--display">
          {field.label}
          {field.required && <span className="form-required">* Required</span>}
        </div>
      )}
      {renderControl()}
      {field.help_text && <p className="form-field-help">{field.help_text}</p>}
      {condition && <p className="form-condition">{condition}</p>}
      {field.validation_rules.length > 0 && (
        <ul className="form-rule-list" aria-label={`${field.label} validation rules`}>
          {field.validation_rules.map((rule, index) => (
            <li key={`${rule.type}-${index}`}>{formatRule(rule)}</li>
          ))}
        </ul>
      )}
    </article>
  );
}