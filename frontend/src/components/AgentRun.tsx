import { StatusBadge } from "./ActionReview";
import type { WorkflowDetail } from "../types";
import ExecutionTimeline from "./ExecutionTimeline";

interface Props {
  request: string;
  workflow: WorkflowDetail | null;
  error?: string;
  busy: boolean;
  onRefresh: () => void;
  onOpenHistory: () => void;
  onNewRequest: () => void;
}

export default function AgentRun({
  request,
  workflow,
  error,
  busy,
  onRefresh,
  onOpenHistory,
  onNewRequest,
}: Props) {
  const running = workflow?.status === "RUNNING";

  const pending = workflow?.actions.filter(
    action => action.status === "PENDING"
  ).length ?? 0;

  return (
    <section
      className="agent-run"
      aria-labelledby="agent-run-heading"
    >
      <div className="detail-heading">
        <h2 id="agent-run-heading">Your request</h2>

        <button
          type="button"
          disabled={busy}
          onClick={onOpenHistory}
        >
          View History
        </button>
      </div>

      <div className="user-message">
        <p className="plain-text">{request}</p>
      </div>

      <div className="agent-message">
        <div className="detail-heading">
          <h3>WorkspaceAgent</h3>

          {workflow && (
            <StatusBadge status={workflow.status} />
          )}
        </div>

        {error ? (
          <p className="notice" role="alert">
            {error}
          </p>
        ) : !workflow ? (
          <p role="status">
            Loading saved execution…
          </p>
        ) : (
          <>
            <ExecutionTimeline
  key={workflow.id}
  workflow={workflow}
  showAudit={false}
/>

            {workflow.result?.stop_reason &&
              workflow.result.stop_reason !== "COMPLETED" && (
                <p className="notice">
                  Stop reason: {workflow.result.stop_reason}
                </p>
              )}

            {workflow.result?.message ? (
              <>
                <h4>AI summary (unverified)</h4>

                <p className="plain-text">
                  {workflow.result.message}
                </p>
              </>
            ) : !running && (
              <p>
                No AI summary was saved. Inspect the execution
                in History.
              </p>
            )}

            {workflow.actions.length > 0 && (
  <div className="detail-section">
    <h4>Current action statuses</h4>

    <ul className="action-status-list">
      {workflow.actions.map(action => (
        <li key={action.id}>
          <span>
            {action.kind === "GMAIL_DRAFT"
              ? "Gmail draft"
              : "Calendar event"}
          </span>

          <StatusBadge status={action.status} />
        </li>
      ))}
    </ul>
  </div>
)}

            {pending > 0 && (
              <p className="approval-reminder">
                {pending} action(s) recorded as pending.
                Review the exact payloads in Approvals
                or History.
              </p>
            )}
          </>
        )}

        <div className="controls">
          <button
            type="button"
            disabled={busy}
            onClick={onRefresh}
          >
            Refresh
          </button>

          <button
            type="button"
            className="primary"
            disabled={
              busy ||
              !workflow ||
              running ||
              !!error
            }
            onClick={onNewRequest}
          >
            New request
          </button>
        </div>
      </div>
    </section>
  );
}