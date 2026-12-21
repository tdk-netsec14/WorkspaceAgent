import type { ActionStatus, WorkflowStatus } from "./types";

export const statusLabels: Record<WorkflowStatus | ActionStatus, string> = {
  RUNNING: "Running",
  COMPLETED: "Completed",
  PARTIAL: "Partially completed",
  FAILED: "Failed",
  INTERRUPTED: "Interrupted",
  PENDING: "Awaiting approval",
  EXECUTING: "Executing",
  SUCCEEDED: "Applied",
  REJECTED: "Rejected",
  EXPIRED: "Expired",
  STALE: "Out of date",
  UNKNOWN: "Outcome uncertain",
};

export function localTime(value: string): string {
  return new Date(value).toLocaleString(undefined, {
    dateStyle: "medium", timeStyle: "short",
  });
}

export function zonedTime(value: string, timezone: string): string {
  const date = new Date(value);
  const options: Intl.DateTimeFormatOptions = {
    year: "numeric", month: "short", day: "numeric",
    hour: "numeric", minute: "2-digit", timeZoneName: "shortOffset",
  };
  if (date.getUTCSeconds() || date.getUTCMilliseconds()) {
    options.second = "2-digit";
    if (date.getUTCMilliseconds()) options.fractionalSecondDigits = 3;
  }
  try {
    return date.toLocaleString(undefined, { ...options, timeZone: timezone });
  } catch {
    return date.toLocaleString(undefined, { ...options, timeZone: "UTC" }) + " (UTC)";
  }
}

// Date-only values are calendar dates, not instants in the browser's timezone.
export function calendarDate(value: string): string {
  const date = new Date(value + "T00:00:00Z");
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== value) {
    return value;
  }
  return date.toLocaleDateString(undefined, { dateStyle: "medium", timeZone: "UTC" });
}

export function spreadsheetLink(id: string): string {
  return "https://docs.google.com/spreadsheets/d/" + encodeURIComponent(id) + "/edit";
}

export function stopMessage(reason: string | null | undefined): string | null {
  if (!reason || reason === "COMPLETED") return null;
  switch (reason) {
    case "LLM_TIMEOUT":
      return "The assistant timed out. Review any saved results before trying again.";
    case "LLM_CONNECTION_FAILED":
      return "The assistant could not reach the AI service. Review any saved results before trying again.";
    case "LLM_RATE_LIMITED":
      return "The AI service reached a usage limit. Review any saved results and try again later.";
    case "WORKFLOW_TIMEOUT":
    case "MAX_MODEL_CALLS":
      return "The request reached an execution limit. Review the saved results.";
    default:
      return "The request stopped before finishing normally. Review the saved results and History.";
  }
}
