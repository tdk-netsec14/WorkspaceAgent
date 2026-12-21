import type { Account } from "../api";
import { ProductIcon } from "./WorkspaceIcons";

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
      "Analyse task completion and overdue work. Propose new tasks or status updates with write access.",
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
      "Prepare email drafts for review. WorkspaceAgent never sends emails.",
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
      "Check availability, list meetings and propose new or rescheduled events.",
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
  onDisconnect,
}: {
  account: Account;
  busy: boolean;
  onReconnect: (sheetWrite: boolean) => void;
  onDisconnect: () => void;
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
    <section className="integration-library" aria-label="Workspace integrations">
      <p className="integration-intro">Google Sheets, Gmail and Google Calendar share your Google account connection.</p>

      <div className="connected-account integration-account" aria-busy={busy}>
        <div className="integration-account-identity">
          <span className="integration-avatar" aria-hidden="true">{account.email.charAt(0).toUpperCase()}</span>
          <div>
            <h2>Account connected</h2>
            <p className="email">{account.email}</p>
          </div>
        </div>
        <button type="button" disabled={busy} onClick={() => onReconnect(sheetWriteGranted)}>Reconnect Google</button>
      </div>

      <div className={`integration-summary ${missing.length ? "integration-incomplete" : "integration-complete"}`} role="status">
        <strong>{missing.length ? "Required OAuth permissions incomplete" : "All required OAuth scopes granted"}</strong>
        {missing.length > 0 ? (
          <>
            <p>Restore the required permissions before starting another workflow. Review outstanding actions first.</p>
            <details className="technical-details">
              <summary>Missing required scopes ({missing.length})</summary>
              <ul className="missing-scope-list">{missing.map(scope => <li key={scope}><code>{scope}</code></li>)}</ul>
            </details>
            <button type="button" disabled={busy} onClick={() => onReconnect(sheetWriteGranted)}>Reconnect required permissions</button>
          </>
        ) : <p>Permissions reported at sign-in. Resource access, token validity and API availability are checked during execution.</p>}
      </div>

      <ul className="integration-grid">
        {integrations.map(integration => {
          const count = integration.scopes.filter(scope => hasScope(scope.value)).length;
          const complete = count === integration.scopes.length;
          const accessLabel = integration.id === "sheets"
            ? sheetWriteGranted ? "Read & write" : "Read-only"
            : integration.id === "gmail" ? "Drafts enabled" : "Read & propose";

          return (
            <li key={integration.id}>
              <article className={`integration-card integration-${integration.id}`} aria-label={integration.name}>
                <div className="integration-card-header">
                  <ProductIcon product={integration.id} size={32} />
                  <h3>{integration.name}</h3>
                  <span className={`status-badge ${complete ? "status-succeeded" : "status-pending"}`}>
                    {complete ? accessLabel : "Missing permissions"}
                  </span>
                </div>

                <p>{integration.description}</p>
                <p className="integration-approval">{integration.approval}</p>

                {integration.id === "sheets" && (
                  <div className="optional-permission">
                    <div className="detail-heading">
                      <h4>Spreadsheet write access</h4>
                      <span className={`status-badge ${sheetWriteGranted ? "status-succeeded" : "status-pending"}`}>
                        {sheetWriteGranted ? "Granted" : "Not granted"}
                      </span>
                    </div>
                    {!sheetWriteGranted ? (
                      <>
                        <p>Optional. Enable it to add tasks or update their statuses.</p>
                        <button type="button" disabled={busy} onClick={() => onReconnect(true)}>
                          Reconnect with spreadsheet write access
                        </button>
                      </>
                    ) : <p>Workflow permission and individual approval are still required.</p>}
                  </div>
                )}

                <details className="integration-scope-details">
                  <summary><span>Manage permissions</span> <span className="metadata">OAuth scopes ({count}/{integration.scopes.length})</span></summary>
                  <p className="fine">{integration.restriction}</p>
                  <ul className="integration-scope-list">
                    {integration.scopes.map(scope => (
                      <li key={scope.value}>
                        <div className="detail-heading">
                          <strong>{scope.label}</strong>
                          <span className={hasScope(scope.value) ? "online" : "offline"}>
                            {granted.has(scope.value) ? "Granted" : hasScope(scope.value) ? "Covered by write scope" : "Missing"}
                          </span>
                        </div>
                        <code>{scope.value}</code>
                      </li>
                    ))}
                    {integration.id === "sheets" && (
                      <li>
                        <div className="detail-heading">
                          <strong>Optional spreadsheet write scope</strong>
                          <span className={sheetWriteGranted ? "online" : "offline"}>{sheetWriteGranted ? "Granted" : "Missing (optional)"}</span>
                        </div>
                        <code>{SHEET_WRITE_SCOPE}</code>
                      </li>
                    )}
                  </ul>
                </details>
              </article>
            </li>
          );
        })}
      </ul>

      <div className="disconnect-panel">
        <div>
          <h3>Disconnect Google account</h3>
          <p>Remove the credentials saved by WorkspaceAgent and sign out.</p>
          <p className="fine">To revoke access at Google, visit <a href="https://myaccount.google.com/connections" target="_blank" rel="noopener noreferrer">Google Account connections</a>.</p>
        </div>
        <button type="button" className="reject-button" disabled={busy} onClick={onDisconnect}>
          {busy ? "Disconnecting…" : "Disconnect"}
        </button>
      </div>
    </section>
  );
}
