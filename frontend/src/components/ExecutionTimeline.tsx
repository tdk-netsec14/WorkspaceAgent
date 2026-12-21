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

const toolLabels = new Map<string, string>([
  ["read_sheet", "Read spreadsheet"],
  ["analyse_tasks", "Analyse tasks"],
  ["check_availability", "Check calendar availability"],
  ["propose_draft", "Propose Gmail draft"],
  ["propose_event", "Propose calendar event"],
  ["propose_add_task", "Propose task addition"],
  ["propose_update_task_status", "Propose task status update"],
  ["list_events", "List calendar events"],
  ["propose_reschedule_event", "Propose meeting reschedule"],
  ["unknown", "Unrecognized tool"],
]);

const outcomeText: Record<ExecutionStep["status"], string> = {
  OK: "The tool returned a successful result.",
  PENDING:
    "A proposal was recorded. This tool did not perform the external write.",
  BLOCKED:
    "The proposed tool call was blocked by backend policy or validation.",
  FAILED:
    "The tool did not return a successful result.",
};

function toolLabel(name: string | null) {
  return toolLabels.get(name ?? "") ?? "Tool request";
}

function StepRow({ step }: { step: ExecutionStep }) {
  return (
    <li
      className="trace-step tool-step"
      data-status={step.status}
    >
      <details>
        <summary className="tool-summary">
          <span className="tool-name">
            <strong>{toolLabel(step.tool)}</strong>
            <code>{step.tool}</code>
          </span>

          <span className="tool-outcome">
            <span className="metadata">
              {step.latency_ms.toLocaleString()} ms
            </span>

            <TraceStatus status={step.status} />
          </span>
        </summary>

        <div className="tool-step-body">
          <p>{outcomeText[step.status]}</p>

          <dl className="audit-facts">
            <dt>Tool latency</dt>
            <dd>{step.latency_ms.toLocaleString()} ms</dd>

            {step.reason_code && (
              <>
                <dt>Reason code</dt>
                <dd className="trace-reason">
                  {step.reason_code}
                </dd>
              </>
            )}
          </dl>
        </div>
      </details>
    </li>
  );
}

function RequestedStep({
  event,
  running,
}: {
  event: AuditEvent;
  running: boolean;
}) {
  return (
    <li
      className="trace-step tool-step requested-step"
      data-status={running ? "RUNNING" : "UNRECORDED"}
    >
      <div className="trace-heading">
        <span className="tool-name">
          <strong>{toolLabel(event.tool_name)}</strong>
          <code>{event.tool_name ?? "Not recorded"}</code>
        </span>

        <span
          className={`trace-status ${
            running ? "trace-live" : "trace-neutral"
          }`}
        >
          {running ? "AWAITING RESULT" : "NO RESULT"}
        </span>
      </div>

      <p className="metadata" role="status">
        {running
          ? "Tool request recorded. Waiting for the next saved outcome…"
          : "The workflow ended without a matching result in the returned audit events."}
      </p>
    </li>
  );
}

function slotTime(value: string, timezone: string): string {
  const date = new Date(value);

  try {
    return date.toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: timezone,
    }) + ` (${timezone})`;
  } catch {
    return date.toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: "UTC",
    }) + " (UTC)";
  }
}
function CalendarResults({
  workflow,
}: {
  workflow: WorkflowDetail;
}) {
  const listing = workflow.result?.calendar_listing;

  if (!listing) return null;

  const {
    timezone,
    calendar_list_start,
    calendar_list_end,
  } = workflow.manifest;

  return (
    <section
      className="saved-calendar"
      aria-label="Saved calendar events"
    >
      <div className="detail-heading">
        <h5>Calendar events</h5>

        <span className="metadata">
          {listing.events.length} returned
        </span>
      </div>

      {calendar_list_start && calendar_list_end && (
        <p className="metadata">
          {slotTime(calendar_list_start, timezone)}
          {" to "}
          {slotTime(calendar_list_end, timezone)}
        </p>
      )}

      {listing.truncated && (
        <p className="notice">
          The listing is incomplete. Rescheduling is blocked
          for this listing. Choose a shorter window and run
          a new workflow.
        </p>
      )}

      {listing.events.length === 0 ? (
        <p>
          {listing.truncated
            ? "No events were returned in this incomplete listing."
            : "No events were found in the selected window."}
        </p>
      ) : (
        <ul className="calendar-result-list">
          {listing.events.map(event => (
            <li
              key={event.event_id}
              className="calendar-result"
            >
              <div className="detail-heading">
                <strong>{event.title}</strong>

                <span className="metadata">
                  {event.status}
                </span>
              </div>

              {event.all_day ? (
                <p>
                  All day · {event.start} to {event.end}
                  {" "}(end date exclusive)
                </p>
              ) : (
                <p>
                  {slotTime(event.start, timezone)}
                  {" to "}
                  {slotTime(event.end, timezone)}
                </p>
              )}

              <p className="metadata">
                {listing.truncated
                  ? "Rescheduling unavailable: incomplete listing"
                  : event.reschedulable
                    ? "Rescheduling candidate at lookup"
                    : "Not eligible for rescheduling"}
              </p>
            </li>
          ))}
        </ul>
      )}

      <p className="fine">
        Saved snapshot, not live calendar state.
        Rescheduling requires manifest permission,
        current backend checks and human approval.
      </p>
    </section>
  );
}
function SavedResults({
  workflow,
}: {
  workflow: WorkflowDetail;
}) {
  const analysis = workflow.result?.analysis;
  const availability = workflow.result?.availability;

  if (
  !analysis &&
  !availability &&
  !workflow.result?.calendar_listing
) return null;

  return (
    <div className="detail-section saved-results">
      <h4>Saved tool results</h4>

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

      {availability && (
        <div className="saved-availability">
          <h5>Calendar availability</h5>

          {availability.slot ? (
            <dl className="audit-facts">
              <dt>Available from</dt>
              <dd>
                {slotTime(
                  availability.slot.start,
                  workflow.manifest.timezone
                )}

                <span className="metadata action-local-time">
                  {availability.slot.start}
                </span>
              </dd>

              <dt>Available until</dt>
              <dd>
                {slotTime(
                  availability.slot.end,
                  workflow.manifest.timezone
                )}

                <span className="metadata action-local-time">
                  {availability.slot.end}
                </span>
              </dd>
            </dl>
          ) : (
            <p>No matching slot was recorded.</p>
          )}

          <p className="metadata">
            Saved availability is not a reservation.
          </p>
        </div>
      )}
      <CalendarResults workflow={workflow} />
      <p className="fine">
        These are the latest saved results, not separate
        results for every repeated tool call.
      </p>
    </div>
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
  showAudit = true,
}: {
  workflow: WorkflowDetail;
  showAudit?: boolean;
}) {
  const [filter, setFilter] =
    useState<AuditFilter>("all");

  const steps = workflow.result?.steps ?? [];

  const events = [...workflow.audit_events].sort(
    (a, b) => a.id - b.id
  );

  const latestToolEvent = events.filter(event =>
    event.event === "TOOL_REQUESTED" ||
    event.event === "TOOL_RESULT"
  ).at(-1);

  const outstanding =
    latestToolEvent?.event === "TOOL_REQUESTED"
      ? latestToolEvent
      : null;

  const running = workflow.status === "RUNNING";

  const visible = filter === "all"
    ? events
    : events.filter(event =>
        eventCategory(event) === filter
      );

  return (
    <section
      className="detail-section execution-timeline"
      aria-label={
        showAudit
          ? "Execution and audit history"
          : "Tool activity"
      }
    >
      <h4>Tool activity</h4>

      <p className="metadata">
        Recorded model requests attempted:{" "}
        {workflow.result?.model_calls ?? "Not recorded"}
        {" · "}Recorded tool results: {steps.length}
      </p>

      {running && !outstanding && (
        <p className="metadata" role="status">
          Workflow running. Waiting for the next
          recorded step…
        </p>
      )}

      {steps.length === 0 && !outstanding ? (
        <p>No saved tool results are available.</p>
      ) : (
        <ol
          className="trace-steps"
          aria-label="Recorded tool activity"
        >
          {steps.map((step, index) => (
            <StepRow key={index} step={step} />
          ))}

          {outstanding && (
            <RequestedStep
              key={`request-${outstanding.id}`}
              event={outstanding}
              running={running}
            />
          )}
        </ol>
      )}

      {steps.length > 0 && (
        <p className="fine">
          Historical tool outcomes are not current action
          statuses. A PENDING proposal does not mean an
          external write was executed.
        </p>
      )}

      <SavedResults workflow={workflow} />

      {showAudit && (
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
                <option value="workflow">
                  Workflow events
                </option>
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
            Ordered by audit ID. Times are shown in
            browser-local time and original server format.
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
                <AuditRow
                  key={event.id}
                  event={event}
                />
              ))}
            </ol>
          )}
        </div>
      )}
    </section>
  );
}