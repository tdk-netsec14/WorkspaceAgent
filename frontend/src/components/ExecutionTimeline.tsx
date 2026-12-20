import { useState } from "react";
import type { AuditEvent, ExecutionStep, WorkflowDetail } from "../types";

type AuditFilter = "all" | "workflow" | "tool" | "action" | "other";

const eventLabels = new Map<string, string>([
  ["WORKFLOW_CREATED", "Workflow created"],
  ["WORKFLOW_STARTED", "Agent started"],
  ["WORKFLOW_FINISHED", "Agent run finished"],
  ["WORKFLOW_INTERRUPTED", "Workflow interrupted"],
  ["TOOL_REQUESTED", "Tool requested"],
  ["TOOL_RESULT", "Tool result recorded"],
  ["ACTION_STAGED", "Action proposed"],
  ["ACTION_APPROVED", "Action approved and claimed"],
  ["ACTION_REJECTED", "Action rejected"],
  ["ACTION_EXPIRED", "Approval expired"],
  ["ACTION_STALE", "Action became stale"],
  ["ACTION_FINISHED", "Action outcome recorded"],
  ["ACTION_RECOVERED", "Stale execution recovered"],
  ["ACTION_RECONCILED", "Calendar reconciliation checked"],
  ["ACTION_ACKNOWLEDGED", "Manual inspection acknowledged"],
]);

function eventCategory(event: AuditEvent): Exclude<AuditFilter, "all"> {
  if (event.event.startsWith("WORKFLOW_")) return "workflow";
  if (event.event.startsWith("TOOL_")) return "tool";
  if (event.event.startsWith("ACTION_")) return "action";
  return "other";
}

function TraceStatus({ status }: { status: string }) {
  let tone = "neutral";

  if (["OK", "COMPLETED", "SUCCEEDED"].includes(status)) {
    tone = "success";
  } else if (
    ["BLOCKED", "PENDING", "PARTIAL", "UNKNOWN"].includes(status)
  ) {
    tone = "warning";
  } else if (
    ["FAILED", "STALE", "EXPIRED", "REJECTED"].includes(status)
  ) {
    tone = "danger";
  }

  return (
    <span className={`trace-status trace-${tone}`}>
      {status}
    </span>
  );
}

function StepRow({ step }: { step: ExecutionStep }) {
  return (
    <li className="trace-step">
      <div className="trace-heading">
        <code>{step.tool}</code>
        <TraceStatus status={step.status} />
      </div>

      <p className="metadata">
        Recorded tool latency: {step.latency_ms.toLocaleString()} ms
      </p>

      {step.reason_code && (
        <p className="trace-reason">
          Reason: <code>{step.reason_code}</code>
        </p>
      )}
    </li>
  );
}

function AuditRow({ event }: { event: AuditEvent }) {
  return (
    <li className="audit-record">
      <div className="trace-heading">
        <h5>{eventLabels.get(event.event) ?? "Other audit event"}</h5>

        {event.details.status && (
          <TraceStatus status={event.details.status} />
        )}
      </div>

      <p className="metadata">
        #{event.id} · <code>{event.event}</code>
      </p>

      <p className="audit-time">
        <time dateTime={event.created_at}>
          {new Date(event.created_at).toLocaleString(undefined, {
            dateStyle: "medium",
            timeStyle: "medium",
          })}
        </time>

        <span className="metadata">{event.created_at}</span>
      </p>

      <dl className="audit-facts">
        {event.tool_name !== null && (
          <>
            <dt>Tool</dt>
            <dd>{event.tool_name}</dd>
          </>
        )}

        {event.action_id !== null && (
          <>
            <dt>Action ID</dt>
            <dd>{event.action_id}</dd>
          </>
        )}

        {event.reason_code !== null && (
          <>
            <dt>Reason</dt>
            <dd>{event.reason_code}</dd>
          </>
        )}

        {event.latency_ms !== null && (
          <>
            <dt>Tool latency</dt>
            <dd>{event.latency_ms.toLocaleString()} ms</dd>
          </>
        )}
      </dl>
    </li>
  );
}

export default function ExecutionTimeline({
  workflow,
}: {
  workflow: WorkflowDetail;
}) {
  const [filter, setFilter] = useState<AuditFilter>("all");

  const steps = workflow.result?.steps ?? [];

  const events = [...workflow.audit_events].sort(
    (a, b) => a.id - b.id,
  );

    const latestToolEvent = events.filter(event =>
    event.event === "TOOL_REQUESTED" ||
    event.event === "TOOL_RESULT",
  ).at(-1);

  const activeTool =
    workflow.status === "RUNNING" &&
    latestToolEvent?.event === "TOOL_REQUESTED"
      ? latestToolEvent.tool_name
      : null;

  const visible =
    filter === "all"
      ? events
      : events.filter(event => eventCategory(event) === filter);

  return (
    <section
      className="detail-section execution-timeline"
      aria-label="Execution and audit history"
    >
      <h4>Execution trace</h4>

      <p className="metadata">
        Model requests attempted:{" "}
        {workflow.result?.model_calls ?? "Not recorded"}
        {" · "}Recorded tool results: {steps.length}
      </p>

            {workflow.status === "RUNNING" && (
        <p className="notice" role="status">
          {activeTool
            ? `Tool requested: ${activeTool}. Awaiting result…`
            : "Workflow running. Waiting for the next recorded step…"}
        </p>
      )}

      {steps.length === 0 ? (
        <p>No saved tool results are available.</p>
      ) : (
        <>
          <ol className="trace-steps">
            {steps.map((step, index) => (
              <StepRow key={index} step={step} />
            ))}
          </ol>

          <p className="fine">
            These are historical tool outcomes. A PENDING proposal
            does not mean an external action was executed.
          </p>
        </>
      )}

      <div className="detail-section">
        <h4>Audit history</h4>

        <div className="audit-toolbar">
          <label className="audit-filter">
            Event filter

            <select
              value={filter}
              onChange={event =>
                setFilter(event.target.value as AuditFilter)
              }
            >
              <option value="all">All events</option>
              <option value="workflow">Workflow events</option>
              <option value="tool">Tool events</option>
              <option value="action">Action events</option>
              <option value="other">Other events</option>
            </select>
          </label>

          <p className="metadata">
            Showing {visible.length} of {events.length} returned events
          </p>
        </div>

        {workflow.audit_events_truncated && (
          <p className="notice" role="status">
            The API returned only the latest {events.length} audit
            events. Earlier records are omitted from this response.
          </p>
        )}

        <p className="metadata">
          Ordered by audit ID. Times are shown in browser-local time
          and original server format.
        </p>

        {visible.length === 0 ? (
          <p>
            {events.length === 0
              ? "No audit events were returned."
              : "No events match this filter."}
          </p>
        ) : (
          <ol
            className="audit-events"
            aria-label="Recorded audit events"
            tabIndex={0}
          >
            {visible.map(event => (
              <AuditRow key={event.id} event={event} />
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}