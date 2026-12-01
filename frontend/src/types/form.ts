export type FormFieldType =
  | "TextInput"
  | "NumberInput"
  | "EmailInput"
  | "PasswordInput"
  | "TextArea"
  | "DatePicker"
  | "TimePicker"
  | "Select"
  | "SearchInput"
  | "Checkbox"
  | "RadioGroup"
  | "Toggle"
  | "FileUpload"
  | "Heading"
  | "Text"
  | "Alert"
  | "SummaryCard"
  | "Divider";

export type ValidationRuleType =
  | "required"
  | "min_length"
  | "max_length"
  | "min_value"
  | "max_value"
  | "pattern"
  | "email"
  | "phone"
  | "date"
  | "date_range"
  | "file_type"
  | "file_size"
  | "custom";

export type ConditionalOperator =
  | "equals"
  | "not_equals"
  | "contains"
  | "greater_than"
  | "less_than"
  | "is_checked";

export type FormActionVariant = "primary" | "secondary" | "danger" | "ghost";
export type RuleValue = string | number | boolean | null;

export interface FormRequest {
  requirement: string;
}

export interface ValidationRule {
  type: ValidationRuleType;
  value?: RuleValue;
  message: string;
}

export interface ConditionalRule {
  depends_on: string;
  operator: ConditionalOperator;
  value?: RuleValue;
}

export interface FormField {
  id: string;
  type: FormFieldType;
  label: string;
  placeholder?: string | null;
  help_text?: string | null;
  required: boolean;
  options: string[];
  validation_rules: ValidationRule[];
  conditional_rule?: ConditionalRule | null;
}

export interface FormSection {
  id: string;
  title: string;
  description?: string | null;
  fields: FormField[];
}

export interface FormAction {
  id: string;
  label: string;
  variant: FormActionVariant;
}

export interface ResponsiveRule {
  breakpoint: string;
  behavior: string;
}

export interface FormResponse {
  form_name: string;
  form_description: string;
  sections: FormSection[];
  actions: FormAction[];
  responsive_rules: ResponsiveRule[];
}