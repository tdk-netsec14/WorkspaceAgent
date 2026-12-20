import { useEffect, useState } from "react";
import ActionReview, {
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

const PAGE_SIZE = 10;

const actionFilters = [
  { value: "all", label: "All types" },
  { value: "GMAIL_DRAFT", label: "Gmail draft" },
  { value: "CALENDAR_EVENT", label: "Calendar event" },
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

  const [search, setSearch] = useState("");
  const [kind, setKind] = useState("all");

  const key = `${refreshKey}:${offset}`;
  const current = result?.key === key ? result : null;
  const items = current?.data ?? [];
  const query = search.trim().toLowerCase();

  const visibleItems = items.filter(({ action, workflow }) => {
    const title = action.kind === "GMAIL_DRAFT"
      ? action.payload.subject
      : action.payload.title;

    return (
      (kind === "all" || action.kind === kind) &&
      [
        title,
        workflow.request,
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

  function changePage(next: number) {
    setSelected(null);
    setOffset(next);
  }

  return (
    <div
      className="approval-inbox detail-section"
      role="region"
      aria-labelledby="approval-inbox-heading"
    >
      <div className="detail-heading">
        <h3 id="approval-inbox-heading">Approval inbox</h3>

        <button
          type="button"
          disabled={busy}
          onClick={onRefresh}
        >
          Refresh inbox
        </button>
      </div>

      <p className="metadata">
        Unexpired pending proposals across your workflows,
        ordered by deadline.
      </p>

      {!current ? (
        <p role="status">Loading pending approvals…</p>
      ) : current.error ? (
        <p role="alert" className="notice">
          {current.error}
        </p>
      ) : (
        <div className="inbox-review-grid">
          <div className="inbox-list-panel">
            <PageFilters
              searchLabel="Search proposals on this page"
              placeholder="Subject, title, request or ID"
              filterLabel="Proposal type"
              search={search}
              filter={kind}
              options={actionFilters}
              onSearch={setSearch}
              onFilter={setKind}
              shown={visibleItems.length}
              total={items.length}
              noun="proposals"
              busy={busy}
            />

            <p className="metadata">
              {items.length === 0
                ? "No pending proposals on this page."
                : `Showing ${offset + 1}–${offset + items.length} pending proposals.`}
            </p>

            {items.length > 0 && visibleItems.length === 0 && (
              <p className="metadata">
                No proposals match your filters on this page.
              </p>
            )}

            <ul className="workflow-list">
              {visibleItems.map(({ action, workflow }) => (
                <li key={action.id}>
                  <button
                    type="button"
                    className="workflow-row"
                    aria-pressed={selected === action.id}
                    disabled={busy}
                    onClick={() => setSelected(action.id)}
                  >
                    <strong>
                      {action.kind === "GMAIL_DRAFT"
                        ? action.payload.subject
                        : action.payload.title}
                    </strong>

                    <span className="row-meta">
                      <span>
                        {action.kind === "GMAIL_DRAFT"
                          ? "Gmail draft"
                          : "Calendar event"}
                      </span>

                      <StatusBadge status={action.status} />
                    </span>

                    <span className="metadata">
                      Workflow: {workflow.status}
                    </span>

                    <span className="metadata">
                      Review by{" "}
                      {new Date(action.expires_at).toLocaleString()}
                    </span>
                  </button>
                </li>
              ))}
            </ul>

            <div className="pagination">
              <button
                type="button"
                disabled={offset === 0 || busy}
                onClick={() => changePage(offset - PAGE_SIZE)}
              >
                Previous
              </button>

              <span className="metadata">
                Page {offset / PAGE_SIZE + 1}
              </span>

              <button
                type="button"
                disabled={
                  items.length < PAGE_SIZE ||
                  busy ||
                  offset >= 10_000
                }
                onClick={() => changePage(offset + PAGE_SIZE)}
              >
                Next
              </button>
            </div>
          </div>

          {selectedItem ? (
            <div className="inbox-review-panel">
              <h4>Review selected proposal</h4>

              <p className="plain-text">
                {selectedItem.workflow.request}
              </p>

              <p className="metadata">
                Workflow ID: {selectedItem.workflow.id}
              </p>

              <ActionReview
                key={`${selectedItem.action.id}:${selectedItem.action.payload_hash}:${selectedItem.workflow.status}`}
                action={selectedItem.action}
                workflowStatus={selectedItem.workflow.status}
                busy={busy}
                runOperation={runOperation}
              />
            </div>
          ) : visibleItems.length > 0 && (
            <p className="metadata">
              Select a proposal to review its exact payload.
            </p>
          )}
        </div>
      )}
    </div>
  );
}