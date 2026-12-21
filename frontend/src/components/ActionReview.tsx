import { useState } from "react";

import {
  acknowledgeUnknown,
  ApiError,
  approveAction,
  errorMessage,
  reconcileCalendar,
  recoverWorkflow,
  rejectAction,
} from "../api";

import type {
  ActionStatus,
  ActionView,
  WorkflowDetail,
  WorkflowStatus,
} from "../types";

import { ProductIcon } from "./WorkspaceIcons";
import { calendarDate, localTime, spreadsheetLink, statusLabels, zonedTime } from "../presentation";
import "../conversation.css";

export type RunOperation = (
  operation: () => Promise<string>,
) => Promise<void>;

export function StatusBadge({
  status,
}: {
  status: WorkflowStatus | ActionStatus;
}) {
  return (
    <span className={`status-badge status-${status.toLowerCase()}`}>
      {statusLabels[status]}
    </span>
  );
}

export function operationError(error: unknown): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case "ACTION_NOT_PENDING":
      case "ACTION_STATE_CHANGED":
      case "ACTION_NOT_UNRESOLVED":
        return "The saved action state changed. Review the refreshed record.";

      case "PAYLOAD_MISMATCH":
        return "The payload no longer matches. Review the server record before deciding.";

      case "WORKFLOW_NOT_READY":
        return "This workflow is not eligible for external execution.";

      case "ACTION_IN_PROGRESS":
        return "Another action is executing. Inspect its state before continuing.";

      case "UNRESOLVED_ACTION":
        return "An uncertain action in this operation group must be reconciled or acknowledged first.";

      case "WORKFLOW_NOT_STALE":
        return "This workflow is not stale. Check its status again later.";

      case "ACTION_NOT_CALENDAR":
        return "Automatic reconciliation is only supported for newly created calendar events.";

      case "CALENDAR_LOOKUP_FAILED":
        return "Calendar lookup failed. The outcome remains uncertain.";

      case "RECONNECT_REQUIRED":
      case "MISSING_GOOGLE_SCOPES":
        return "Google connection or permissions must be restored.";
    }
  }

  return errorMessage(error);
}

export const actionLabels: Record<ActionView["kind"], string> = {
  GMAIL_DRAFT: "Gmail draft",
  CALENDAR_EVENT: "Calendar event",
  SHEET_ADD_TASK: "Add spreadsheet task",
  SHEET_UPDATE_STATUS: "Update spreadsheet task",
  CALENDAR_RESCHEDULE: "Reschedule calendar event",
};

const approvalText: Record<
  ActionView["kind"],
  {
    button: string;
    notice: string;
    inspect: string;
  }
> = {
  GMAIL_DRAFT: {
    button: "Approve draft",
    notice: "Approval creates a Gmail draft only. It does not send email.",
    inspect: "the exact draft in Gmail",
  },

  CALENDAR_EVENT: {
    button: "Approve event",
    notice: "Approval creates this event on your primary calendar if the slot remains valid.",
    inspect: "the exact event in Calendar",
  },

  SHEET_ADD_TASK: {
    button: "Approve task addition",
    notice: "Approval adds this task to the next safe empty row on the Tasks tab, if the backend checks still pass.",
    inspect: "the Tasks tab for the exact task, owner, due date and status",
  },

  SHEET_UPDATE_STATUS: {
    button: "Approve status update",
    notice: "Approval changes only the status cell of the reviewed task if the previous row still matches.",
    inspect: "the reviewed spreadsheet row and its current status",
  },

  CALENDAR_RESCHEDULE: {
    button: "Approve reschedule",
    notice: "Approval changes the timing of the existing event if its version and the new slot still pass backend checks.",
    inspect: "the original event in Calendar and both its old and proposed times",
  },
};

export function actionTitle(action: ActionView): string {
  switch (action.kind) {
    case "GMAIL_DRAFT":
      return action.payload.subject;

    case "SHEET_ADD_TASK":
      return action.payload.task;

    case "SHEET_UPDATE_STATUS":
      return action.payload.previous.task;

    case "CALENDAR_EVENT":
    case "CALENDAR_RESCHEDULE":
      return action.payload.title;
  }
}

function ActionTime({ value, timezone }: { value: string; timezone: string }) {
  return <time dateTime={value}>{zonedTime(value, timezone)}</time>;
}

function ActionPayload({ action }: { action: ActionView }) {
  switch (action.kind) {
    case "GMAIL_DRAFT": {
      const p = action.payload;
      return (
        <>
          <dt>Recipient</dt><dd>{p.recipient}</dd>
          <dt>Subject</dt><dd>{p.subject}</dd>
          <dt>Body</dt><dd className="payload-body action-email-body">{p.body}</dd>
        </>
      );
    }
    case "CALENDAR_EVENT": {
      const p = action.payload;
      return (
        <>
          <dt>Title</dt><dd>{p.title}</dd>
          <dt>Calendar</dt><dd>Primary calendar</dd>
          <dt>Start</dt><dd><ActionTime value={p.start} timezone={p.timezone} /></dd>
          <dt>End</dt><dd><ActionTime value={p.end} timezone={p.timezone} /></dd>
          <dt>Timezone</dt><dd>{p.timezone}</dd>
        </>
      );
    }
    case "SHEET_ADD_TASK": {
      const p = action.payload;
      return (
        <>
          <dt>Spreadsheet</dt><dd><a href={spreadsheetLink(p.sheet_id)} target="_blank" rel="noopener noreferrer">Open selected spreadsheet</a></dd>
          <dt>Target</dt><dd>Tasks tab — next safe empty row (A:D)</dd>
          <dt>Task</dt><dd>{p.task}</dd>
          <dt>Owner</dt><dd>{p.owner}</dd>
          <dt>Due date</dt><dd>{calendarDate(p.due_date)}</dd>
          <dt>Initial status</dt><dd>{p.status}</dd>
        </>
      );
    }
    case "SHEET_UPDATE_STATUS": {
      const p = action.payload;
      return (
        <>
          <dt>Spreadsheet</dt><dd><a href={spreadsheetLink(p.sheet_id)} target="_blank" rel="noopener noreferrer">Open selected spreadsheet</a></dd>
          <dt>Target cell</dt><dd>Tasks!C{p.row_number}</dd>
          <dt>Task</dt><dd>{p.previous.task}</dd>
          <dt>Owner</dt><dd>{p.previous.owner}</dd>
          <dt>Due date</dt><dd>{calendarDate(p.previous.due_date)}</dd>
          <dt>Current status (at proposal)</dt><dd className="action-before">{p.previous.status}</dd>
          <dt>Proposed status</dt><dd className="action-after"><strong>{p.new_status}</strong></dd>
        </>
      );
    }
    case "CALENDAR_RESCHEDULE": {
      const p = action.payload;
      const minutes = (Date.parse(p.end) - Date.parse(p.start)) / 60_000;
      return (
        <>
          <dt>Title</dt><dd>{p.title}</dd>
          <dt>Calendar</dt><dd>Primary calendar</dd>
          <dt>Original start</dt><dd className="action-before"><ActionTime value={p.old_start} timezone={p.timezone} /></dd>
          <dt>Original end</dt><dd className="action-before"><ActionTime value={p.old_end} timezone={p.timezone} /></dd>
          <dt>Proposed start</dt><dd className="action-after"><ActionTime value={p.start} timezone={p.timezone} /></dd>
          <dt>Proposed end</dt><dd className="action-after"><ActionTime value={p.end} timezone={p.timezone} /></dd>
          <dt>Duration</dt><dd>{minutes} minutes (unchanged)</dd>
          <dt>Timezone</dt><dd>{p.timezone}</dd>
          <dt>Meeting identity</dt><dd>Check the original time and exact event record below.</dd>
        </>
      );
    }
  }
}

function ActionRecord({ action }: { action: ActionView }) {
  return (
    <details className="technical-details">
      <summary>Action record</summary>
      <dl className="audit-facts">
        <dt>Action ID</dt><dd>{action.id}</dd>
        <dt>Payload hash</dt><dd className="payload-hash">{action.payload_hash}</dd>
        <dt>Approval deadline (original)</dt><dd>{action.expires_at}</dd>
        {action.claimed_at && <><dt>Execution claimed</dt><dd>{action.claimed_at}</dd></>}
        {action.provider_id && <><dt>Provider ID</dt><dd>{action.provider_id}</dd></>}
        {action.reconciled_at && <><dt>Reconciled / acknowledged</dt><dd>{action.reconciled_at}</dd></>}
        {action.error_code && <><dt>Reason</dt><dd>{action.error_code}</dd></>}
        {(action.kind === "SHEET_ADD_TASK" || action.kind === "SHEET_UPDATE_STATUS") && (
          <><dt>Spreadsheet ID</dt><dd>{action.payload.sheet_id}</dd></>
        )}
        {action.kind === "CALENDAR_EVENT" && (
          <><dt>Start (original)</dt><dd>{action.payload.start}</dd><dt>End (original)</dt><dd>{action.payload.end}</dd></>
        )}
        {action.kind === "CALENDAR_RESCHEDULE" && (
          <>
            <dt>Event ID</dt><dd>{action.payload.event_id}</dd>
            <dt>Event version (ETag)</dt><dd>{action.payload.etag}</dd>
            <dt>Original start</dt><dd>{action.payload.old_start}</dd>
            <dt>Original end</dt><dd>{action.payload.old_end}</dd>
            <dt>Proposed start</dt><dd>{action.payload.start}</dd>
            <dt>Proposed end</dt><dd>{action.payload.end}</dd>
          </>
        )}
      </dl>
    </details>
  );
}

function actionResult(
  action: ActionView,
  result: ActionView,
): string {
  if (
    result.id !== action.id ||
    result.workflow_id !== action.workflow_id ||
    result.payload_hash !== action.payload_hash ||
    result.kind !== action.kind
  ) {
    throw new ApiError(0, "INVALID_RESPONSE");
  }

  const label = actionLabels[action.kind];

  const acknowledged =
    result.status === "UNKNOWN" && result.reconciled_at
      ? " (manually acknowledged; outcome unverified)"
      : "";

  return `${label}: ${statusLabels[result.status]}${acknowledged}.`;
}

interface ActionProps {
  action: ActionView;
  workflowStatus: WorkflowStatus;
  busy: boolean;
  runOperation: RunOperation;
}

export default function ActionReview({
  action,
  workflowStatus,
  busy,
  runOperation,
}: ActionProps) {
  const [reviewed, setReviewed] = useState(false);
  const [inspected, setInspected] = useState(false);

  const label = actionLabels[action.kind];
  const copy = approvalText[action.kind];

  const canReconcile = action.kind === "CALENDAR_EVENT";

  const writable =
    workflowStatus === "COMPLETED" ||
    workflowStatus === "PARTIAL";

  const unresolved =
    action.status === "UNKNOWN" &&
    action.reconciled_at === null;

  function decide(approve: boolean) {
    if (busy || action.status !== "PENDING") return;

    if (approve && (!reviewed || !writable)) return;

    if (
      !approve &&
      !window.confirm(
        "Reject this exact action without executing it?",
      )
    ) return;

    const operation = approve
      ? approveAction
      : rejectAction;

    void runOperation(async () =>
      actionResult(
        action,
        await operation(action.id, action.payload_hash),
      ),
    );
  }

  function reconcile() {
    if (
      busy ||
      !unresolved ||
      !canReconcile ||
      !writable
    ) return;

    void runOperation(async () =>
      actionResult(
        action,
        await reconcileCalendar(
          action.id,
          action.payload_hash,
        ),
      ),
    );
  }

  function acknowledge() {
    if (busy || !unresolved || !inspected) return;

    void runOperation(async () =>
      actionResult(
        action,
        await acknowledgeUnknown(
          action.id,
          action.payload_hash,
          inspected,
        ),
      ),
    );
  }

  return (
    <article
      className="action-review"
      aria-label={label + " action"}
    >
      <div className="detail-heading action-card-heading">
        <div className="action-card-title">
          <ProductIcon product={action.kind === "GMAIL_DRAFT" ? "gmail" :
            action.kind === "CALENDAR_EVENT" || action.kind === "CALENDAR_RESCHEDULE" ? "calendar" : "sheets"} />
          <div>
            <h5>{label}</h5>
            {action.status === "PENDING" && <p className="fine">Review by {localTime(action.expires_at)}</p>}
          </div>
        </div>
        <StatusBadge status={action.status} />
      </div>

      <dl className="scope-fields action-payload">
        <ActionPayload action={action} />
      </dl>
      {(action.status === "FAILED" || action.status === "STALE") && (
        <p className="notice">This action did not complete normally. Inspect the saved record before taking another action.</p>
      )}
      <ActionRecord action={action} />

      {action.status === "PENDING" && (
        <div className="action-decision">
          <p>{copy.notice}</p>

          <p className="fine">
            The backend checks the approval deadline,
            permissions and current action state.
          </p>

          {!writable && (
            <p className="notice">
              This workflow is not ready for approval.
              You can reject the proposal.
            </p>
          )}

          <label className="check-field">
            <input
              type="checkbox"
              checked={reviewed}
              disabled={busy || !writable}
              onChange={event =>
                setReviewed(event.target.checked)
              }
            />

            I reviewed this exact payload and authorize its execution.
          </label>

          <div className="controls">
            <button
              type="button"
              className="primary"
              disabled={busy || !writable || !reviewed}
              onClick={() => decide(true)}
            >
              {copy.button}
            </button>

            <button
              type="button"
              className="reject-button"
              disabled={busy}
              onClick={() => decide(false)}
            >
              Reject
            </button>
          </div>
        </div>
      )}

      {action.status === "EXECUTING" && (
        <p className="notice">
          Execution is claimed. Refresh to check its state.
          If stale, use Recover stale executions.
        </p>
      )}

      {unresolved && (
        <div className="action-decision">
          <p className="notice">
            Google may already have applied this change.
            Do not retry the write.
          </p>

          {canReconcile && writable && (
            <button
              type="button"
              disabled={busy}
              onClick={reconcile}
            >
              Check Calendar for existing event
            </button>
          )}

          <p>
            Inspect {copy.inspect} in the connected Google account.
            Acknowledgement records your inspection and removes
            this action as a blocker for future related approvals.
            It does not prove success or retry the action.
          </p>

          <label className="check-field">
            <input
              type="checkbox"
              checked={inspected}
              disabled={busy}
              onChange={event =>
                setInspected(event.target.checked)
              }
            />

            I manually inspected Google and understand the outcome may remain unknown.
          </label>

          <button
            type="button"
            disabled={busy || !inspected}
            onClick={acknowledge}
          >
            Acknowledge inspection
          </button>
        </div>
      )}

      {action.status === "UNKNOWN" && action.reconciled_at && (
        <p className="notice">
          Manually acknowledged. Provider outcome remains unverified.
        </p>
      )}
    </article>
  );
}

export function WorkflowRecovery({
  workflow,
  busy,
  runOperation,
}: {
  workflow: WorkflowDetail;
  busy: boolean;
  runOperation: RunOperation;
}) {
  if (workflow.status !== "RUNNING") return null;

  function recover() {
    if (
      busy ||
      !window.confirm(
        "Mark this workflow interrupted if it has become stale? This will not rerun it.",
      )
    ) return;

    void runOperation(async () => {
      const result = await recoverWorkflow(workflow.id);

      if (result.id !== workflow.id) {
        throw new ApiError(0, "INVALID_RESPONSE");
      }

      return `Request: ${statusLabels[result.status]}.`;
    });
  }

  return (
    <div className="detail-section">
      <h4>Workflow recovery</h4>

      <p>
        After five minutes without progress, the server can
        mark a running workflow interrupted.
        It will not execute it again.
      </p>

      <button
        type="button"
        disabled={busy}
        onClick={recover}
      >
        Recover stale workflow
      </button>
    </div>
  );
}