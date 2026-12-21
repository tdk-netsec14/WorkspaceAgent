import {
  useImperativeHandle,
  useRef,
  useState,
  type FormEvent,
  type Ref,
} from "react";

import {
  automationTemplates,
  fieldsForTemplate,
  type AutomationTemplate,
} from "../automationTemplates";

import {
  ApiError,
  createWorkflow,
  errorMessage,
} from "../api";

import type {
  ActionManifest,
  WorkflowDetail,
} from "../types";

import {
  buildReview,
  initialFields,
  SHEET_RANGE,
  type WorkflowFields,
  type WorkflowReview,
} from "../workflowInput";

import { ProductIcon } from "./WorkspaceIcons";
import "../composer.css";

const promptStarters = [
  { templateId: "task-health", label: "Find my overdue tasks" },
  { templateId: "follow-up", label: "Draft a follow-up email" },
  { templateId: "meeting-planner", label: "Schedule a team review" },
  { templateId: "upcoming-meetings", label: "Show my upcoming meetings" },
  { templateId: "add-project-task", label: "Add a task to my spreadsheet" },
] as const;

function formatManifestTime(
  value: string | null,
  timezone: string,
): string {
  if (!value) return "Not permitted";

  return new Date(value).toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: timezone,
  });
}
export function ManifestScope({
  manifest,
}: {
  manifest: ActionManifest;
}) {
  const canCreateEvent =
    manifest.allowed_tools.includes("propose_event");

  const canListEvents =
    manifest.allowed_tools.includes("list_events");

  const sheetWrites = [
    manifest.allowed_tools.includes("propose_add_task")
      ? "Add tasks"
      : null,

    manifest.allowed_tools.includes("propose_update_task_status")
      ? "Update task statuses"
      : null,
  ].filter(Boolean);

  return (
    <>
      <dl className="scope-fields">
        <dt>Spreadsheet ID</dt>
        <dd>{manifest.sheet_id ?? "Not permitted"}</dd>

        <dt>Read range</dt>
        <dd>{manifest.sheet_range ?? "Not permitted"}</dd>

        {manifest.sheet_id && (
          <>
            <dt>Spreadsheet writes</dt>
            <dd>
              {sheetWrites.join(", ") || "Not permitted"}
            </dd>
          </>
        )}

        <dt>Draft recipient</dt>
        <dd>{manifest.recipient ?? "Not permitted"}</dd>

        <dt>Calendar</dt>
        <dd>{manifest.calendar_id ?? "Not permitted"}</dd>

        <dt>Timezone</dt>
        <dd>{manifest.timezone}</dd>

        {canCreateEvent && (
          <>
            <dt>Window start</dt>
            <dd>
              {formatManifestTime(
                manifest.window_start,
                manifest.timezone,
              )}
              <span className="metadata action-local-time">
                UTC: {manifest.window_start}
              </span>
            </dd>

            <dt>Window end</dt>
            <dd>
              {formatManifestTime(
                manifest.window_end,
                manifest.timezone,
              )}
              <span className="metadata action-local-time">
                UTC: {manifest.window_end}
              </span>
            </dd>

            <dt>Event duration</dt>
            <dd>{manifest.duration_minutes} minutes</dd>
          </>
        )}

        {canListEvents && (
          <>
            <dt>Calendar listing start</dt>
            <dd>
              {formatManifestTime(
                manifest.calendar_list_start ?? null,
                manifest.timezone,
              )}
              <span className="metadata action-local-time">
                UTC: {manifest.calendar_list_start}
              </span>
            </dd>

            <dt>Calendar listing end</dt>
            <dd>
              {formatManifestTime(
                manifest.calendar_list_end ?? null,
                manifest.timezone,
              )}
              <span className="metadata action-local-time">
                UTC: {manifest.calendar_list_end}
              </span>
            </dd>

            <dt>Rescheduling</dt>
            <dd>
              {manifest.allowed_tools.includes(
                "propose_reschedule_event",
              )
                ? "Within the listing window, subject to approval"
                : "Not permitted"}
            </dd>
          </>
        )}
      </dl>

      <ul className="permissions" aria-label="Allowed tools">
        {manifest.allowed_tools.map(tool => (
          <li key={tool}>{tool}</li>
        ))}
      </ul>
    </>
  );
}
type TemplateLoadResult = "loaded" | "blocked" | "cancelled";

export interface WorkflowFormHandle {
  loadTemplate: (template: AutomationTemplate) => TemplateLoadResult;
}
interface Props {
  formRef: Ref<WorkflowFormHandle>;
  onCreated: (workflow: WorkflowDetail) => void;
  onRefreshHistory: () => void;
  onAuthFailure: (status: 401 | 403) => void;
}

function submissionError(error: unknown): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case "INVALID_REQUEST":
      case "INVALID_MANIFEST":
        return "The server rejected the request or permission scope. Check the form.";

      case "WORKFLOW_IN_PROGRESS":
        return "Another workflow is running. Check history before retrying.";

      case "REQUEST_ID_CONFLICT":
        return "This request ID belongs to a different workflow. Inspect history.";

      case "RECONNECT_REQUIRED":
      case "MISSING_GOOGLE_SCOPES":
        return "Google permissions are incomplete. Check your connection.";
    }
  }

  return errorMessage(error);
}

export default function WorkflowForm({
  formRef,
  onCreated,
  onRefreshHistory,
  onAuthFailure,
}: Props) {
  const [fields, setFields] =
    useState<WorkflowFields>(initialFields);

  const [timezone] = useState(() =>
    Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
  );

  const [review, setReview] =
    useState<WorkflowReview | null>(null);

  const [calendarOpen, setCalendarOpen] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [error, setError] = useState("");

  const inFlight = useRef(false);
  const promptRef = useRef<HTMLTextAreaElement>(null);

  function loadTemplate(template: AutomationTemplate): TemplateLoadResult {
    if (inFlight.current || busy || review !== null) return "blocked";

    if (fields !== initialFields && !window.confirm(
      "Replace the current request? Previously entered resource fields will be cleared.",
    )) return "cancelled";

    const next = fieldsForTemplate(template);
    setFields(next);
    setCalendarOpen(next.allowEvent || next.allowListEvents);
    setError("");
    setConfirmed(false);
    setAttempted(false);
    setUncertain(false);

    return "loaded";
  }

  useImperativeHandle(formRef, () => ({ loadTemplate }), [busy, fields, review]);

  function chooseStarter(templateId: string) {
    const template = automationTemplates.find(item => item.id === templateId);
    if (template && loadTemplate(template) === "loaded") {
      promptRef.current?.focus();
    }
  }

  function toggleCalendar() {
    if (calendarOpen) {
      // Removing Calendar revokes every calendar capability in the current draft.
      setFields(previous => ({
        ...previous,
        allowEvent: false,
        allowListEvents: false,
        allowRescheduleEvent: false,
      }));
    }
    setCalendarOpen(open => !open);
    setError("");
  }

  function update<K extends keyof WorkflowFields>(
  key: K,
  value: WorkflowFields[K],
) {
  setFields(previous => {
    const next = {
      ...previous,
      [key]: value,
    };

    if (!next.allowSheet) {
      next.allowAddTask = false;
      next.allowUpdateTaskStatus = false;
    }

    if (!next.allowListEvents) {
      next.allowRescheduleEvent = false;
    }

    return next;
  });

  setError("");
}

  function prepare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    setError("");

    try {
      if (calendarOpen && !fields.allowEvent && !fields.allowListEvents) {
        throw new Error("Choose a Google Calendar capability, or remove Calendar from this request.");
      }

      setReview(buildReview(fields, timezone));
      setConfirmed(false);
      setAttempted(false);
      setUncertain(false);
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "Invalid workflow input.",
      );
    }
  }

  function edit() {
    if (inFlight.current) return;

    if (
      uncertain &&
      !window.confirm(
        "This request may already exist. Check workflow history first. Discard this request ID and return to editing?",
      )
    ) {
      return;
    }

    setReview(null);
    setConfirmed(false);
    setAttempted(false);
    setUncertain(false);
    setError("");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    if (!review || !confirmed || inFlight.current) return;

    inFlight.current = true;

    setBusy(true);
    setAttempted(true);
    setError("");

    try {
      const result = await createWorkflow({
        ...review.body,
        confirmed: true,
      });

      if (result.request_id !== review.body.request_id) {
        throw new ApiError(0, "INVALID_RESPONSE");
      }

      onCreated(result);

      setFields(initialFields);
      setCalendarOpen(false);
      setReview(null);
      setConfirmed(false);
      setAttempted(false);
      setUncertain(false);

    } catch (cause) {
      if (
        cause instanceof ApiError &&
        (cause.status === 401 || cause.status === 403)
      ) {
        onAuthFailure(cause.status);
        return;
      }

      if (
        !(cause instanceof ApiError) ||
        ![409, 422, 429].includes(cause.status)
      ) {
        setUncertain(true);
      }

      setConfirmed(false);
      setError(submissionError(cause));
      onRefreshHistory();

    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

    return (
    <section
      className={review ? "workflow-form" : "workflow-form composer-workspace"}
      aria-labelledby="new-workflow-heading"
      aria-busy={busy}
    >
      <div className="agent-intro">
        <h2 id="new-workflow-heading">
          {review
            ? "Confirm your request"
            : "What would you like to get done?"}
        </h2>

        {!review && (
          <p>
            Describe your task in plain language and choose the Google Workspace capabilities to include.
          </p>
        )}
      </div>

      {review && error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}

      {review ? (
        <form onSubmit={submit}>
          <h3>Review Action Manifest</h3>

          <p className="plain-text">
            {review.body.request}
          </p>

          {review.body.sheet_url && (
            <p className="plain-text">
              Spreadsheet: {review.body.sheet_url}
            </p>
          )}

          {review.manifest.allowed_tools.includes("propose_event") && (
            <p className="fine">
              Local window ({timezone}):{" "}
              {fields.windowStart.replace("T", " ")} to{" "}
              {fields.windowEnd.replace("T", " ")}.
              Timestamps below are UTC.
            </p>
          )}

          <ManifestScope manifest={review.manifest} />

          <p className="fine">
            The server validates and stores the final permission
            scope. The agent may read permitted data and send
            relevant content to the configured LLM. All external writes require separate approval.
          </p>
          

          <p className="fine request-id">
            Request ID: {review.body.request_id}
          </p>

          {uncertain && (
            <p className="notice" role="status">
              The saved outcome is uncertain. Inspect history
              before retrying. Retrying this review uses the
              same request ID and scope.
            </p>
          )}

          <label className="check-field">
            <input
              type="checkbox"
              checked={confirmed}
              disabled={busy}
              onChange={event =>
                setConfirmed(event.target.checked)
              }
              required
            />
            I confirm this request and permission scope.
          </label>

          <div className="controls">
            <button
              type="submit"
              className="primary"
              disabled={!confirmed || busy}
            >
              {busy
                ? "Starting workflow…"
                : attempted
                  ? "Retry same request"
                  : "Confirm and run"}
            </button>

            <button
              type="button"
              disabled={busy}
              onClick={edit}
            >
              {uncertain ? "Discard review" : "Back to edit"}
            </button>
          </div>

          {busy && (
            <p role="status">
              Submitting your confirmed workflow…
            </p>
          )}
        </form>
      ) : (
        <>
          <form className="workspace-composer" onSubmit={prepare}>
            <label className="shell-visually-hidden" htmlFor="workspace-prompt">
              Workflow request
            </label>
            <textarea
              id="workspace-prompt"
              ref={promptRef}
              className="composer-prompt"
              required
              maxLength={2000}
              rows={3}
              value={fields.request}
              placeholder="Check my task spreadsheet for overdue work and draft a progress update…"
              onChange={event => update("request", event.target.value)}
            />

            <div className="composer-capabilities" role="group" aria-label="Allowed capabilities">
              <button type="button" className="composer-chip"
                aria-pressed={fields.allowSheet}
                onClick={() => update("allowSheet", !fields.allowSheet)}>
                <ProductIcon product="sheets" size={17} />
                Google Sheets
              </button>
              <button type="button" className="composer-chip"
                aria-pressed={fields.allowDraft}
                onClick={() => update("allowDraft", !fields.allowDraft)}>
                <ProductIcon product="gmail" size={17} />
                Gmail
              </button>
              <button type="button" className="composer-chip"
                aria-pressed={calendarOpen}
                onClick={toggleCalendar}>
                <ProductIcon product="calendar" size={17} />
                Google Calendar
              </button>
            </div>

            {(fields.allowSheet || fields.allowDraft || calendarOpen) && (
              <div className="composer-contexts">
                {fields.allowSheet && (
                  <div className="composer-context" role="group" aria-labelledby="sheets-context-title">
                    <div className="composer-context-header">
                      <h3 id="sheets-context-title">Google Sheets</h3>
                      <span>Read and analyse tasks</span>
                    </div>
                    <label className="form-field">
                      Google Sheets URL
                      <input required type="url" maxLength={2048}
                        value={fields.sheetUrl}
                        placeholder="https://docs.google.com/spreadsheets/d/…/edit"
                        onChange={event => update("sheetUrl", event.target.value)} />
                    </label>
                    <p className="fine">Reads {SHEET_RANGE}, up to 50 task rows.</p>
                    <div className="composer-options">
                      <label className="check-field">
                        <input type="checkbox" checked={fields.allowAddTask}
                          onChange={event => update("allowAddTask", event.target.checked)} />
                        Add new tasks (approval required)
                      </label>
                      <label className="check-field">
                        <input type="checkbox" checked={fields.allowUpdateTaskStatus}
                          onChange={event => update("allowUpdateTaskStatus", event.target.checked)} />
                        Update task statuses (approval required)
                      </label>
                    </div>
                    {(fields.allowAddTask || fields.allowUpdateTaskStatus) && (
                      <p className="fine">Spreadsheet writes require the Google Sheets write permission.</p>
                    )}
                  </div>
                )}

                {fields.allowDraft && (
                  <div className="composer-context" role="group" aria-labelledby="gmail-context-title">
                    <div className="composer-context-header">
                      <h3 id="gmail-context-title">Gmail</h3>
                      <span>Draft requires approval</span>
                    </div>
                    <label className="form-field">
                      Draft recipient
                      <input required type="email" maxLength={254}
                        value={fields.recipient}
                        placeholder="recipient@example.com"
                        onChange={event => update("recipient", event.target.value)} />
                    </label>
                  </div>
                )}

                {calendarOpen && (
                  <div className="composer-context" role="group" aria-labelledby="calendar-context-title">
                    <div className="composer-context-header">
                      <h3 id="calendar-context-title">Google Calendar</h3>
                      <span>New events and reschedules require approval</span>
                    </div>
                    <div className="composer-options">
                      <label className="check-field">
                        <input type="checkbox" checked={fields.allowEvent}
                          onChange={event => update("allowEvent", event.target.checked)} />
                        Check availability and propose a meeting
                      </label>
                      <label className="check-field">
                        <input type="checkbox" checked={fields.allowListEvents}
                          onChange={event => update("allowListEvents", event.target.checked)} />
                        List upcoming meetings
                      </label>
                    </div>

                    {fields.allowEvent && (
                      <div className="composer-calendar-settings">
                        <div className="calendar-fields">
                          <label className="form-field">
                            Window start ({timezone})
                            <input type="datetime-local" required value={fields.windowStart}
                              onChange={event => update("windowStart", event.target.value)} />
                          </label>
                          <label className="form-field">
                            Window end ({timezone})
                            <input type="datetime-local" required value={fields.windowEnd}
                              onChange={event => update("windowEnd", event.target.value)} />
                          </label>
                        </div>
                        <label className="form-field composer-duration">
                          Event duration (minutes)
                          <input type="number" required min={15} max={120} step={1}
                            value={fields.duration}
                            onChange={event => update("duration", event.target.value)} />
                        </label>
                      </div>
                    )}

                    {fields.allowListEvents && (
                      <div className="composer-calendar-settings">
                        <div className="calendar-fields">
                          <label className="form-field">
                            Listing starts ({timezone})
                            <input type="datetime-local" required value={fields.calendarListStart}
                              onChange={event => update("calendarListStart", event.target.value)} />
                          </label>
                          <label className="form-field">
                            Listing ends ({timezone})
                            <input type="datetime-local" required value={fields.calendarListEnd}
                              onChange={event => update("calendarListEnd", event.target.value)} />
                          </label>
                        </div>
                        <p className="fine">Select a window of up to seven days.</p>
                        <label className="check-field">
                          <input type="checkbox" checked={fields.allowRescheduleEvent}
                            onChange={event => update("allowRescheduleEvent", event.target.checked)} />
                          Reschedule existing events (approval required)
                        </label>
                        {fields.allowRescheduleEvent && (
                          <p className="fine">
                            Both the original event and new time must be inside this window.
                            The meeting duration cannot change.
                          </p>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )}

            {error && <p className="notice composer-error" role="alert">{error}</p>}
            <div className="composer-footer">
              <p className="fine">External writes require separate human approval.</p>
              <button type="submit" className="primary">
                Review permissions <span aria-hidden="true">→</span>
              </button>
            </div>
          </form>

          <div className="composer-examples" aria-label="Example requests">
            <p>Try an example</p>
            <div className="request-suggestions">
              {promptStarters.map(starter => (
                <button type="button" key={starter.templateId}
                  onClick={() => chooseStarter(starter.templateId)}>
                  {starter.label}
                </button>
              ))}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
