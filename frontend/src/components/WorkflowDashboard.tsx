import { useEffect, useState } from "react";
import WorkflowForm, { ManifestScope } from "./WorkflowForm";
import {
  ApiError,
  errorMessage,
  getWorkflow,
  listWorkflows,
} from "../api";

import type {
  ActionStatus,
  WorkflowDetail,
  WorkflowStatus,
  WorkflowSummary,
} from "../types";

const PAGE_SIZE = 20;

type LoadResult<T> =
  | { key: string; data: T; error?: never }
  | { key: string; error: string; data?: never };

function dateLabel(value: string) {
  return new Date(value).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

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

function WorkflowDetailPanel({
  workflow,
}: {
  workflow: WorkflowDetail;
}) {
  const analysis = workflow.result?.analysis;

  return (
    <article className="workflow-details">
      <div className="detail-heading">
        <h3>Workflow details</h3>
        <StatusBadge status={workflow.status} />
      </div>

      <p className="detail-request">{workflow.request}</p>

      <p className="metadata">
        Updated {dateLabel(workflow.updated_at)}
      </p>

      <p className="metadata">
        Request ID: {workflow.request_id}
        </p>

      {workflow.result?.stop_reason &&
        workflow.result.stop_reason !== "COMPLETED" && (
          <p className="notice">
            Stop reason: {workflow.result.stop_reason}
          </p>
        )}

      {analysis && (
        <div className="metrics" aria-label="Task statistics">
          <div>
            <span>Total tasks</span>
            <strong>{analysis.total}</strong>
          </div>

          <div>
            <span>Completed</span>
            <strong>{analysis.completed}</strong>
          </div>

          <div>
            <span>Overdue</span>
            <strong>{analysis.overdue}</strong>
          </div>

          <div>
            <span>Completion</span>
            <strong>{analysis.completion_percent}%</strong>
          </div>
        </div>
      )}

        <div className="detail-section">
     <h4>Confirmed permissions</h4>

     <ManifestScope manifest={workflow.manifest} />
    </div>

      <div className="detail-section">
        <h4>External actions ({workflow.actions.length})</h4>

        {workflow.actions.length === 0 ? (
          <p>No actions proposed.</p>
        ) : (
          <ul className="action-list">
            {workflow.actions.map(action => (
              <li key={action.id}>
                <div>
                  <strong>
                    {action.kind === "GMAIL_DRAFT"
                      ? "Gmail draft"
                      : "Calendar event"}
                  </strong>

                  <p>
                    {action.kind === "GMAIL_DRAFT"
                      ? action.payload.subject
                      : action.payload.title}
                  </p>
                </div>

                <StatusBadge status={action.status} />
              </li>
            ))}
          </ul>
        )}
      </div>

      {workflow.result?.message && (
        <div className="detail-section">
          <h4>AI summary (unverified)</h4>

          <p className="plain-text">
            {workflow.result.message}
          </p>
        </div>
      )}

      <p className="metadata">
        {workflow.result?.model_calls ?? 0} model calls ·{" "}
        {workflow.audit_events.length}
        {workflow.audit_events_truncated ? "+" : ""} audit events
      </p>
    </article>
  );
}

interface Props {
  onAuthFailure: (status: 401 | 403) => void;
}

export default function WorkflowDashboard({
  onAuthFailure,
}: Props) {
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);

  const [selection, setSelection] =
    useState<string | null>(null);

  const [history, setHistory] =
    useState<LoadResult<WorkflowSummary[]> | null>(null);

  const [detail, setDetail] =
    useState<LoadResult<WorkflowDetail> | null>(null);

  const historyKey = `${offset}:${revision}`;

  const currentHistory =
    history?.key === historyKey ? history : null;

  const rows = currentHistory?.data ?? [];

  const selectedId =
    rows.find(row => row.id === selection)?.id ??
    rows[0]?.id;

  const detailKey =
    `${historyKey}:${selectedId ?? ""}`;

  const currentDetail =
    detail?.key === detailKey ? detail : null;

  useEffect(() => {
    const controller = new AbortController();

    listWorkflows(PAGE_SIZE, offset, controller.signal)
      .then(data => {
        if (!controller.signal.aborted) {
          setHistory({
            key: historyKey,
            data,
          });
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;

        if (error instanceof ApiError &&
          (error.status === 401 || error.status === 403)) {
          onAuthFailure(error.status);
          return;
        }

        setHistory({
          key: historyKey,
          error: errorMessage(error),
        });
      });

    return () => controller.abort();

  }, [offset, historyKey, onAuthFailure]);

  useEffect(() => {
    if (!selectedId) return;

    const controller = new AbortController();

    getWorkflow(selectedId, controller.signal)
      .then(data => {
        if (!controller.signal.aborted) {
          setDetail(
            data.id === selectedId
              ? { key: detailKey, data }
              : {
                  key: detailKey,
                  error: "Unexpected workflow response.",
                },
          );
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;

        if (error instanceof ApiError &&
          (error.status === 401 || error.status === 403)) {
          onAuthFailure(error.status);
          return;
        }

        setDetail({
          key: detailKey,
          error: errorMessage(error),
        });
      });

    return () => controller.abort();

  }, [selectedId, detailKey, onAuthFailure]);

  function refresh() {
    setRevision(value => value + 1);
  }

    function refreshLatest() {
  setOffset(0);
  refresh();
}

    function handleCreated(workflow: WorkflowDetail) {
  setSelection(workflow.id);
  setDetail(null);
  refreshLatest();
    }

  return (
        <>
    <WorkflowForm
      onCreated={handleCreated}
      onRefreshHistory={refreshLatest}
      onAuthFailure={onAuthFailure}
    />

    <section
      className="dashboard"
      aria-labelledby="dashboard-heading"
    >
      <div className="dashboard-heading">
        <div>
          <h2 id="dashboard-heading">
            Workflow dashboard
          </h2>

          <p>Review saved workflows and their recorded outcomes.</p>
        </div>

        <button
          type="button"
          onClick={refresh}
          disabled={!currentHistory}
        >
          Refresh
        </button>
      </div>

      {!currentHistory ? (
        <p role="status">Loading workflows…</p>
      ) : currentHistory.error ? (
        <p className="notice" role="alert">
          {currentHistory.error}
        </p>
      ) : (
        <div className="dashboard-grid">

          <nav
            className="workflow-history"
            aria-label="Workflow history"
          >
            <h3>Workflow history</h3>

            {rows.length === 0 ? (
              <p>No workflows on this page.</p>
            ) : (
              <ul className="workflow-list">
                {rows.map(row => (
                  <li key={row.id}>
                    <button
                      type="button"
                      className="workflow-row"
                      aria-pressed={selectedId === row.id}
                      onClick={() => {
                        setDetail(null);
                        setSelection(row.id);

                        if (selectedId === row.id) {
                          refresh();
                        }
                      }}
                    >
                      <span className="request-preview">
                        {row.request}
                      </span>

                      <span className="row-meta">
                        <span>{dateLabel(row.created_at)}</span>
                        <StatusBadge status={row.status} />
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}

            <div className="pagination">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() =>
                  setOffset(value => value - PAGE_SIZE)
                }
              >
                Previous
              </button>

              <button
                type="button"
                disabled={rows.length < PAGE_SIZE}
                onClick={() =>
                  setOffset(value => value + PAGE_SIZE)
                }
              >
                Next
              </button>
            </div>
          </nav>

          {selectedId ? (
            !currentDetail ? (
              <p role="status">
                Loading workflow details…
              </p>
            ) : currentDetail.error ? (
              <p className="notice" role="alert">
                {currentDetail.error}
              </p>
            ) : (
              currentDetail.data && (
                <WorkflowDetailPanel
                  workflow={currentDetail.data}
                />
              )
            )
          ) : (
            <p>Select a workflow to view details.</p>
          )}

        </div>
      )}
        </section>
  </>
);
}