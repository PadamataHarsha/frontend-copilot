import type {
  ScreenRequest,
  ScreenResponse,
} from "../types/screen";
import { validateScreenResponse } from "../utils/validateScreen";
import { apiClient } from "./apiClient";

const SCREEN_ENDPOINT = "api/v1/use-cases/uc02/generate";

export async function generateScreen(
  requirement: string,
): Promise<ScreenResponse> {
  const normalizedRequirement = requirement.trim();

  if (normalizedRequirement.length < 10) {
    throw new Error(
      "Enter at least 10 characters before generating a screen.",
    );
  }

  if (normalizedRequirement.length > 10_000) {
    throw new Error(
      "The requirement must not exceed 10,000 characters.",
    );
  }

  const request: ScreenRequest = {
    requirement: normalizedRequirement,
  };

  const response = await apiClient.post<unknown>(
    SCREEN_ENDPOINT,
    request,
  );

  return validateScreenResponse(response.data);
}