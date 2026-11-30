export type UseCaseId = "uc01" | "uc02";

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
];