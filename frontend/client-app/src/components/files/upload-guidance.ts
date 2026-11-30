import { isAxiosError } from "axios";

export const UPLOAD_STUCK_THRESHOLD_MS = 60_000;

export const uploadCopy = {
  drop: "Drop files here",
  browse: "Drag & drop files here, or click to browse",
  limit: "Any file type, up to 100MB per file",
  uploads: "Uploads",
  complete: "Upload complete — closing shortly",
  clearCompleted: "Clear completed",
  cancel: "Cancel upload",
  retry: "Retry upload",
  finishing: "Finishing upload…",
  stuck: "This upload is taking longer than expected.",
  failed: "Upload failed.",
  retryGuidance:
    "Check the destination folder before retrying to avoid creating a duplicate. If the file isn’t there, retry the upload. If this happens again, contact support.",
  tooLarge: "Choose a smaller file or reduce its size, then try again.",
  unsupported: "Make sure the file isn’t empty, or save it in a different format and try again.",
  permission: "Choose a folder you can upload to or ask the folder owner for access.",
  quota: "Free up storage or ask your administrator for more space, then try again.",
  signIn: "Sign in again before uploading.",
  otherClientError: "Check the file and destination folder. If you still can’t upload, contact support.",
  supportReference: "Support reference:",
} as const;

function getNextStep(status?: number, code?: string) {
  if (code === "quota_exceeded" || code === "storage_quota_exceeded") return "quota";
  switch (status) {
    case 400:
    case 415:
      return "unsupported";
    case 401:
      return "signIn";
    case 403:
      return "permission";
    case 413:
      return "tooLarge";
    case 408:
    case 429:
      return "retryGuidance";
    default:
      return status !== undefined && status >= 400 && status < 500
        ? "otherClientError"
        : "retryGuidance";
  }
}

export function getUploadFailure(error: unknown) {
  const response = isAxiosError<{ error?: string; code?: string }>(error) ? error.response : undefined;
  const nextStep = getNextStep(response?.status, response?.data?.code ?? response?.data?.error);
  const reference = response?.headers["x-request-id"];
  const supportReference = typeof reference === "string" ? reference.trim() || undefined : undefined;
  return { nextStep: uploadCopy[nextStep], supportReference, canRetry: nextStep === "retryGuidance" };
}
