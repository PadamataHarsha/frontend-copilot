export type UseCaseId = "uc01" | "uc02" | "uc03" | "uc06" | "uc13";

export interface UseCaseConfig {
  id: UseCaseId;
  shortLabel: string;
  title: string;
  description: string;
  badge: string;
  category: string;
}

export const useCases: UseCaseConfig[] = [
  {
    id: "uc01",
    shortLabel: "Wireframe",
    title: "Requirement to Wireframe",
    description: "Turn a product idea into a clear, low-fidelity screen structure.",
    badge: "W",
    category: "Product design",
  },
  {
    id: "uc02",
    shortLabel: "Screen",
    title: "Requirement to Screen",
    description: "Convert a product requirement into a detailed, responsive screen specification.",
    badge: "S",
    category: "Product design",
  },
  {
    id: "uc03",
    shortLabel: "UC3",
    title: "Requirement to Form",
    description: "Convert a product requirement into a detailed, validated, responsive form specification.",
    badge: "F",
    category: "UI Creation",
  },
  {
    id: "uc06",
    shortLabel: "UC6",
    title: "Accessibility Reviewer",
    description:
      "Review a requirement, screen, or form specification for potential accessibility risks and strengths.",
    badge: "A",
    category: "Quality & Compliance",
  },
  {
    id: "uc13",
    shortLabel: "UC13",
    title: "UI Test Case Generator",
    description:
      "Convert a requirement, screen, or form specification into structured UI test cases covering behavior, validation, accessibility, and responsiveness.",
    badge: "T",
    category: "Quality & Testing",
  },
];