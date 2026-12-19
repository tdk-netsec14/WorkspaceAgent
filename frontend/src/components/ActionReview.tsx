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
      {status}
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
        return "An uncertain action of this kind must be reconciled or acknowledged first.";

      case "WORKFLOW_NOT_STALE":
        return "This workflow is not stale. Check its status again later.";

      case "CALENDAR_LOOKUP_FAILED":
        return "Calendar lookup failed. The outcome remains uncertain.";

      case "RECONNECT_REQUIRED":
      case "MISSING_GOOGLE_SCOPES":
        return "Google connection or permissions must be restored.";
    }
  }

  return errorMessage(error);
}

function formatInZone(
  value: string,
  timezone: string,
): string {
  try {
    return new Date(value).toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: timezone,
    });
  } catch {
    return value;
  }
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

  const label = action.kind === "GMAIL_DRAFT"
    ? "Gmail draft"
    : "Calendar event";

  const acknowledged =
    result.status === "UNKNOWN" && result.reconciled_at
      ? " (manually acknowledged; outcome unverified)"
      : "";

  return `${label} · ${result.id}: ${result.status}${acknowledged}.`;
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

  const draft = action.kind === "GMAIL_DRAFT";

  const writable =
    workflowStatus === "COMPLETED" ||
    workflowStatus === "PARTIAL";

  const unresolved =
    action.status === "UNKNOWN" &&
    action.reconciled_at === null;

  function decide(approve: boolean) {
    if (busy || action.status !== "PENDING") {
      return;
    }

    if (approve && (!reviewed || !writable)) {
      return;
    }

    if (
      !approve &&
      !window.confirm(
        "Reject this exact action without executing it?",
      )
    ) {
      return;
    }

    const operation = approve ? approveAction : rejectAction;

    void runOperation(async () =>
      actionResult(
        action,
        await operation(action.id, action.payload_hash),
      ),
    );
  }

  function reconcile() {
    if (busy || !unresolved || draft || !writable) {
      return;
    }

    void runOperation(async () =>
      actionResult(
        action,
        await reconcileCalendar(action.id, action.payload_hash),
      ),
    );
  }

  function acknowledge() {
    if (busy || !unresolved || !inspected) {
      return;
    }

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
      aria-label={
        draft ? "Gmail draft action" : "Calendar event action"
      }
    >
      <div className="detail-heading">
        <h5>{draft ? "Gmail draft" : "Calendar event"}</h5>

        <StatusBadge status={action.status} />
      </div>

      <dl className="scope-fields action-payload">
        {action.kind === "GMAIL_DRAFT" ? (
          <>
            <dt>Recipient</dt>
            <dd>{action.payload.recipient}</dd>

            <dt>Subject</dt>
            <dd>{action.payload.subject}</dd>

            <dt>Body</dt>
            <dd className="payload-body">
              {action.payload.body}
            </dd>
          </>
        ) : (
          <>
            <dt>Title</dt>
            <dd>{action.payload.title}</dd>

            <dt>Calendar</dt>
            <dd>{action.payload.calendar_id}</dd>

            <dt>Start</dt>
            <dd>
              <span>{action.payload.start}</span>

              <span className="metadata action-local-time">
                {formatInZone(
                  action.payload.start,
                  action.payload.timezone,
                )}
              </span>
            </dd>

            <dt>End</dt>
            <dd>
              <span>{action.payload.end}</span>

              <span className="metadata action-local-time">
                {formatInZone(
                  action.payload.end,
                  action.payload.timezone,
                )}
              </span>
            </dd>

            <dt>Timezone</dt>
            <dd>{action.payload.timezone}</dd>
          </>
        )}

        <dt>Action ID</dt>
        <dd>{action.id}</dd>

        <dt>Payload hash</dt>
        <dd className="payload-hash">
          {action.payload_hash}
        </dd>

        <dt>Approval deadline</dt>
        <dd>
          {new Date(action.expires_at).toLocaleString()}{" "}
          ({action.expires_at})
        </dd>

        {action.claimed_at && (
          <>
            <dt>Execution claimed</dt>
            <dd>{action.claimed_at}</dd>
          </>
        )}

        {action.provider_id && (
          <>
            <dt>Provider ID</dt>
            <dd>{action.provider_id}</dd>
          </>
        )}

        {action.reconciled_at && (
          <>
            <dt>Reconciled / acknowledged</dt>
            <dd>{action.reconciled_at}</dd>
          </>
        )}

        {action.error_code && (
          <>
            <dt>Reason</dt>
            <dd>{action.error_code}</dd>
          </>
        )}
      </dl>

      {action.status === "PENDING" && (
        <div className="action-decision">
          <p>
            {draft
              ? "Approval creates a Gmail draft only. It does not send email."
              : "Approval creates this event on your primary calendar if the slot remains valid."}
          </p>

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

            I reviewed this exact payload and authorize
            its execution.
          </label>

          <div className="controls">
            <button
              type="button"
              className="primary"
              disabled={busy || !writable || !reviewed}
              onClick={() => decide(true)}
            >
              Approve {draft ? "draft" : "event"}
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
            Google may already have created this resource.
            Do not retry the write.
          </p>

          {!draft && writable && (
            <button
              type="button"
              disabled={busy}
              onClick={reconcile}
            >
              Check Calendar for existing event
            </button>
          )}

          <p>
            Inspect the connected Google account for the
            exact {draft ? "draft" : "event"}.
            Acknowledgement records your inspection and
            allows future same-kind approvals; it does not
            prove success or retry the action.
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

            I manually inspected Google and understand
            the outcome may remain unknown.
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
          Manually acknowledged. Provider outcome
          remains unverified.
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
  if (workflow.status !== "RUNNING") {
    return null;
  }

  function recover() {
    if (
      busy ||
      !window.confirm(
        "Mark this workflow interrupted if it has become stale? This will not rerun it.",
      )
    ) {
      return;
    }

    void runOperation(async () => {
      const result = await recoverWorkflow(workflow.id);

      if (result.id !== workflow.id) {
        throw new ApiError(0, "INVALID_RESPONSE");
      }

      return `Workflow ${result.id}: ${result.status}.`;
    });
  }

  return (
    <div className="detail-section">
      <h4>Workflow recovery</h4>

      <p>
        After five minutes without progress, the server
        can mark a running workflow interrupted.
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