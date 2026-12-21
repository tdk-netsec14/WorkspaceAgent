import type { Account } from "../api";

const AUTH = "https://www.googleapis.com/auth/";

const SHEET_READ_SCOPE = AUTH + "spreadsheets.readonly";
const SHEET_WRITE_SCOPE = AUTH + "spreadsheets";

const identityScopes = [
  "openid",
  `${AUTH}userinfo.email`,
];

const integrations = [
  {
    id: "sheets",
    name: "Google Sheets",
    description:
      "Read task spreadsheets and prepare task additions or status updates.",
    tools: [
      "read_sheet",
      "analyse_tasks",
      "propose_add_task",
      "propose_update_task_status",
    ],
    approval: "Spreadsheet modifications require approval",
    scopes: [
      {
        value: SHEET_READ_SCOPE,
        label: "Read spreadsheets",
      },
    ],
    restriction:
      "The Action Manifest limits the spreadsheet and range.",
  },

  {
    id: "gmail",
    name: "Gmail",
    description:
      "Prepare email proposals and create reviewed drafts.",
    tools: ["propose_draft"],
    approval: "Draft creation requires approval",
    scopes: [
      {
        value: `${AUTH}gmail.compose`,
        label: "Compose and manage drafts",
      },
    ],
    restriction:
      "Google's scope also permits sending email; WorkspaceAgent cannot send email.",
  },

  {
    id: "calendar",
    name: "Google Calendar",
    description:
      "Check availability, list meetings and propose event creation or rescheduling.",
    tools: [
      "check_availability",
      "propose_event",
      "list_events",
      "propose_reschedule_event",
    ],
    approval: "Event creation and rescheduling require approval",
    scopes: [
      {
        value: `${AUTH}calendar.freebusy`,
        label: "Check availability",
      },
      {
        value: `${AUTH}calendar.events.owned`,
        label: "Manage events on owned calendars",
      },
    ],
    restriction:
      "Only the primary calendar is supported. Rescheduling is limited to eligible events.",
  },
] as const;

export default function IntegrationHub({
  account,
  busy,
  onReconnect,
}: {
  account: Account;
  busy: boolean;
  onReconnect: (sheetWrite: boolean) => void;
}) {
  const granted = new Set(
    account.connected ? account.granted_scopes : [],
  );

  const sheetWriteGranted = granted.has(SHEET_WRITE_SCOPE);

  const hasScope = (scope: string) =>
    granted.has(scope) ||
    (scope === SHEET_READ_SCOPE && sheetWriteGranted);

  const required = [
    ...identityScopes,
    ...integrations.flatMap(integration =>
      integration.scopes.map(scope => scope.value),
    ),
  ];

  const missing = required.filter(scope => !hasScope(scope));

  return (
    <section
      className="integration-library"
      aria-labelledby="integration-heading"
    >
      <div className="integration-heading">
        <h2 id="integration-heading">
          Workspace integrations
        </h2>

        <p>
          Permissions reported by the server
          when your account was loaded.
        </p>
      </div>

      <div
        className={`integration-summary ${
          missing.length
            ? "integration-incomplete"
            : "integration-complete"
        }`}
        role="status"
      >
        <strong>
          {missing.length
            ? "Required OAuth permissions incomplete"
            : "All required OAuth scopes granted"}
        </strong>

        <p>
          {missing.length
            ? "The backend requires the base scope set before starting a workflow. Review outstanding actions before reconnecting your Google account."
            : "The required scope set is present. Resource access, token validity and Google API availability are checked during execution."}
        </p>

        {missing.length > 0 && (
          <details>
            <summary>
              Missing required scopes ({missing.length})
            </summary>

            <ul className="missing-scope-list">
              {missing.map(scope => (
                <li key={scope}>
                  <code>{scope}</code>
                </li>
              ))}
            </ul>
          </details>
        )}

        {missing.length > 0 && (
          <button
            type="button"
            disabled={busy}
            onClick={() => onReconnect(sheetWriteGranted)}
          >
            Reconnect required permissions
          </button>
        )}
      </div>

      <ul className="integration-grid">
        {integrations.map(integration => {
          const count = integration.scopes.filter(scope =>
            hasScope(scope.value),
          ).length;

          const complete =
            count === integration.scopes.length;

          return (
            <li key={integration.id}>
              <article
                className={`integration-card integration-${integration.id}`}
                aria-label={integration.name}
              >
                <h3>{integration.name}</h3>

                <p>{integration.description}</p>

                <span
                  className={`status-badge ${
                    complete
                      ? "status-succeeded"
                      : "status-pending"
                  }`}
                >
                  {complete
                    ? "Permissions granted"
                    : "Missing permissions"}
                </span>

                <div className="integration-tools">
                  <h4>Agent tools</h4>

                  <ul className="permissions">
                    {integration.tools.map(tool => (
                      <li key={tool}>{tool}</li>
                    ))}
                  </ul>
                </div>

                <p className="integration-approval">
                  {integration.approval}
                </p>

                <p className="fine">
                  {integration.restriction}
                </p>

                {integration.id === "sheets" && (
                  <div className="optional-permission">
                    <h4>
                      Optional spreadsheet write permission
                    </h4>

                    <span
                      className={
                        sheetWriteGranted
                          ? "online"
                          : "offline"
                      }
                    >
                      {sheetWriteGranted
                        ? "Granted"
                        : "Not granted"}
                    </span>

                    <code>{SHEET_WRITE_SCOPE}</code>

                    <p className="fine">
                      Needed only to add tasks or update task
                      statuses. Google scope does not replace
                      workflow permission or action approval.
                    </p>

                    {!sheetWriteGranted && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => onReconnect(true)}
                      >
                        Reconnect with spreadsheet write access
                      </button>
                    )}
                  </div>
                )}

                <details className="integration-scope-details">
                  <summary>
                    OAuth scopes ({count}/{integration.scopes.length})
                  </summary>

                  <ul className="integration-scope-list">
                    {integration.scopes.map(scope => (
                      <li key={scope.value}>
                        <strong>{scope.label}</strong>

                        <span
                          className={
                            hasScope(scope.value)
                              ? "online"
                              : "offline"
                          }
                        >
                          {granted.has(scope.value)
                            ? "Granted"
                            : hasScope(scope.value)
                              ? "Covered by write scope"
                              : "Missing"}
                        </span>

                        <code>{scope.value}</code>
                      </li>
                    ))}
                  </ul>
                </details>
              </article>
            </li>
          );
        })}
      </ul>
    </section>
  );
}