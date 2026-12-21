import type {
  ActionManifest, ActionView, Analysis, AuditEvent, ExecutionStep,
  Slot, WorkflowDetail, WorkflowRequest, WorkflowResult, WorkflowSummary, ApprovalInboxItem, CalendarListing,
} from "./types";

export interface Account {
  authenticated: true;
  email: string;
  connected: boolean;
  granted_scopes: string[];
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string) {
    super(code);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

const object = (v: unknown): v is Record<string, unknown> =>
  typeof v === "object" && v !== null && !Array.isArray(v);

const text = (v: unknown): v is string =>
  typeof v === "string";

const nullableText = (v: unknown) =>
  v === null || text(v);

const count = (v: unknown): v is number =>
  typeof v === "number" && Number.isSafeInteger(v) && v >= 0;

const dateTime = (v: unknown): v is string =>
  text(v) && Number.isFinite(Date.parse(v));

const uuid = (v: unknown): v is string =>
  text(v) && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(v);

const oneOf = (v: unknown, values: readonly string[]) =>
  text(v) && values.includes(v);

const tools = [
  "read_sheet",
  "analyse_tasks",
  "check_availability",
  "propose_draft",
  "propose_event",
  "propose_add_task",
  "propose_update_task_status",
  "list_events",
  "propose_reschedule_event",
];

function isAccount(v: unknown): v is Account {
  return object(v) && v.authenticated === true && text(v.email) &&
    v.email.length > 0 && typeof v.connected === "boolean" &&
    Array.isArray(v.granted_scopes) && v.granted_scopes.every(text);
}

function isSummary(v: unknown): v is WorkflowSummary {
  return object(v) && uuid(v.id) && uuid(v.request_id) &&
    text(v.request) &&
    oneOf(v.status, [
      "RUNNING", "COMPLETED", "PARTIAL", "FAILED", "INTERRUPTED",
    ]) &&
    dateTime(v.created_at) && dateTime(v.updated_at);
}

function isManifest(v: unknown): v is ActionManifest {
  return object(v) && Array.isArray(v.allowed_tools) &&
    v.allowed_tools.every(tool => oneOf(tool, tools)) &&
    nullableText(v.sheet_id) && nullableText(v.sheet_range) &&
    nullableText(v.recipient) &&
    (v.calendar_id === null || v.calendar_id === "primary") &&
    text(v.timezone) &&
    (v.window_start === null || dateTime(v.window_start)) &&
    (v.window_end === null || dateTime(v.window_end)) &&
    (v.duration_minutes === null || count(v.duration_minutes)) &&
(v.allowed_tools.includes("list_events")
  ? dateTime(v.calendar_list_start) &&
    dateTime(v.calendar_list_end)
  : v.calendar_list_start == null &&
    v.calendar_list_end == null);
}

function isSlot(v: unknown): v is Slot {
  return object(v) && dateTime(v.start) && dateTime(v.end);
}

function isAnalysis(v: unknown): v is Analysis {
  return object(v) && count(v.total) &&
    count(v.completed) && count(v.overdue) &&
    typeof v.completion_percent === "number" &&
    v.completion_percent >= 0 && v.completion_percent <= 100 &&
    Array.isArray(v.overdue_tasks) && v.overdue_tasks.every(row =>
      object(row) && text(row.task) &&
      text(row.owner) && text(row.due_date)
    );
}

function isStep(v: unknown): v is ExecutionStep {
  return object(v) &&
    oneOf(v.tool, [...tools, "unknown"]) &&
    oneOf(v.status, ["OK", "PENDING", "BLOCKED", "FAILED"]) &&
    nullableText(v.reason_code) && count(v.latency_ms);
}
function isCalendarListing(
  v: unknown,
): v is CalendarListing {
  if (
    !object(v) ||
    typeof v.truncated !== "boolean" ||
    !Array.isArray(v.events) ||
    v.events.length > 25
  ) return false;

  const ids = new Set<string>();

  return v.events.every(event => {
    if (
      !object(event) ||
      !text(event.event_id) ||
      !/^[A-Za-z0-9_-]{1,1024}$/.test(event.event_id) ||
      ids.has(event.event_id) ||
      !text(event.title) ||
      !event.title.trim() ||
      event.title.length > 120 ||
      !oneOf(event.status, ["confirmed", "tentative"]) ||
      typeof event.all_day !== "boolean" ||
      typeof event.reschedulable !== "boolean" ||
      !text(event.start) ||
      !text(event.end)
    ) return false;

    ids.add(event.event_id);

    if (event.all_day) {
      return (
        !event.reschedulable &&
        isDateOnly(event.start) &&
        isDateOnly(event.end) &&
        event.start < event.end
      );
    }

    return (
      dateTime(event.start) &&
      dateTime(event.end) &&
      /(?:Z|[+-]\d{2}:\d{2})$/.test(event.start) &&
      /(?:Z|[+-]\d{2}:\d{2})$/.test(event.end) &&
      Date.parse(event.start) < Date.parse(event.end) &&
      (!event.reschedulable || event.status === "confirmed")
    );
  });
}

function isResult(v: unknown): v is WorkflowResult {
  return object(v) &&
    (v.message === undefined || nullableText(v.message)) &&
    (v.analysis == null || isAnalysis(v.analysis)) &&
    (v.calendar_listing == null ||
  isCalendarListing(v.calendar_listing)) &&
    (v.availability == null || (
      object(v.availability) &&
      (v.availability.slot === null || isSlot(v.availability.slot))
    )) &&
    (v.steps === undefined || (
      Array.isArray(v.steps) && v.steps.every(isStep)
    )) &&
    (v.action_ids === undefined || (
      Array.isArray(v.action_ids) && v.action_ids.every(uuid)
    )) &&
    (v.model_calls === undefined || count(v.model_calls)) &&
    (v.stop_reason === undefined || nullableText(v.stop_reason));
}
const taskStatuses = [
  "Pending",
  "In progress",
  "Completed",
];

function isDateOnly(value: unknown): boolean {
  if (
    !text(value) ||
    !/^\d{4}-\d{2}-\d{2}$/.test(value)
  ) return false;

  const date = new Date(value + "T00:00:00Z");

  return Number.isFinite(date.getTime()) &&
    date.toISOString().slice(0, 10) === value;
}

function isTaskFields(
  p: Record<string, unknown>,
): boolean {
  return (
    text(p.task) &&
    p.task.trim().length > 0 &&
    p.task.length <= 200 &&
    text(p.owner) &&
    p.owner.trim().length > 0 &&
    p.owner.length <= 100 &&
    isDateOnly(p.due_date) &&
    oneOf(p.status, taskStatuses)
  );
}

function isSheetId(value: unknown): boolean {
  return text(value) &&
    /^[A-Za-z0-9_-]{1,128}$/.test(value);
}
function isAction(v: unknown): v is ActionView {
  if (
    !object(v) ||
    !uuid(v.id) ||
    !uuid(v.workflow_id) ||
    !text(v.payload_hash) ||
    !/^[0-9a-f]{64}$/.test(v.payload_hash) ||
    !oneOf(v.status, [
      "PENDING",
      "EXECUTING",
      "SUCCEEDED",
      "REJECTED",
      "EXPIRED",
      "FAILED",
      "STALE",
      "UNKNOWN",
    ]) ||
    !dateTime(v.expires_at) ||
    !dateTime(v.created_at) ||
    !dateTime(v.updated_at) ||
    !(v.claimed_at === null || dateTime(v.claimed_at)) ||
    !(v.reconciled_at === null || dateTime(v.reconciled_at)) ||
    !nullableText(v.provider_id) ||
    !nullableText(v.error_code) ||
    !object(v.payload)
  ) {
    return false;
  }

  const p = v.payload;

  if (v.kind === "GMAIL_DRAFT") {
    return text(p.recipient) &&
      text(p.subject) &&
      text(p.body);
  }

  if (v.kind === "CALENDAR_EVENT") {
    return text(p.title) &&
      p.calendar_id === "primary" &&
      text(p.timezone) &&
      dateTime(p.start) &&
      dateTime(p.end);
  }

  if (v.kind === "SHEET_ADD_TASK") {
    return isSheetId(p.sheet_id) &&
      isTaskFields(p) &&
      p.status === "Pending";
  }

  if (v.kind === "SHEET_UPDATE_STATUS") {
    return isSheetId(p.sheet_id) &&
      count(p.row_number) &&
      p.row_number >= 2 &&
      p.row_number <= 51 &&
      object(p.previous) &&
      isTaskFields(p.previous) &&
      oneOf(p.new_status, taskStatuses) &&
      p.previous.status !== p.new_status;
  }

  if (v.kind === "CALENDAR_RESCHEDULE") {
    if (
      p.calendar_id !== "primary" ||
      !text(p.title) ||
      !p.title.trim() ||
      p.title.length > 120 ||
      !text(p.timezone) ||
      !p.timezone.trim() ||
      !text(p.event_id) ||
      !/^[A-Za-z0-9_-]{1,1024}$/.test(p.event_id) ||
      !text(p.etag) ||
      !/^"[\x21\x23-\x7E]+"$/.test(p.etag) ||
      p.etag.length > 256 ||
      !dateTime(p.old_start) ||
      !dateTime(p.old_end) ||
      !dateTime(p.start) ||
      !dateTime(p.end)
    ) {
      return false;
    }

    const oldDuration =
      Date.parse(p.old_end) - Date.parse(p.old_start);

    const newDuration =
      Date.parse(p.end) - Date.parse(p.start);

    return (
      oldDuration >= 15 * 60_000 &&
      oldDuration <= 120 * 60_000 &&
      oldDuration % 60_000 === 0 &&
      newDuration === oldDuration &&
      Date.parse(p.start) !== Date.parse(p.old_start)
    );
  }

  return false;
}

function isAudit(v: unknown): v is AuditEvent {
  return object(v) && count(v.id) && text(v.event) &&
    (v.action_id === null || uuid(v.action_id)) &&
    nullableText(v.tool_name) &&
    nullableText(v.reason_code) &&
    (v.latency_ms === null || count(v.latency_ms)) &&
    dateTime(v.created_at) && object(v.details) &&
    (v.details.status === undefined || text(v.details.status));
}

function isApprovalInboxItem(
  v: unknown,
): v is ApprovalInboxItem {
  return object(v) &&
    isAction(v.action) &&
    isSummary(v.workflow) &&
    v.action.status === "PENDING" &&
    v.action.workflow_id === v.workflow.id;
}

function isDetail(v: unknown): v is WorkflowDetail {
  return object(v) &&
    isManifest(v.manifest) &&
    (v.result === null || isResult(v.result)) &&
    (!v.result?.calendar_listing ||
  v.manifest.allowed_tools.includes("list_events")) &&
    Array.isArray(v.actions) && v.actions.every(isAction) &&
    Array.isArray(v.audit_events) && v.audit_events.every(isAudit) &&
    typeof v.audit_events_truncated === "boolean" &&
    isSummary(v);
}

function validated<T>(
  data: unknown,
  check: (v: unknown) => v is T,
): T {
  if (!check(data)) {
    throw new ApiError(0, "INVALID_RESPONSE");
  }

  return data;
}

function csrfToken(): string {
  const token = document.cookie.split(";")
    .map(item => item.trim())
    .find(item => item.startsWith("workspaceagent_csrf="))
    ?.split("=")[1];

  if (!token || !/^[A-Za-z0-9_-]{43}$/.test(token)) {
    throw new ApiError(403, "CSRF_REQUIRED");
  }

  return token;
}

interface RequestOptions {
  body?: object;
  signal?: AbortSignal;
  timeoutMs?: number;
}

async function request(
  path: string,
  options: RequestOptions = {},
): Promise<unknown> {
  const timeout = AbortSignal.timeout(
    options.timeoutMs ?? 10_000,
  );

  const signal = options.signal
    ? AbortSignal.any([options.signal, timeout])
    : timeout;

  const post = options.body !== undefined;

  const headers = post ? {
    "Content-Type": "application/json",
    "X-CSRF-Token": csrfToken(),
  } : undefined;

  try {
    const response = await fetch(path, {
      method: post ? "POST" : "GET",
      headers,
      body: post ? JSON.stringify(options.body) : undefined,
      credentials: "same-origin",
      mode: "same-origin",
      cache: "no-store",
      redirect: "error",
      signal,
    });

    const data: unknown = await response.json().catch(() => null);

    if (signal.aborted) {
      throw new ApiError(
        0,
        timeout.aborted ? "REQUEST_TIMEOUT" : "REQUEST_CANCELLED",
      );
    }

    if (!response.ok) {
      const code = object(data) && text(data.detail) &&
        /^[A-Z][A-Z0-9_]{0,63}$/.test(data.detail)
        ? data.detail
        : "REQUEST_FAILED";

      throw new ApiError(response.status, code);
    }

    return data;

  } catch (error) {
    if (error instanceof ApiError) throw error;

    throw new ApiError(
      0,
      timeout.aborted ? "REQUEST_TIMEOUT" :
        signal.aborted ? "REQUEST_CANCELLED" :
          "NETWORK_ERROR",
    );
  }
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) {
      return "Your session expired. Sign in again.";
    }

    if (error.status === 403) {
      return "Security validation failed. Refresh the page.";
    }

    if (error.status === 404) {
      return "This record is no longer available.";
    }

    if (error.status === 429) {
      return "Too many requests. Wait briefly before continuing.";
    }

    if (error.code === "REQUEST_TIMEOUT") {
      return "Request timed out. Refresh history before retrying any operation.";
    }

    if (error.code === "INVALID_RESPONSE") {
      return "The server returned an unexpected response.";
    }
  }

  return "Could not complete the request. Refresh history to check the current state.";
}

export async function checkService(
  path: string,
  expected: string,
) {
  try {
    const data = await request(path);
    return object(data) && data.status === expected;
  } catch {
    return false;
  }
}

export async function getAccount(): Promise<Account | null> {
  try {
    return validated(await request("/api/me"), isAccount);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      return null;
    }

    throw error;
  }
}

export async function disconnect():
  Promise<"done" | "expired" | "forbidden"> {
  try {
    const data = await request("/api/disconnect", { body: {} });

    if (!object(data) || data.disconnected !== true) {
      throw new ApiError(0, "INVALID_RESPONSE");
    }

    return "done";

  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      return "expired";
    }

    if (error instanceof ApiError && error.status === 403) {
      return "forbidden";
    }

    throw error;
  }
}

export async function listWorkflows(
  limit = 20,
  offset = 0,
  signal?: AbortSignal,
) {
  const data = await request(
    `/api/workflows?limit=${limit}&offset=${offset}`,
    { signal },
  );

  if (!Array.isArray(data) || !data.every(isSummary)) {
    throw new ApiError(0, "INVALID_RESPONSE");
  }

  return data as WorkflowSummary[];
}

export async function listPendingActions(
  limit = 10,
  offset = 0,
  signal?: AbortSignal,
): Promise<ApprovalInboxItem[]> {
  const data = await request(
    `/api/actions/pending?limit=${limit}&offset=${offset}`,
    { signal },
  );

  if (!Array.isArray(data) || !data.every(isApprovalInboxItem)) {
    throw new ApiError(0, "INVALID_RESPONSE");
  }

  return data;
}

export async function getWorkflow(
  id: string,
  signal?: AbortSignal,
) {
  return validated(
    await request(
      `/api/workflows/${encodeURIComponent(id)}`,
      { signal },
    ),
    isDetail,
  );
}

export async function createWorkflow(body: WorkflowRequest) {
  return validated(
    await request("/api/workflows?background=true", {
      body,
      timeoutMs: 10_000,
    }),
    isDetail,
  );
}

export async function recoverWorkflow(id: string) {
  return validated(
    await request(
      `/api/workflows/${encodeURIComponent(id)}/recover`,
      { body: {} },
    ),
    isDetail,
  );
}

async function actionRequest(
  id: string,
  operation: string,
  body: object,
) {
  return validated(
    await request(
      `/api/actions/${encodeURIComponent(id)}/${operation}`,
      { body, timeoutMs: 45_000 },
    ),
    isAction,
  );
}

export const approveAction = (
  id: string,
  payloadHash: string,
) => actionRequest(id, "approve", {
  payload_hash: payloadHash,
});

export const rejectAction = (
  id: string,
  payloadHash: string,
) => actionRequest(id, "reject", {
  payload_hash: payloadHash,
});

export const reconcileCalendar = (
  id: string,
  payloadHash: string,
) => actionRequest(id, "reconcile-calendar", {
  payload_hash: payloadHash,
});

export function acknowledgeUnknown(
  id: string,
  payloadHash: string,
  inspected: boolean,
) {
  if (!inspected) {
    throw new ApiError(422, "INSPECTION_REQUIRED");
  }

  return actionRequest(id, "acknowledge-unknown", {
    payload_hash: payloadHash,
    inspected,
  });
}

export async function recoverActions(): Promise<number> {
  const data = await request("/api/actions/recover", {
    body: {},
  });

  if (!object(data) || !count(data.recovered)) {
    throw new ApiError(0, "INVALID_RESPONSE");
  }

  return data.recovered;
}

