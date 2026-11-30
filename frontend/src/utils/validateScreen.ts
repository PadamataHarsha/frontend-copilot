import type {
  ButtonVariant,
  DesignTokens,
  ResponsiveRule,
  ScreenComponent,
  ScreenLayout,
  ScreenLayoutType,
  ScreenResponse,
  ScreenSection,
  SectionLayoutType,
} from "../types/screen";

const SCREEN_LAYOUT_TYPES = new Set<ScreenLayoutType>([
  "single-column",
  "sidebar-content",
  "split-panel",
  "dashboard-grid",
]);

const SECTION_LAYOUT_TYPES = new Set<SectionLayoutType>([
  "single-column",
  "two-column",
  "three-column",
  "grid",
  "stack",
]);

const BUTTON_VARIANTS = new Set<ButtonVariant>([
  "primary",
  "secondary",
  "danger",
  "ghost",
]);

const HEX_COLOR_PATTERN = /^#[0-9A-Fa-f]{6}$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return (
    typeof value === "object" &&
    value !== null &&
    !Array.isArray(value)
  );
}

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function isOptionalString(
  value: unknown,
): value is string | null | undefined {
  return (
    value === undefined ||
    value === null ||
    typeof value === "string"
  );
}

function isStringArray(value: unknown): value is string[] {
  return (
    Array.isArray(value) &&
    value.every((item) => typeof item === "string")
  );
}

function isScreenLayout(value: unknown): value is ScreenLayout {
  if (!isRecord(value)) {
    return false;
  }

  return (
    isNonEmptyString(value.type) &&
    SCREEN_LAYOUT_TYPES.has(value.type as ScreenLayoutType) &&
    isNonEmptyString(value.max_width) &&
    isNonEmptyString(value.section_gap)
  );
}

function isScreenComponent(
  value: unknown,
): value is ScreenComponent {
  if (!isRecord(value)) {
    return false;
  }

  const variantIsValid =
    value.variant === undefined ||
    value.variant === null ||
    (
      isNonEmptyString(value.variant) &&
      BUTTON_VARIANTS.has(value.variant as ButtonVariant)
    );

  return (
    isNonEmptyString(value.id) &&
    isNonEmptyString(value.type) &&
    isNonEmptyString(value.label) &&
    isOptionalString(value.placeholder) &&
    isOptionalString(value.value) &&
    typeof value.required === "boolean" &&
    isStringArray(value.options) &&
    value.options.length <= 20 &&
    variantIsValid
  );
}

function isScreenSection(value: unknown): value is ScreenSection {
  if (!isRecord(value)) {
    return false;
  }

  return (
    isNonEmptyString(value.id) &&
    isNonEmptyString(value.title) &&
    isOptionalString(value.description) &&
    isNonEmptyString(value.layout) &&
    SECTION_LAYOUT_TYPES.has(value.layout as SectionLayoutType) &&
    Array.isArray(value.components) &&
    value.components.length >= 1 &&
    value.components.length <= 12 &&
    value.components.every(isScreenComponent)
  );
}

function isDesignTokens(value: unknown): value is DesignTokens {
  if (!isRecord(value)) {
    return false;
  }

  const colors = [
    value.primary_color,
    value.background_color,
    value.surface_color,
    value.text_color,
    value.muted_text_color,
    value.border_color,
  ];

  return (
    colors.every(
      (color) =>
        typeof color === "string" &&
        HEX_COLOR_PATTERN.test(color),
    ) &&
    isNonEmptyString(value.border_radius) &&
    isNonEmptyString(value.spacing_unit) &&
    isNonEmptyString(value.font_family)
  );
}

function isResponsiveRule(
  value: unknown,
): value is ResponsiveRule {
  if (!isRecord(value)) {
    return false;
  }

  return (
    isNonEmptyString(value.breakpoint) &&
    isNonEmptyString(value.behavior)
  );
}

function hasUniqueIds(sections: ScreenSection[]): boolean {
  const sectionIds = sections.map((section) => section.id);

  if (new Set(sectionIds).size !== sectionIds.length) {
    return false;
  }

  const componentIds = sections.flatMap((section) =>
    section.components.map((component) => component.id),
  );

  return new Set(componentIds).size === componentIds.length;
}

export function isScreenResponse(
  value: unknown,
): value is ScreenResponse {
  if (!isRecord(value)) {
    return false;
  }

  if (
    !isNonEmptyString(value.screen_name) ||
    !isNonEmptyString(value.screen_description) ||
    !isScreenLayout(value.layout) ||
    !Array.isArray(value.sections) ||
    value.sections.length < 1 ||
    value.sections.length > 8 ||
    !value.sections.every(isScreenSection) ||
    !isDesignTokens(value.design_tokens) ||
    !Array.isArray(value.responsive_rules) ||
    value.responsive_rules.length > 5 ||
    !value.responsive_rules.every(isResponsiveRule)
  ) {
    return false;
  }

  return hasUniqueIds(value.sections);
}

export function validateScreenResponse(
  value: unknown,
): ScreenResponse {
  if (!isScreenResponse(value)) {
    throw new Error(
      "The backend returned an invalid UC2 screen response.",
    );
  }

  return value;
}