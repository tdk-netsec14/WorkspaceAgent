import type {
  ActionManifest,
  ToolName,
  WorkflowRequest,
} from "./types";

export const SHEET_RANGE = "Tasks!A1:D51";

export interface WorkflowFields {
  request: string;
  allowSheet: boolean;
  sheetUrl: string;
  allowDraft: boolean;
  allowEvent: boolean;
  recipient: string;
  windowStart: string;
  windowEnd: string;
  duration: string;
}

export const initialFields: WorkflowFields = {
  request: "",
  allowSheet: false,
  sheetUrl: "",
  allowDraft: false,
  allowEvent: false,
  recipient: "",
  windowStart: "",
  windowEnd: "",
  duration: "30",
};

export interface WorkflowReview {
  body: WorkflowRequest;
  manifest: ActionManifest;
}

function sheetId(value: string): string {
  let url: URL;

  try {
    url = new URL(value.trim());
  } catch {
    throw new Error("Enter a valid Google Sheets URL.");
  }

  const match =
    /^\/spreadsheets\/d\/([A-Za-z0-9_-]{1,128})(?:\/(?:edit|view))?\/?$/
      .exec(url.pathname);

  if (
    value.length > 2048 ||
    url.origin !== "https://docs.google.com" ||
    url.username ||
    url.password ||
    !match
  ) {
    throw new Error(
      "Use an HTTPS Google Sheets document URL from docs.google.com."
    );
  }

  return match[1];
}

function recipientAddress(value: string): string {
  const address = value.trim();

  if (
    address.length > 254 ||
    !/^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z0-9-]+$/
      .test(address)
  ) {
    throw new Error("Enter exactly one email address.");
  }

  const at = address.lastIndexOf("@");

  return address.slice(0, at) +
    address.slice(at).toLowerCase();
}

function localDate(value: string): Date {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(value)) {
    throw new Error("Enter both calendar dates and times.");
  }

  const date = new Date(value);
  const pad = (n: number) => String(n).padStart(2, "0");

  const local =
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}`;

  if (!Number.isFinite(date.getTime()) || local !== value) {
    throw new Error("Choose a valid local date and time.");
  }

  return date;
}

export function buildReview(
  fields: WorkflowFields,
  timezone: string,
): WorkflowReview {
  const request = fields.request.trim();

  if (!request || request.length > 2000) {
    throw new Error(
      "Enter a workflow request of up to 2,000 characters."
    );
  }

  if (
    !fields.allowSheet &&
    !fields.allowDraft &&
    !fields.allowEvent
  ) {
    throw new Error("Select at least one workspace capability.");
  }

  const id = fields.allowSheet
    ? sheetId(fields.sheetUrl)
    : null;

  const recipient = fields.allowDraft
    ? recipientAddress(fields.recipient)
    : null;

  let start: string | null = null;
  let end: string | null = null;
  let duration: number | null = null;

  if (fields.allowEvent) {
    const from = localDate(fields.windowStart);
    const to = localDate(fields.windowEnd);

    duration = Number(fields.duration);

    const minutes =
      (to.getTime() - from.getTime()) / 60_000;

    if (
      !Number.isInteger(duration) ||
      duration < 15 ||
      duration > 120
    ) {
      throw new Error(
        "Event duration must be a whole number from 15 to 120 minutes."
      );
    }

    if (
      from.getTime() <= Date.now() ||
      minutes < duration ||
      minutes > 1440
    ) {
      throw new Error(
        "Choose a future window of up to 24 hours that fits the event."
      );
    }

    start = from.toISOString();
    end = to.toISOString();
  }

  const allowedTools: ToolName[] = [];

  if (fields.allowSheet) {
    allowedTools.push("read_sheet", "analyse_tasks");
  }

  if (fields.allowEvent) {
    allowedTools.push("check_availability");
  }

  if (fields.allowDraft) {
    allowedTools.push("propose_draft");
  }

  if (fields.allowEvent) {
    allowedTools.push("propose_event");
  }

  return {
    body: {
      request_id: crypto.randomUUID(),
      request,
      confirmed: false,
      sheet_url: id === null
        ? null
        : `https://docs.google.com/spreadsheets/d/${id}/edit`,
      allow_draft: fields.allowDraft,
      allow_event: fields.allowEvent,
      timezone,
      ...(recipient !== null ? { recipient } : {}),
      ...(start !== null && end !== null && duration !== null
        ? {
            window_start: start,
            window_end: end,
            duration_minutes: duration,
          }
        : {}),
    },

    manifest: {
      allowed_tools: allowedTools,
      sheet_id: id,
      sheet_range: id === null ? null : SHEET_RANGE,
      recipient,
      calendar_id: fields.allowEvent ? "primary" : null,
      timezone,
      window_start: start,
      window_end: end,
      duration_minutes: duration,
    },
  };
}