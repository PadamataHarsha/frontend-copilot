import { ScreenComponentRenderer } from "./ScreenComponentRenderer";
import type { ScreenSection } from "../types/screen";

interface ScreenSectionRendererProps {
  section: ScreenSection;
}

export function ScreenSectionRenderer({ section }: ScreenSectionRendererProps) {
  return (
    <section className="screen-section" aria-labelledby={`section-${section.id}`}>
      <header className="screen-section-heading">
        <h3 id={`section-${section.id}`}>{section.title}</h3>
        {section.description && <p>{section.description}</p>}
      </header>
      <div className={`screen-section-layout screen-section-layout--${section.layout}`}>
        {section.components.map((component) => <ScreenComponentRenderer key={component.id} component={component} />)}
      </div>
    </section>
  );
}