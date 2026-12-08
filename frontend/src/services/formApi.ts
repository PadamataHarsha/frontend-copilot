import axios from "axios";
import type { FormRequest, FormResponse } from "../types/form";
import { validateFormResponse } from "../utils/validateForm";
import { apiClient } from "./apiClient";

const FORM_ENDPOINT = "api/v1/use-cases/uc03/generate";

export async function generateForm(requirement: string): Promise<FormResponse> {
  const normalizedRequirement = requirement.trim();
  if (normalizedRequirement.length < 10) {
    throw new Error("Enter at least 10 characters before generating a form.");
  }
  if (normalizedRequirement.length > 10_000) {
    throw new Error("The requirement must not exceed 10,000 characters.");
  }

  const request: FormRequest = { requirement: normalizedRequirement };

  try {
    const response = await apiClient.post<unknown>(FORM_ENDPOINT, request);
    return validateFormResponse(response.data);
  } catch (error: unknown) {
    if (axios.isAxiosError(error)) {
      switch (error.response?.status) {
        case 404:
          throw new Error("The UC3 form endpoint was not found. Check the API routing.");
        case 422:
          throw new Error("The requirement was not accepted. Review it and try again.");
        default:
          if (!error.response) {
            throw new Error("The backend is unavailable. Confirm that FastAPI is running.");
          }
      }
    }
    throw error;
  }
}