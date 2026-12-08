import axios from "axios";
import type {
  AccessibilityContentType,
  AccessibilityReviewRequest,
  AccessibilityReviewResponse,
} from "../types/accessibility";
import { validateAccessibilityReviewResponse } from "../utils/validateAccessibility";
import { apiClient } from "./apiClient";

const ACCESSIBILITY_ENDPOINT = "api/v1/use-cases/uc06/review";
const CONTENT_TYPES = new Set<AccessibilityContentType>([
  "screen",
  "form",
  "requirement",
]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function getSerializedContentLength(
  content: Record<string, unknown>,
): number {
  const serializedContent = JSON.stringify(content);
  let serializedLength = 0;
  for (const character of serializedContent) {
    const codePoint = character.codePointAt(0) ?? 0;
    serializedLength += codePoint <= 0x7f ? 1 : character.length * 6;
  }
  return serializedLength;
}

function validateRequest(
  request: AccessibilityReviewRequest,
): AccessibilityReviewRequest {
  if (!isRecord(request) || !CONTENT_TYPES.has(request.content_type as AccessibilityContentType)) {
    throw new Error("Choose a valid content type before reviewing.");
  }

  if (request.content_type === "requirement") {
    if (typeof request.content !== "string") {
      throw new Error("Enter a requirement between 10 and 10,000 characters.");
    }

    const requirement = request.content.trim();
    if (requirement.length < 10 || requirement.length > 10_000) {
      throw new Error("Enter a requirement between 10 and 10,000 characters.");
    }

    return { content_type: "requirement", content: requirement };
  }

  if (!isRecord(request.content) || Object.keys(request.content).length === 0) {
    throw new Error("Enter a valid nonempty JSON object.");
  }

  let serializedLength: number;
  try {
    serializedLength = getSerializedContentLength(request.content);
  } catch {
    throw new Error("Enter a valid nonempty JSON object.");
  }

  if (serializedLength > 100_000) {
    throw new Error("Structured content must not exceed 100,000 characters.");
  }

  return request;
}

export async function reviewAccessibility(
  request: AccessibilityReviewRequest,
): Promise<AccessibilityReviewResponse> {
  const validatedRequest = validateRequest(request);

  try {
    const response = await apiClient.post<unknown>(
      ACCESSIBILITY_ENDPOINT,
      validatedRequest,
    );
    return validateAccessibilityReviewResponse(response.data);
  } catch (error: unknown) {
    if (axios.isAxiosError(error)) {
      switch (error.response?.status) {
        case 404:
          throw new Error("The UC6 accessibility review endpoint was not found.");
        case 422:
          throw new Error("The review input was not accepted. Check its content and try again.");
        default:
          if (!error.response) {
            throw new Error("The backend is unavailable. Confirm that FastAPI is running.");
          }
          throw new Error("The accessibility review could not be completed. Try again.");
      }
    }

    throw error;
  }
}