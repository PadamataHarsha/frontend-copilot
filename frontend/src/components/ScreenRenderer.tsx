import type { CSSProperties } from "react";
import { JsonPreview } from "./JsonPreview";
import { ScreenSectionRenderer } from "./ScreenSectionRenderer";
import type { DesignTokens, ScreenResponse } from "../types/screen";

interface ScreenRendererProps {
  data: ScreenResponse;
}

type ScreenVariables = CSSProperties & {
  "--screen-primary": string;
  "--screen-background": string;
  "--screen-surface": string;
  "--screen-text": string;
  "--screen-muted": string;
  "--screen-border": string;
  "--screen-radius": string;
  "--screen-spacing": string;
  "--screen-font": string;
  "--screen-section-gap": string;
};

const FALLBACKS = {
  primary_color: "#1768e8",
  background_color: "#f4f6f9",
  surface_color: "#ffffff",
  text_color: "#1d2b3f",
  muted_text_color: "#68778b",
  border_color: "#dfe5ec",
} as const;

function safeColor(value: string, fallback: string): string {
  return /^#[0-9a-f]{6}$/i.test(value) ? value : fallback;
}

function safeLength(value: string, fallback: string): string {
  return /^(?:[0-9]{1,2}px|(?:[0-9]|[1-9][0-9])(?:\.[0-9]{1,2})?rem)$/.test(value)
    ? value
    : fallback;
}

function safeMaxWidth(value: string, fallback: string): string {
  const match = /^(\d{1,4})(px|rem)$/.exec(value);
  if (!match) return fallback;
  const amount = Number(match[1]);
  const limit = match[2] === "px" ? 1600 : 100;
  return amount > 0 && amount <= limit ? `${amount}${match[2]}` : fallback;
}

function safeFont(value: string): string {
  const fonts: Record<string, string> = {
    "dm sans": '"DM Sans", sans-serif',
    manrope: '"Manrope", sans-serif',
    inter: 'Inter, sans-serif',
    "inter, system-ui, sans-serif": "Inter, system-ui, sans-serif",
    arial: 'Arial, sans-serif',
    "system-ui": "system-ui, sans-serif",
     "sans-serif": "sans-serif",
  };
  return fonts[value.trim().toLowerCase()] ?? '"DM Sans", sans-serif';
}

function screenVariables(tokens: DesignTokens, sectionGap: string): ScreenVariables {
  return {
    "--screen-primary": safeColor(tokens.primary_color, FALLBACKS.primary_color),
    "--screen-background": safeColor(tokens.background_color, FALLBACKS.background_color),
    "--screen-surface": safeColor(tokens.surface_color, FALLBACKS.surface_color),
    "--screen-text": safeColor(tokens.text_color, FALLBACKS.text_color),
    "--screen-muted": safeColor(tokens.muted_text_color, FALLBACKS.muted_text_color),
    "--screen-border": safeColor(tokens.border_color, FALLBACKS.border_color),
    "--screen-radius": safeLength(tokens.border_radius, "8px"),
    "--screen-spacing": safeLength(tokens.spacing_unit, "8px"),
    "--screen-font": safeFont(tokens.font_family),
    "--screen-section-gap": safeLength(sectionGap, "16px"),
  };
}

export function ScreenRenderer({ data }: ScreenRendererProps) {
  const variables = screenVariables(data.design_tokens, data.layout.section_gap);

  return (
    <div className="screen-result">
      <div className="screen-browser" style={variables}>
        <div className="screen-browser-bar" aria-hidden="true"><span /><span /><span /><span className="screen-browser-caption">Screen preview</span></div>
        <article className="screen-canvas" style={{ maxWidth: safeMaxWidth(data.layout.max_width, "1024px") }}>
          <header className="screen-metadata">
            <span className="screen-layout-tag">{data.layout.type}</span>
            <h2>{data.screen_name}</h2>
            <p>{data.screen_description}</p>
          </header>
          <div className="screen-sections">
            {data.sections.map((section) => <ScreenSectionRenderer key={section.id} section={section} />)}
          </div>
        </article>
      </div>
      <section className="responsive-rules" aria-labelledby="responsive-rules-heading">
        <h3 id="responsive-rules-heading">Responsive behavior</h3>
        <ul>{data.responsive_rules.map((rule) => <li key={`${rule.breakpoint}-${rule.behavior}`}><strong>{rule.breakpoint}</strong><span>{rule.behavior}</span></li>)}</ul>
      </section>
      <JsonPreview data={data} />
    </div>
  );
}