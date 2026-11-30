export type ScreenLayoutType =
  | "single-column"
  | "sidebar-content"
  | "split-panel"
  | "dashboard-grid";

export type SectionLayoutType =
  | "single-column"
  | "two-column"
  | "three-column"
  | "grid"
  | "stack";

export type ButtonVariant =
  | "primary"
  | "secondary"
  | "danger"
  | "ghost";

export interface ScreenRequest {
  requirement: string;
}

export interface ScreenLayout {
  type: ScreenLayoutType;
  max_width: string;
  section_gap: string;
}

export interface ScreenComponent {
  id: string;
  type: string;
  label: string;
  placeholder?: string | null;
  value?: string | null;
  required: boolean;
  options: string[];
  variant?: ButtonVariant | null;
}

export interface ScreenSection {
  id: string;
  title: string;
  description?: string | null;
  layout: SectionLayoutType;
  components: ScreenComponent[];
}

export interface DesignTokens {
  primary_color: string;
  background_color: string;
  surface_color: string;
  text_color: string;
  muted_text_color: string;
  border_color: string;
  border_radius: string;
  spacing_unit: string;
  font_family: string;
}

export interface ResponsiveRule {
  breakpoint: string;
  behavior: string;
}

export interface ScreenResponse {
  screen_name: string;
  screen_description: string;
  layout: ScreenLayout;
  sections: ScreenSection[];
  design_tokens: DesignTokens;
  responsive_rules: ResponsiveRule[];
}