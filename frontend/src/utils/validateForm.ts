import type {
  ConditionalOperator,
  FormActionVariant,
  FormField,
  FormFieldType,
  FormResponse,
  RuleValue,
  ValidationRuleType,
} from "../types/form";

const FIELD_TYPES = new Set<FormFieldType>([
  "TextInput",
  "NumberInput",
  "EmailInput",
  "PasswordInput",
  "TextArea",
  "DatePicker",
  "TimePicker",
  "Select",
  "SearchInput",
  "Checkbox",
  "RadioGroup",
  "Toggle",
  "FileUpload",
  "Heading",
  "Text",
  "Alert",
  "SummaryCard",
  "Divider",
]);

const VALIDATION_TYPES = new Set<ValidationRuleType>([
  "required",
  "min_length",
  "max_length",
  "min_value",
  "max_value",
  "pattern",
  "email",
  "phone",
  "date",
  "date_range",
  "file_type",
  "file_size",
  "custom",
]);

const CONDITIONAL_OPERATORS = new Set<ConditionalOperator>([
  "equals",
  "not_equals",
  "contains",
  "greater_than",
  "less_than",
  "is_checked",
]);

const ACTION_VARIANTS = new Set<FormActionVariant>([
  "primary",
  "secondary",
  "danger",
  "ghost",
]);

const ID_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function isId(value: unknown): value is string {
  return isNonEmptyString(value) && ID_PATTERN.test(value);
}

function isOptionalString(value: unknown): value is string | null | undefined {
  return value === undefined || value === null || isNonEmptyString(value);
}

function isRuleValue(value: unknown): value is RuleValue | undefined {
  return (
    value === undefined ||
    value === null ||
    typeof value === "string" ||
    typeof value === "boolean" ||
    (typeof value === "number" && Number.isFinite(value))
  );
}

function hasUniqueIds(ids: string[]): boolean {
  return new Set(ids).size === ids.length;
}

function isValidationRule(value: unknown): boolean {
  return (
    isRecord(value) &&
    typeof value.type === "string" &&
    VALIDATION_TYPES.has(value.type as ValidationRuleType) &&
    isRuleValue(value.value) &&
    isNonEmptyString(value.message)
  );
}

function isConditionalRule(value: unknown): boolean {
  return (
    isRecord(value) &&
    isId(value.depends_on) &&
    typeof value.operator === "string" &&
    CONDITIONAL_OPERATORS.has(value.operator as ConditionalOperator) &&
    isRuleValue(value.value)
  );
}

function isFormField(value: unknown): value is FormField {
  if (
    !isRecord(value) ||
    !isId(value.id) ||
    typeof value.type !== "string" ||
    !FIELD_TYPES.has(value.type as FormFieldType) ||
    !isNonEmptyString(value.label) ||
    value.label.length > 120 ||
    !isOptionalString(value.placeholder) ||
    !isOptionalString(value.help_text) ||
    typeof value.required !== "boolean" ||
    !Array.isArray(value.options) ||
    value.options.length > 20 ||
    !value.options.every(isNonEmptyString) ||
    !hasUniqueIds(value.options.map((option) => option.trim().toLowerCase())) ||
    !Array.isArray(value.validation_rules) ||
    value.validation_rules.length > 8 ||
    !value.validation_rules.every(isValidationRule)
  ) {
    return false;
  }

  if (
    value.placeholder !== undefined &&
    value.placeholder !== null &&
    value.placeholder.length > 160
  ) {
    return false;
  }
  if (
    value.help_text !== undefined &&
    value.help_text !== null &&
    value.help_text.length > 240
  ) {
    return false;
  }

  if (
    value.type === "Select" ||
    value.type === "RadioGroup"
  ) {
    if (value.options.length === 0) return false;
  }

  if (
    value.type !== "FileUpload" &&
    value.validation_rules.some(
      (rule) => isRecord(rule) && (rule.type === "file_type" || rule.type === "file_size"),
    )
  ) {
    return false;
  }

  return (
    value.conditional_rule === undefined ||
    value.conditional_rule === null ||
    isConditionalRule(value.conditional_rule)
  );
}

function isFormSection(value: unknown): boolean {
  return (
    isRecord(value) &&
    isId(value.id) &&
    isNonEmptyString(value.title) &&
    value.title.length <= 120 &&
    isOptionalString(value.description) &&
    (value.description == null || value.description.length <= 300) &&
    Array.isArray(value.fields) &&
    value.fields.length >= 1 &&
    value.fields.length <= 15 &&
    value.fields.every(isFormField)
  );
}

function isFormAction(value: unknown): boolean {
  return (
    isRecord(value) &&
    isId(value.id) &&
    isNonEmptyString(value.label) &&
    value.label.length <= 120 &&
    typeof value.variant === "string" &&
    ACTION_VARIANTS.has(value.variant as FormActionVariant)
  );
}

function isResponsiveRule(value: unknown): boolean {
  return (
    isRecord(value) &&
    isNonEmptyString(value.breakpoint) &&
    isNonEmptyString(value.behavior)
  );
}

export function isFormResponse(value: unknown): value is FormResponse {
  if (
    !isRecord(value) ||
    !isNonEmptyString(value.form_name) ||
    value.form_name.length > 100 ||
    !isNonEmptyString(value.form_description) ||
    value.form_description.length > 300 ||
    !Array.isArray(value.sections) ||
    value.sections.length < 1 ||
    value.sections.length > 8 ||
    !value.sections.every(isFormSection) ||
    !Array.isArray(value.actions) ||
    value.actions.length < 1 ||
    value.actions.length > 6 ||
    !value.actions.every(isFormAction) ||
    !Array.isArray(value.responsive_rules) ||
    value.responsive_rules.length < 1 ||
    value.responsive_rules.length > 5 ||
    !value.responsive_rules.every(isResponsiveRule)
  ) {
    return false;
  }

  const sections = value.sections as Array<Record<string, unknown>>;
  const sectionIds = sections.map((section) => section.id as string);
  if (!hasUniqueIds(sectionIds)) return false;

  const fields = sections.flatMap((section) => section.fields as FormField[]);
  const fieldIds = fields.map((field) => field.id);
  if (!hasUniqueIds(fieldIds)) return false;

  const fieldIdSet = new Set(fieldIds);
  if (
    fields.some((field) => {
      const rule = field.conditional_rule;
      return (
        rule != null &&
        (rule.depends_on === field.id || !fieldIdSet.has(rule.depends_on))
      );
    })
  ) {
    return false;
  }

  const actions = value.actions as Array<Record<string, unknown>>;
  return hasUniqueIds(actions.map((action) => action.id as string));
}

export function validateFormResponse(value: unknown): FormResponse {
  if (!isFormResponse(value)) {
    throw new Error("The backend returned an invalid UC3 form response.");
  }

  return value;
}