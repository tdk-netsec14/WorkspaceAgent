import PageFilters from "./PageFilters";
import AgentRun from "./AgentRun";
import { useEffect, useImperativeHandle, useRef, useState, type Ref } from "react";
import ApprovalInbox from "./ApprovalInbox";
import ActionReview, {
  operationError,
  StatusBadge,
  WorkflowRecovery,
  type RunOperation,
} from "./ActionReview";
import type { WorkspacePage } from "./WorkspaceShell";
import WorkflowForm, {
  ManifestScope,
  type WorkflowFormHandle,
} from "./WorkflowForm";
import AutomationLibrary from "./AutomationLibrary";
import type { AutomationTemplate } from "../automationTemplates";
import ExecutionTimeline from "./ExecutionTimeline";
import { localTime, stopMessage } from "../presentation";
import {
  ApiError,
  errorMessage,
  getWorkflow,
  listWorkflows,
  listPendingActions,
  recoverActions,
} from "../api";

import type {
  WorkflowDetail,
  WorkflowSummary,
} from "../types";

const PAGE_SIZE = 20;
const POLL_INTERVAL_MS = 1500;
const BADGE_REFRESH_MS = 30_000;
const BADGE_LIMIT = 50;

const workflowFilters = [
  { value: "all", label: "All statuses" },
  { value: "RUNNING", label: "Running" },
  { value: "COMPLETED", label: "Completed" },
  { value: "PARTIAL", label: "Partial" },
  { value: "FAILED", label: "Failed" },
  { value: "INTERRUPTED", label: "Interrupted" },
];

type LoadResult<T> =
  | { key: string; data: T; error?: never }
  | { key: string; error: string; data?: never };

function historyGroup(value: string): "Today" | "Yesterday" | "Earlier" {
  const date = new Date(value);
  const today = new Date();
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  if (date.toDateString() === today.toDateString()) return "Today";
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
  return "Earlier";
}

function WorkflowDetailPanel({
  workflow,
  busy,
  runOperation,
}: {
  workflow: WorkflowDetail;
  busy: boolean;
  runOperation: RunOperation;
}) {

  return (
    <article className="workflow-details">
      <div className="detail-heading">
        <h3>Workflow details</h3>
        <StatusBadge status={workflow.status} />
      </div>

      <p className="metadata">Original request</p>
      <p className="detail-request">{workflow.request}</p>

      <p className="metadata">
        Updated {localTime(workflow.updated_at)}
      </p>

      {stopMessage(workflow.result?.stop_reason) && (
        <p className="notice">{stopMessage(workflow.result?.stop_reason)}</p>
      )}

      {workflow.result?.message && (
        <div className="detail-section">
          <h4>AI summary (unverified)</h4>

          <p className="plain-text">
            {workflow.result.message}
          </p>
        </div>
      )}

      <details className="inline-manifest">
        <summary>Confirmed permissions</summary>
        <div className="inline-manifest-body">
          <ManifestScope manifest={workflow.manifest} />
        </div>
      </details>

      <div className="detail-section">
        <h4>External actions ({workflow.actions.length})</h4>

        {workflow.actions.length === 0 ? (
          <p>No actions proposed.</p>
        ) : (
          <div className="action-reviews">
            {workflow.actions.map(action => (
              <ActionReview
                key={`${action.id}:${action.payload_hash}:${action.status}:${action.reconciled_at}:${workflow.status}`}
                action={action}
                workflowStatus={workflow.status}
                busy={busy}
                runOperation={runOperation}
              />
            ))}
          </div>
        )}
      </div>

      <WorkflowRecovery
        workflow={workflow}
        busy={busy}
        runOperation={runOperation}
      />

      <ExecutionTimeline key={workflow.id} workflow={workflow} />

    </article>
  );
}

export interface WorkflowDashboardHandle {
  startNewRequest: () => void;
}

interface Props {
  dashboardRef: Ref<WorkflowDashboardHandle>;
  onPendingCountChange: (count: number | null) => void;
  page: WorkspacePage;
  onOpenHistory: () => void;
  onOpenWorkspace: () => void;
  onAuthFailure: (status: 401 | 403) => void;
}

export default function WorkflowDashboard({
  dashboardRef,
  onPendingCountChange,
  page,
  onOpenHistory,
  onOpenWorkspace,
  onAuthFailure,
}: Props) {
  const formRef = useRef<WorkflowFormHandle>(null);
const [templateNotice, setTemplateNotice] = useState("");
  const [workspaceRun, setWorkspaceRun] =
  useState<{ id: string; request: string; finished: boolean } | null>(null);
  const [requestNotice, setRequestNotice] = useState("");

  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);

  const [selection, setSelection] =
    useState<string | null>(null);

  const [expandedHistoryId, setExpandedHistoryId] = useState<string | null>(null);
  const [historySearch, setHistorySearch] = useState("");
  const [historyStatus, setHistoryStatus] = useState("all");

  const [history, setHistory] =
    useState<LoadResult<WorkflowSummary[]> | null>(null);

  const [detail, setDetail] =
    useState<LoadResult<WorkflowDetail> | null>(null);

  const [operationBusy, setOperationBusy] =
    useState(false);

  const [operationNotice, setOperationNotice] =
    useState<{ message: string; error: boolean } | null>(null);

  const operationInFlight = useRef(false);

  const historyKey = `${offset}:${revision}`;

  const currentHistory =
    history?.key === historyKey ? history : null;

  const rows = currentHistory?.data ?? [];

  const selectedId =
  rows.find(row => row.id === selection)?.id ??
  rows[0]?.id;

  const historyQuery = historySearch.trim().toLowerCase();

const visibleRows = rows.filter(row =>
  (historyStatus === "all" || row.status === historyStatus) &&
  [row.request, row.id, row.request_id].some(
    value => value.toLowerCase().includes(historyQuery),
  ),
);

const groupedRows = (["Today", "Yesterday", "Earlier"] as const)
  .map(label => ({ label, rows: visibleRows.filter(row => historyGroup(row.created_at) === label) }))
  .filter(group => group.rows.length > 0);

const activeId = page === "history"
  ? selectedId
  : workspaceRun?.id ?? selectedId;

const detailKey = `${historyKey}:${activeId ?? ""}`;

const currentDetail =
  detail?.key === detailKey ? detail : null;

const workspaceDetail =
  activeId === workspaceRun?.id ? currentDetail : null;

const historyDetail =
  activeId === selectedId ? currentDetail : null;

  const inboxRefreshKey = [
  revision,
  activeId,
  currentDetail?.data?.status,
  currentDetail?.data?.actions
    .map(action => `${action.id}:${action.status}`)
    .join(","),
].join(":");

  useEffect(() => {
    let controller: AbortController | undefined;

    async function loadPendingCount() {
      controller?.abort();
      const current = new AbortController();
      controller = current;

      try {
        const proposals = await listPendingActions(BADGE_LIMIT, 0, current.signal);
        if (!current.signal.aborted) {
          onPendingCountChange(proposals.length);
        }
      } catch (error) {
        if (current.signal.aborted) return;
        onPendingCountChange(null);
        if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
          onAuthFailure(error.status);
        }
      }
    }

    function refreshVisibleCount() {
      if (document.visibilityState === "visible") void loadPendingCount();
    }

    onPendingCountChange(null);
    void loadPendingCount();
    const timer = window.setInterval(refreshVisibleCount, BADGE_REFRESH_MS);
    document.addEventListener("visibilitychange", refreshVisibleCount);

    return () => {
      controller?.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refreshVisibleCount);
    };
  }, [inboxRefreshKey, onPendingCountChange, onAuthFailure]);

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

        if (
          error instanceof ApiError &&
          (error.status === 401 || error.status === 403)
        ) {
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
  if (!activeId) return;
  const workflowId = activeId;
    const controller = new AbortController();
    let timer: number | undefined;

    async function load() {
      try {
        const data = await getWorkflow(
          workflowId,
          controller.signal,
        );

        if (controller.signal.aborted) return;

        if (
          data.id !== workflowId ||
          data.actions.some(
            action => action.workflow_id !== workflowId,
          )
        ) {
          setDetail({
            key: detailKey,
            error: "Unexpected workflow response.",
          });
          setWorkspaceRun(previous => previous?.id === workflowId
            ? { ...previous, finished: false }
            : previous);
          return;
        }

        setDetail({
          key: detailKey,
          data,
        });
        setWorkspaceRun(previous => {
          const finished = data.status !== "RUNNING";
          return previous?.id === workflowId && previous.finished !== finished
            ? { ...previous, finished }
            : previous;
        });

        setHistory(previous =>
          previous?.key === historyKey && previous.data
            ? {
                key: historyKey,
                data: previous.data.map(row =>
                  row.id === data.id
                    ? {
                        ...row,
                        status: data.status,
                        updated_at: data.updated_at,
                      }
                    : row,
                ),
              }
            : previous,
        );

        if (data.status === "RUNNING") {
          timer = window.setTimeout(load, POLL_INTERVAL_MS);
        }
      } catch (error: unknown) {
        if (controller.signal.aborted) return;

        if (
          error instanceof ApiError &&
          (error.status === 401 || error.status === 403)
        ) {
          onAuthFailure(error.status);
          return;
        }

        setDetail({
          key: detailKey,
          error:
            errorMessage(error) +
            " Live updates paused. Use Refresh to resume.",
        });
        setWorkspaceRun(previous => previous?.id === workflowId
          ? { ...previous, finished: false }
          : previous);
      }
    }

    void load();

    return () => {
      controller.abort();

      if (timer !== undefined) {
        window.clearTimeout(timer);
      }
    };
  }, [activeId, detailKey, historyKey, onAuthFailure]);

  function refresh() {
    setRevision(value => value + 1);
  }

  const runOperation: RunOperation = async operation => {
    if (operationInFlight.current) return;

    operationInFlight.current = true;
    setOperationBusy(true);
    setOperationNotice(null);

    try {
      const message = await operation();

      setOperationNotice({
        message,
        error: false,
      });

    } catch (error) {
      if (
        error instanceof ApiError &&
        (error.status === 401 || error.status === 403)
      ) {
        onAuthFailure(error.status);
        return;
      }

      setOperationNotice({
        message:
          operationError(error) +
          " Check saved history before taking another action.",
        error: true,
      });

    } finally {
      operationInFlight.current = false;
      setOperationBusy(false);
      refresh();
    }
  };

  function recoverExecutions() {
    if (
      operationInFlight.current ||
      !window.confirm(
        "Mark execution claims at least five minutes old in your account UNKNOWN? This does not retry any writes.",
      )
    ) {
      return;
    }

    void runOperation(async () => {
      const count = await recoverActions();

      return `${count} stale execution claim(s) marked UNKNOWN. Inspect their saved outcomes.`;
    });
  }

  function refreshLatest() {
    setOffset(0);
    refresh();
  }

  function handleTemplate(template: AutomationTemplate) {
  if (workspaceRun !== null || operationInFlight.current) {
    return;
  }

  const result = formRef.current?.loadTemplate(template);

  if (result === "loaded") {
    setTemplateNotice("");
    onOpenWorkspace();
  } else if (result === "blocked") {
    setTemplateNotice(
      "The template was not loaded because a reviewed or submitted request was open. Finish or edit that request in Workspace, then try again.",
    );
  } else {
    setTemplateNotice("");
  }
}

   function handleCreated(workflow: WorkflowDetail) {
    setTemplateNotice("");
    setRequestNotice("");
  setWorkspaceRun({
    id: workflow.id,
    request: workflow.request,
    finished: false,
  });

  setSelection(workflow.id);
  setExpandedHistoryId(null);
  setDetail(null);
  refreshLatest();
}

  function startNewRequest() {
    onOpenWorkspace();

    if (operationInFlight.current) {
      setRequestNotice("An action is being saved. Wait for its recorded outcome before starting another request.");
      return;
    }
    if (workspaceRun && !workspaceRun.finished) {
      setRequestNotice("Your current request is still open. Wait for it to finish or refresh its saved status.");
      return;
    }

    // Only close a verified finished run. The mounted form retains any draft,
    // reviewed manifest or uncertain submission when no saved run is open.
    setWorkspaceRun(null);
    setTemplateNotice("");
    setRequestNotice("");
  }

  useImperativeHandle(dashboardRef, () => ({ startNewRequest }));

  return (
    <>
      <div hidden={page !== "workspace"}>
        {requestNotice && (
          <p className="notice shell-request-notice" role="status">{requestNotice}</p>
        )}
  <div hidden={workspaceRun !== null}>
    <WorkflowForm
  formRef={formRef}
  onCreated={handleCreated}
  onRefreshHistory={refreshLatest}
  onAuthFailure={onAuthFailure}
/>
  </div>

  {workspaceRun && (
    <AgentRun
      request={workspaceRun.request}
      workflow={workspaceDetail?.data ?? null}
      error={workspaceDetail?.error}
      busy={operationBusy}
      runOperation={runOperation}
      onRefresh={refresh}
     onOpenHistory={() => {
  setSelection(workspaceRun.id);
  setExpandedHistoryId(workspaceRun.id);
  setHistorySearch("");
  setHistoryStatus("all");
  refreshLatest();
  onOpenHistory();
}}
      onNewRequest={startNewRequest}
    />
  )}
</div>

<div hidden={page !== "automations"}>
  <AutomationLibrary
    blockedReason={
      workspaceRun !== null
        ? "A workspace run is open. Finish it and select New request in Workspace before using another template."
        : operationBusy
          ? "An action request is in progress. Wait for its saved outcome."
          : null
    }
    notice={templateNotice}
    onSelect={handleTemplate}
    onOpenWorkspace={onOpenWorkspace}
  />
</div>

      {operationBusy && (
        <p className="management-operation" role="status">Processing action request…</p>
      )}

      {operationNotice && page !== "integrations" && page !== "automations" && (
        <div
          className={
            operationNotice.error
              ? "notice operation-notice"
              : "operation-notice"
          }
          role={operationNotice.error ? "alert" : "status"}
        >
          <span>{operationNotice.message}</span>
          <button type="button" className="notice-dismiss" onClick={() => setOperationNotice(null)}>Dismiss</button>
        </div>
      )}

      <section
        className="dashboard approvals-page"
        hidden={page !== "approvals"}
        aria-label="Pending approvals"
      >
        <ApprovalInbox
          refreshKey={inboxRefreshKey}
          busy={operationBusy}
          runOperation={runOperation}
          onRefresh={refresh}
          onAuthFailure={onAuthFailure}
        />
      </section>

      <section className="dashboard history-page" hidden={page !== "history"} aria-label="Workflow history">
        <header className="management-heading">
          <p>Review your saved requests and their recorded outcomes.</p>
          <div className="dashboard-controls">
            <button type="button" onClick={refresh} disabled={operationBusy}>Refresh</button>
            <details className="history-recovery">
              <summary>Recovery</summary>
              <div className="recovery-content">
                <p className="fine">Mark stale execution claims as uncertain. This does not retry external writes.</p>
                <button type="button" onClick={recoverExecutions} disabled={operationBusy}>Recover stale executions</button>
              </div>
            </details>
          </div>
        </header>

        {!currentHistory ? (
          <div className="management-state" role="status">Loading workflows…</div>
        ) : currentHistory.error ? (
          <div className="management-state management-error" role="alert">
            <p>{currentHistory.error}</p>
            <button type="button" disabled={operationBusy} onClick={refresh}>Try again</button>
          </div>
        ) : (
          <div className="history-content">
            <PageFilters
              searchLabel="Search workflows on this page"
              placeholder="Search requests..."
              filterLabel="Workflow status"
              search={historySearch}
              filter={historyStatus}
              options={workflowFilters}
              onSearch={value => { setHistorySearch(value); setExpandedHistoryId(null); }}
              onFilter={value => { setHistoryStatus(value); setExpandedHistoryId(null); }}
              shown={visibleRows.length}
              total={rows.length}
              noun="workflows"
              busy={operationBusy}
            />

            {rows.length === 0 ? (
              <div className="management-state">
                <h3>No workflows on this page.</h3>
                <p>{offset === 0 ? "Your saved requests will appear here." : "Go to a previous page to see other requests."}</p>
              </div>
            ) : visibleRows.length === 0 ? (
              <div className="management-state">
                <h3>No workflows match your filters on this page.</h3>
                <p>Clear the filters or try another page.</p>
              </div>
            ) : (
              <div className="workflow-history history-groups">
                {groupedRows.map(group => (
                  <section key={group.label} className="history-group" aria-label={group.label}>
                    <h3>{group.label}</h3>
                    <ul className="workflow-list">
                      {group.rows.map(row => {
                        const expanded = expandedHistoryId === row.id && selectedId === row.id;
                        return (
                          <li className="history-entry" key={row.id}>
                            <button
                              type="button"
                              className="workflow-row history-row"
                              aria-expanded={expanded}
                              aria-controls={expanded ? `history-detail-${row.id}` : undefined}
                              disabled={operationBusy}
                              onClick={() => {
                                if (expanded) {
                                  setExpandedHistoryId(null);
                                  return;
                                }
                                setDetail(null);
                                setSelection(row.id);
                                setExpandedHistoryId(row.id);
                                if (selectedId === row.id) refresh();
                              }}
                            >
                              <span className="history-row-text">
                                <span className="request-preview">{row.request}</span>
                                <span className="metadata">{localTime(row.created_at)}</span>
                              </span>
                              <StatusBadge status={row.status} />
                              <span className="history-view-label">{expanded ? "Hide details" : "View details"}</span>
                            </button>
                            {expanded && (
                              <div id={`history-detail-${row.id}`} className="history-expanded">
                                {!historyDetail ? (
                                  <p role="status">Loading workflow details…</p>
                                ) : historyDetail.error ? (
                                  <p className="notice" role="alert">{historyDetail.error}</p>
                                ) : historyDetail.data && (
                                  <WorkflowDetailPanel workflow={historyDetail.data} busy={operationBusy} runOperation={runOperation} />
                                )}
                              </div>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  </section>
                ))}
              </div>
            )}
            <div className="pagination">
              <button type="button" disabled={offset === 0 || operationBusy}
                onClick={() => { setExpandedHistoryId(null); setOffset(value => value - PAGE_SIZE); }}>Previous</button>
              <span className="metadata">Page {offset / PAGE_SIZE + 1}</span>
              <button type="button" disabled={rows.length < PAGE_SIZE || operationBusy || offset >= 10_000}
                onClick={() => { setExpandedHistoryId(null); setOffset(value => value + PAGE_SIZE); }}>Next</button>
            </div>
            {rows.length > 0 && <p className="metadata page-range">Requests {offset + 1}–{offset + rows.length} loaded</p>}
          </div>
        )}
      </section>
    </>
  );
}
