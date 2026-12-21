import type { Account } from "../api";

const AUTH = "https://www.googleapis.com/auth/";

const identityScopes = [
  "openid",
  `${AUTH}userinfo.email`,
];

const integrations = [
  {
    id: "sheets",
    name: "Google Sheets",
    description:
      "Read permitted task spreadsheets and calculate task statistics.",
    tools: ["read_sheet", "analyse_tasks"],
    approval: "Read-only operations",
    scopes: [
      {
        value: `${AUTH}spreadsheets.readonly`,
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
      "Check availability and propose events in a permitted time window.",
    tools: ["check_availability", "propose_event"],
    approval: "Event creation requires approval",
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
      "WorkspaceAgent creates approved events on the primary calendar only.",
  },
] as const;

export default function IntegrationHub({
  account,
}: {
  account: Account;
}) {
  const granted = new Set(
    account.connected ? account.granted_scopes : [],
  );

  const required = [
    ...identityScopes,
    ...integrations.flatMap(integration =>
      integration.scopes.map(scope => scope.value),
    ),
  ];

  const missing = required.filter(
    scope => !granted.has(scope),
  );

  return (
    <section
      className="integration-library"
      aria-labelledby="integration-heading"
    >
      <div className="integration-heading">
        <h2 id="integration-heading">Workspace integrations</h2>

        <p>
          Permissions reported by the server when your account was loaded.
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
            ? "The backend requires the complete scope set before starting a new workflow. Review outstanding actions before disconnecting and reconnecting your Google account."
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
      </div>

      <ul className="integration-grid">
        {integrations.map(integration => {
          const count = integration.scopes.filter(
            scope => granted.has(scope.value),
          ).length;

          const complete = count === integration.scopes.length;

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
                            granted.has(scope.value)
                              ? "online"
                              : "offline"
                          }
                        >
                          {granted.has(scope.value)
                            ? "Granted"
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