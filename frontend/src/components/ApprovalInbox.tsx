import { useEffect, useRef, useState } from "react";
import ActionReview, {
  actionLabels,
  actionTitle,
  StatusBadge,
  type RunOperation,
} from "./ActionReview";
import PageFilters from "./PageFilters";
import {
  ApiError,
  errorMessage,
  listPendingActions,
} from "../api";
import type { ApprovalInboxItem } from "../types";
import { ProductIcon, type WorkspaceProduct } from "./WorkspaceIcons";
import { localTime, zonedTime } from "../presentation";

const PAGE_SIZE = 10;

const products: Record<ApprovalInboxItem["action"]["kind"], WorkspaceProduct> = {
  GMAIL_DRAFT: "gmail",
  CALENDAR_EVENT: "calendar",
  CALENDAR_RESCHEDULE: "calendar",
  SHEET_ADD_TASK: "sheets",
  SHEET_UPDATE_STATUS: "sheets",
};

function actionPreview(action: ApprovalInboxItem["action"]): string {
  switch (action.kind) {
    case "GMAIL_DRAFT":
      return `To: ${action.payload.recipient}`;
    case "CALENDAR_EVENT":
    case "CALENDAR_RESCHEDULE":
      return zonedTime(action.payload.start, action.payload.timezone);
    case "SHEET_ADD_TASK":
      return `Owner: ${action.payload.owner} · New task`;
    case "SHEET_UPDATE_STATUS":
      return `${action.payload.previous.status} → ${action.payload.new_status}`;
  }
}

const actionFilters = [
  { value: "all", label: "All types" },

  ...Object.entries(actionLabels).map(([value, label]) => ({
    value,
    label,
  })),
];

interface Props {
  refreshKey: string;
  busy: boolean;
  runOperation: RunOperation;
  onRefresh: () => void;
  onAuthFailure: (status: 401 | 403) => void;
}

type LoadResult =
  | {
      key: string;
      data: ApprovalInboxItem[];
      error?: never;
    }
  | {
      key: string;
      error: string;
      data?: never;
    };

export default function ApprovalInbox({
  refreshKey,
  busy,
  runOperation,
  onRefresh,
  onAuthFailure,
}: Props) {
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const [result, setResult] = useState<LoadResult | null>(null);
  const reviewRef = useRef<HTMLDivElement>(null);
  const reviewRequested = useRef(false);

  const [search, setSearch] = useState("");
  const [kind, setKind] = useState("all");

  const key = `${refreshKey}:${offset}`;
  const current = result?.key === key ? result : null;
  const items = current?.data ?? [];
  const query = search.trim().toLowerCase();

  const visibleItems = items.filter(({ action, workflow }) => {
    const title = actionTitle(action);

    return (
      (kind === "all" || action.kind === kind) &&
      [
        title,
        workflow.request,
        actionLabels[action.kind],
        actionPreview(action),
        workflow.id,
        action.id,
      ].some(value => value.toLowerCase().includes(query))
    );
  });

  const selectedItem = visibleItems.find(
    item => item.action.id === selected,
  );

  useEffect(() => {
    const controller = new AbortController();

    listPendingActions(PAGE_SIZE, offset, controller.signal)
      .then(data => {
        if (!controller.signal.aborted) {
          setResult({ key, data });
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

        setResult({ key, error: errorMessage(error) });
      });

    return () => controller.abort();
  }, [key, offset, onAuthFailure]);

  useEffect(() => {
    if (!selectedItem || !reviewRequested.current) return;
    reviewRequested.current = false;
    if (window.matchMedia("(max-width: 1100px)").matches) {
      reviewRef.current?.focus({ preventScroll: true });
      reviewRef.current?.scrollIntoView({ block: "start" });
    }
  }, [selectedItem]);

  function selectProposal(id: string) {
    if (busy) return;
    if (selected === id) {
      reviewRef.current?.focus({ preventScroll: true });
      reviewRef.current?.scrollIntoView({ block: "start" });
      return;
    }
    reviewRequested.current = true;
    setSelected(id);
  }

  function changePage(next: number) {
    setSelected(null);
    setOffset(next);
  }

  return (
    <div className="approval-inbox detail-section" role="region" aria-label="Approval inbox">
      <header className="management-heading">
        <p>Review each proposed change before WorkspaceAgent updates your Google Workspace.</p>
        <button type="button" disabled={busy} onClick={onRefresh}>Refresh inbox</button>
      </header>

      {!current ? (
        <div className="management-state" role="status">Loading pending approvals…</div>
      ) : current.error ? (
        <div className="management-state management-error" role="alert">
          <p>{current.error}</p>
          <button type="button" disabled={busy} onClick={onRefresh}>Try again</button>
        </div>
      ) : (
        <>
          <PageFilters
            searchLabel="Search proposals on this page"
            placeholder="Search proposals..."
            filterLabel="Proposal type"
            search={search}
            filter={kind}
            options={actionFilters}
            onSearch={value => { setSearch(value); setSelected(null); }}
            onFilter={value => { setKind(value); setSelected(null); }}
            shown={visibleItems.length}
            total={items.length}
            noun="proposals"
            busy={busy}
          />

          <div className="inbox-review-grid">
            <div className="inbox-list-panel">
              {items.length === 0 ? (
                <div className="management-state">
                  <h3>No pending proposals on this page.</h3>
                  <p>{offset === 0 ? "New action proposals will appear here for your review." : "Go to a previous page to check other proposals."}</p>
                </div>
              ) : visibleItems.length === 0 ? (
                <div className="management-state">
                  <h3>No proposals match your filters on this page.</h3>
                  <p>Clear the filters or try another page.</p>
                </div>
              ) : (
                <ul className="workflow-list proposal-list">
                  {visibleItems.map(({ action, workflow }) => (
                    <li key={action.id}>
                      <button
                        type="button"
                        className="workflow-row proposal-row"
                        aria-pressed={selected === action.id}
                        disabled={busy}
                        onClick={() => selectProposal(action.id)}
                      >
                        <span className="proposal-kind">
                          <ProductIcon product={products[action.kind]} size={22} />
                          <span>{actionLabels[action.kind]}</span>
                        </span>
                        <strong className="proposal-title">{actionTitle(action)}</strong>
                        <span className="proposal-preview">{actionPreview(action)}</span>
                        <span className="row-meta">
                          <span>Review by {localTime(action.expires_at)}</span>
                          <span className="proposal-review-label">
                            {selected === action.id ? "Reviewing" : "Review"}
                          </span>
                        </span>
                        {workflow.status !== "COMPLETED" && workflow.status !== "PARTIAL" && (
                          <span className="proposal-readiness">Workflow: <StatusBadge status={workflow.status} /></span>
                        )}
                      </button>
                    </li>
                  ))}
                </ul>
              )}

              <div className="pagination">
                <button type="button" disabled={offset === 0 || busy} onClick={() => changePage(offset - PAGE_SIZE)}>Previous</button>
                <span className="metadata">Page {offset / PAGE_SIZE + 1}</span>
                <button type="button" disabled={items.length < PAGE_SIZE || busy || offset >= 10_000}
                  onClick={() => changePage(offset + PAGE_SIZE)}>Next</button>
              </div>
              {items.length > 0 && <p className="metadata page-range">Proposals {offset + 1}–{offset + items.length} loaded</p>}
            </div>

            {selectedItem ? (
              <div ref={reviewRef} tabIndex={-1} className="inbox-review-panel">
                <div className="detail-heading">
                  <h4>Review selected proposal</h4>
                  <button type="button" disabled={busy} onClick={() => setSelected(null)}>Close review</button>
                </div>
                <ActionReview
                  key={`${selectedItem.action.id}:${selectedItem.action.payload_hash}:${selectedItem.action.status}:${selectedItem.workflow.status}:${selectedItem.action.reconciled_at}`}
                  action={selectedItem.action}
                  workflowStatus={selectedItem.workflow.status}
                  busy={busy}
                  runOperation={runOperation}
                />
                <details className="technical-details proposal-context">
                  <summary>Related request</summary>
                  <p className="plain-text">{selectedItem.workflow.request}</p>
                  <dl className="audit-facts">
                    <dt>Workflow ID</dt><dd>{selectedItem.workflow.id}</dd>
                    <dt>Request ID</dt><dd>{selectedItem.workflow.request_id}</dd>
                  </dl>
                </details>
              </div>
            ) : visibleItems.length > 0 && (
              <div className="management-state review-placeholder">
                <h3>Review a proposal</h3>
                <p>Select a proposal to inspect its exact changes before approving or rejecting it.</p>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
