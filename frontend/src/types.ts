export type WorkflowStatus =
  | "RUNNING"
  | "COMPLETED"
  | "PARTIAL"
  | "FAILED"
  | "INTERRUPTED";

export type ActionStatus =
  | "PENDING"
  | "EXECUTING"
  | "SUCCEEDED"
  | "REJECTED"
  | "EXPIRED"
  | "FAILED"
  | "STALE"
  | "UNKNOWN";

export type ToolName =
  | "read_sheet"
  | "analyse_tasks"
  | "check_availability"
  | "propose_draft"
  | "propose_event"
  | "propose_add_task"
  | "propose_update_task_status"
  | "list_events"
  | "propose_reschedule_event";

export interface WorkflowRequest {
  request_id: string;
  request: string;
  confirmed: boolean;
  sheet_url: string | null;
  allow_draft: boolean;
  allow_event: boolean;
  allow_add_task?: boolean;
  allow_update_task_status?: boolean;
  allow_list_events?: boolean;
  allow_reschedule_event?: boolean;
  calendar_list_start?: string;
  calendar_list_end?: string;
  recipient?: string;
  timezone: string;
  window_start?: string;
  window_end?: string;
  duration_minutes?: number;
}

export interface ActionManifest {
  allowed_tools: ToolName[];
  sheet_id: string | null;
  sheet_range: string | null;
  recipient: string | null;
  calendar_id: string | null;
  timezone: string;
  window_start: string | null;
  window_end: string | null;
  duration_minutes: number | null;
  calendar_list_start?: string | null;
  calendar_list_end?: string | null;
}

export interface Analysis {
  total: number;
  completed: number;
  overdue: number;
  completion_percent: number;
  overdue_tasks: {
    task: string;
    owner: string;
    due_date: string;
  }[];
}

export interface Slot {
  start: string;
  end: string;
}
export interface ListedCalendarEvent {
  event_id: string;
  title: string;
  start: string;
  end: string;
  all_day: boolean;
  status: "confirmed" | "tentative";
  reschedulable: boolean;
}

export interface CalendarListing {
  events: ListedCalendarEvent[];
  truncated: boolean;
}
export interface ExecutionStep {
  tool: ToolName | "unknown";
  status: "OK" | "BLOCKED" | "FAILED" | "PENDING";
  reason_code: string | null;
  latency_ms: number;
}

// An interrupted workflow can have missing result fields.
export interface WorkflowResult {
  message?: string | null;
  analysis?: Analysis | null;
  availability?: { slot: Slot | null } | null;
  calendar_listing?: CalendarListing | null;
  steps?: ExecutionStep[];
  action_ids?: string[];
  model_calls?: number;
  stop_reason?: string | null;
}

interface ActionFields {
  id: string;
  workflow_id: string;
  payload_hash: string;
  status: ActionStatus;
  expires_at: string;
  claimed_at: string | null;
  provider_id: string | null;
  error_code: string | null;
  reconciled_at: string | null;
  created_at: string;
  updated_at: string;
}

export type TaskStatus =
  | "Pending"
  | "In progress"
  | "Completed";

export interface TaskSnapshot {
  task: string;
  owner: string;
  due_date: string;
  status: TaskStatus;
}

export type ActionView = ActionFields & (
  | {
      kind: "GMAIL_DRAFT";
      payload: {
        recipient: string;
        subject: string;
        body: string;
      };
    }
  | {
      kind: "CALENDAR_EVENT";
      payload: Slot & {
        title: string;
        calendar_id: "primary";
        timezone: string;
      };
    }
  | {
      kind: "SHEET_ADD_TASK";
      payload: TaskSnapshot & {
        sheet_id: string;
        status: "Pending";
      };
    }
  | {
      kind: "SHEET_UPDATE_STATUS";
      payload: {
        sheet_id: string;
        row_number: number;
        previous: TaskSnapshot;
        new_status: TaskStatus;
      };
    }
  | {
      kind: "CALENDAR_RESCHEDULE";
      payload: Slot & {
        event_id: string;
        etag: string;
        title: string;
        calendar_id: "primary";
        timezone: string;
        old_start: string;
        old_end: string;
      };
    }
);

export interface AuditEvent {
  id: number;
  event: string;
  action_id: string | null;
  tool_name: string | null;
  reason_code: string | null;
  latency_ms: number | null;
  details: { status?: string };
  created_at: string;
}

export interface WorkflowSummary {
  id: string;
  request_id: string;
  request: string;
  status: WorkflowStatus;
  created_at: string;
  updated_at: string;
}

export interface WorkflowDetail extends WorkflowSummary {
  manifest: ActionManifest;
  result: WorkflowResult | null;
  actions: ActionView[];
  audit_events: AuditEvent[];
  audit_events_truncated: boolean;
}

export interface ApprovalInboxItem {
  action: ActionView;
  workflow: WorkflowSummary;
}