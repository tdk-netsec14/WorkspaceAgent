import { StatusBadge } from "./ActionReview";
import type { WorkflowDetail } from "../types";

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
            {running && (
              <p role="status">
                Agent is working. Saved results update
                automatically.
              </p>
            )}

            <p className="metadata">
              Recorded tool steps:{" "}
              {workflow.result?.steps?.length ?? 0}
            </p>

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