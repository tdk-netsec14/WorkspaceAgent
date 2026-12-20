import ActionReview, {
  StatusBadge,
  type RunOperation,
} from "./ActionReview";
import { ManifestScope } from "./WorkflowForm";
import ExecutionTimeline from "./ExecutionTimeline";
import type { WorkflowDetail } from "../types";

interface Props {
  request: string;
  workflow: WorkflowDetail | null;
  error?: string;
  busy: boolean;
  runOperation: RunOperation;
  onRefresh: () => void;
  onOpenHistory: () => void;
  onNewRequest: () => void;
}

export default function AgentRun({
  request,
  workflow,
  error,
  busy,
  runOperation,
  onRefresh,
  onOpenHistory,
  onNewRequest,
}: Props) {
  const running = workflow?.status === "RUNNING";

  const pending = workflow?.actions.filter(
    action => action.status === "PENDING",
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
          <p className="notice" role="alert">{error}</p>
        ) : !workflow ? (
          <p role="status">Loading saved execution…</p>
        ) : (
          <>
            <details className="inline-manifest">
              <summary>Confirmed permissions</summary>

              <div className="inline-manifest-body">
                <ManifestScope manifest={workflow.manifest} />

                <p className="fine">
                  This is the saved workflow scope.
                  External writes require separate approval.
                </p>
              </div>
            </details>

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
                No AI summary was saved.
                Inspect the execution in History.
              </p>
            )}

            {workflow.actions.length > 0 && (
              <section
                className="detail-section inline-approvals"
                aria-labelledby="inline-approvals-heading"
              >
                <h4 id="inline-approvals-heading">
                  External actions ({workflow.actions.length})
                </h4>

                {pending > 0 && (
                  <p className="approval-reminder">
                    {pending} action(s) recorded as pending.
                    Review the exact payload before approving.
                    You can also manage these proposals in Approvals.
                  </p>
                )}

                <ul className="action-status-list inline-action-list">
                  {workflow.actions.map(action => (
                    <li
                      key={`${action.id}:${action.payload_hash}:${action.status}:${action.reconciled_at}:${workflow.status}`}
                    >
                      <ActionReview
                        action={action}
                        workflowStatus={workflow.status}
                        busy={busy}
                        runOperation={runOperation}
                      />
                    </li>
                  ))}
                </ul>
              </section>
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
            disabled={busy || !workflow || running || !!error}
            onClick={onNewRequest}
          >
            New request
          </button>
        </div>
      </div>
    </section>
  );
}