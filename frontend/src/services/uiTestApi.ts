import axios from "axios";
import { apiClient } from "./apiClient";
import type {
  UITestContentType,
  UITestFocus,
  UITestSuiteRequest,
  UITestSuiteResponse,
} from "../types/uiTest";
import { validateUITestSuiteResponse } from "../utils/validateUITest";

const UI_TEST_ENDPOINT = "api/v1/use-cases/uc13/generate";
const CONTENT_TYPES = new Set<UITestContentType>([
  "requirement",
  "screen",
  "form",
]);
const TEST_FOCUS_VALUES = new Set<UITestFocus>([
  "functional",
  "validation",
  "negative",
  "boundary",
  "conditional",
  "accessibility",
  "responsive",
  "file-upload",
  "keyboard",
  "status",
]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function getSerializedContentLength(content: Record<string, unknown>): number {
  const serialized = JSON.stringify(content);
  let length = 0;
  for (const character of serialized) {
    const codePoint = character.codePointAt(0) ?? 0;
    length += codePoint <= 0x7f ? 1 : character.length * 6;
  }
  return length;
}

function validateRequest(request: UITestSuiteRequest): UITestSuiteRequest {
  if (
    !isRecord(request) ||
    typeof request.content_type !== "string" ||
    !CONTENT_TYPES.has(request.content_type as UITestContentType)
  ) {
    throw new Error("Choose a valid test source before generating a suite.");
  }

  const focus = request.test_focus ?? [];
  if (
    !Array.isArray(focus) ||
    focus.length > 10 ||
    !focus.every(
      (value) => typeof value === "string" && TEST_FOCUS_VALUES.has(value as UITestFocus),
    )
  ) {
    throw new Error("Choose valid test-focus areas.");
  }
  const normalizedFocus = [...new Set(focus)] as UITestFocus[];

  if (request.content_type === "requirement") {
    if (typeof request.content !== "string") {
      throw new Error("Enter a requirement between 10 and 10,000 characters.");
    }
    const content = request.content.trim();
    if (content.length < 10 || content.length > 10_000) {
      throw new Error("Enter a requirement between 10 and 10,000 characters.");
    }
    return {
      content_type: "requirement",
      content,
      test_focus: normalizedFocus,
    };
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
  return {
    content_type: request.content_type,
    content: request.content,
    test_focus: normalizedFocus,
  };
}

export async function generateUITestSuite(
  request: UITestSuiteRequest,
): Promise<UITestSuiteResponse> {
  const validatedRequest = validateRequest(request);
  try {
    const response = await apiClient.post<unknown>(
      UI_TEST_ENDPOINT,
      validatedRequest,
    );
    return validateUITestSuiteResponse(response.data);
  } catch (error: unknown) {
    if (axios.isAxiosError(error)) {
      switch (error.response?.status) {
        case 404:
          throw new Error("The UC13 UI test generator endpoint was not found.");
        case 422:
          throw new Error("The test-suite input was not accepted. Check its content and try again.");
        default:
          if (!error.response) {
            throw new Error("The backend is unavailable. Confirm that FastAPI is running.");
          }
          throw new Error("The UI test suite could not be generated. Try again.");
      }
    }
    throw error;
  }
}
