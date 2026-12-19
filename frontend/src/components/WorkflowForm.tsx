import { useRef, useState, type FormEvent } from "react";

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
  return (
    <>
      <dl className="scope-fields">
        <dt>Spreadsheet ID</dt>
        <dd>{manifest.sheet_id}</dd>

        <dt>Read range</dt>
        <dd>{manifest.sheet_range}</dd>

        <dt>Draft recipient</dt>
        <dd>{manifest.recipient ?? "Not permitted"}</dd>

        <dt>Calendar</dt>
        <dd>{manifest.calendar_id ?? "Not permitted"}</dd>

        <dt>Timezone</dt>
        <dd>{manifest.timezone}</dd>

        {manifest.calendar_id && (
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
      </dl>

      <ul className="permissions" aria-label="Allowed tools">
        {manifest.allowed_tools.map(tool => (
          <li key={tool}>{tool}</li>
        ))}
      </ul>
    </>
  );
}

interface Props {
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

  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const inFlight = useRef(false);

  function update<K extends keyof WorkflowFields>(
    key: K,
    value: WorkflowFields[K],
  ) {
    setFields(previous => ({
      ...previous,
      [key]: value,
    }));

    setError("");
    setNotice("");
  }

  function prepare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    setError("");
    setNotice("");

    try {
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

    if (!review || !confirmed || inFlight.current) {
      return;
    }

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

      setNotice(
        `Workflow saved with status ${result.status}. Review its recorded actions below.`,
      );

      setFields(initialFields);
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
      className="workflow-form"
      aria-labelledby="new-workflow-heading"
      aria-busy={busy}
    >
      <h2 id="new-workflow-heading">New workflow</h2>

      {notice && <p role="status">{notice}</p>}

      {error && (
        <p className="notice" role="alert">{error}</p>
      )}

      {review ? (
        <form onSubmit={submit}>
          <h3>Review Action Manifest</h3>

          <p className="plain-text">
            {review.body.request}
          </p>

          <p className="plain-text">
            Spreadsheet: {review.body.sheet_url}
          </p>

          {review.manifest.calendar_id && (
            <p className="fine">
              Local window ({timezone}):{" "}
              {fields.windowStart.replace("T", " ")} to{" "}
              {fields.windowEnd.replace("T", " ")}.
              Timestamps below are UTC.
            </p>
          )}

          <ManifestScope manifest={review.manifest} />

          <p className="fine">
            The server validates and stores the final
            permission scope. The agent may read permitted
            data and send relevant content to the configured
            LLM. Creating a draft or event requires separate
            approval.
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
                ? "Running workflow…"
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
              Reading permitted data and generating
              proposals. Please wait.
            </p>
          )}
        </form>
      ) : (
        <form onSubmit={prepare}>
          <label className="form-field">
            Workflow request

            <textarea
              required
              maxLength={2000}
              rows={3}
              value={fields.request}
              placeholder="Analyse the task spreadsheet and summarize overdue tasks."
              onChange={event =>
                update("request", event.target.value)
              }
            />
          </label>

          <label className="form-field">
            Google Sheets URL

            <input
              required
              type="url"
              maxLength={2048}
              value={fields.sheetUrl}
              placeholder="https://docs.google.com/spreadsheets/d/…/edit"
              onChange={event =>
                update("sheetUrl", event.target.value)
              }
            />
          </label>

          <p className="fine">
            Reads {SHEET_RANGE}, up to 50 task rows.
            Timezone: {timezone}.
          </p>

          <fieldset className="scope-options">
            <legend>Optional action permissions</legend>

            <label className="check-field">
              <input
                type="checkbox"
                checked={fields.allowDraft}
                onChange={event =>
                  update("allowDraft", event.target.checked)
                }
              />

              Allow Gmail draft proposal
            </label>

            {fields.allowDraft && (
              <label className="form-field">
                Draft recipient

                <input
                  required
                  type="email"
                  maxLength={254}
                  value={fields.recipient}
                  onChange={event =>
                    update("recipient", event.target.value)
                  }
                />
              </label>
            )}

            <label className="check-field">
              <input
                type="checkbox"
                checked={fields.allowEvent}
                onChange={event =>
                  update("allowEvent", event.target.checked)
                }
              />

              Allow Calendar availability check
              and event proposal
            </label>

            {fields.allowEvent && (
              <div className="calendar-fields">
                <label className="form-field">
                  Window start ({timezone})

                  <input
                    type="datetime-local"
                    required
                    value={fields.windowStart}
                    onChange={event =>
                      update("windowStart", event.target.value)
                    }
                  />
                </label>

                <label className="form-field">
                  Window end ({timezone})

                  <input
                    type="datetime-local"
                    required
                    value={fields.windowEnd}
                    onChange={event =>
                      update("windowEnd", event.target.value)
                    }
                  />
                </label>

                <label className="form-field">
                  Event duration (minutes)

                  <input
                    type="number"
                    required
                    min={15}
                    max={120}
                    step={1}
                    value={fields.duration}
                    onChange={event =>
                      update("duration", event.target.value)
                    }
                  />
                </label>
              </div>
            )}
          </fieldset>

          <button type="submit" className="primary">
            Review permissions
          </button>
        </form>
      )}
    </section>
  );
}