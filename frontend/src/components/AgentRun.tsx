import ActionReview, {
  StatusBadge,
  type RunOperation,
} from "./ActionReview";
import { ManifestScope } from "./WorkflowForm";
import ExecutionTimeline from "./ExecutionTimeline";
import type { WorkflowDetail } from "../types";
import { BrandMark } from "./WorkspaceIcons";
import { localTime, stopMessage } from "../presentation";
import "../conversation.css";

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
      className="agent-run conversation-run"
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
        {workflow && <time dateTime={workflow.created_at} className="fine">{localTime(workflow.created_at)}</time>}
      </div>

      <div className="agent-message">
        <div className="detail-heading">
          <div className="assistant-identity">
            <BrandMark size={32} />
            <h3>WorkspaceAgent</h3>
          </div>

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
            {running && (
              <p className="conversation-progress" role="status">
                <span className="progress-dot" aria-hidden="true" />
                Working on your request…
              </p>
            )}
            {stopMessage(workflow.result?.stop_reason) && (
              <p className="notice">{stopMessage(workflow.result?.stop_reason)}</p>
            )}
            {workflow.result?.message ? (
              <div className="assistant-summary">
                <p className="fine">AI summary · verify against the saved results</p>
                <p className="plain-text">{workflow.result.message}</p>
              </div>
            ) : !running && (
              <p>No AI summary was saved. Check the saved results and History.</p>
            )}

            <ExecutionTimeline key={workflow.id} workflow={workflow} showAudit={false} />

            <details className="inline-manifest">
              <summary>Confirmed permissions</summary>
              <div className="inline-manifest-body">
                <ManifestScope manifest={workflow.manifest} requestId={workflow.request_id} />
                <p className="fine">External changes require separate approval.</p>
              </div>
            </details>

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
                    {pending} {pending === 1 ? "action awaits" : "actions await"} your approval.
                    Review each proposed change before deciding.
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