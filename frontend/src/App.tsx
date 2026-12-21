import IntegrationHub from "./components/IntegrationHub";
import WorkspaceShell, {
  type WorkspacePage,
} from "./components/WorkspaceShell";
import { useCallback, useEffect, useState } from "react";
import WorkflowDashboard from "./components/WorkflowDashboard";
import {
  checkService,
  disconnect,
  getAccount,
  type Account,
} from "./api";

type State =
  | Account
  | "checking"
  | "signed-out"
  | "unavailable";

function Service({
  name,
  online,
}: {
  name: string;
  online?: boolean;
}) {
  const label =
    online === undefined
      ? "Checking"
      : online
        ? "Online"
        : "Offline";

  return (
    <div className="service">
      {name}
      <span className={label.toLowerCase()}>{label}</span>
    </div>
  );
}

export default function App() {
  const [page, setPage] =
  useState<WorkspacePage>("workspace");
  const [account, setAccount] = useState<State>("checking");
  const [busy, setBusy] = useState(false);
  const [backend, setBackend] = useState<boolean>();
  const [database, setDatabase] = useState<boolean>();
  const [notice, setNotice] = useState("");

  const [callback] = useState(() =>
    new URLSearchParams(location.search).get("auth")
  );

  useEffect(() => {
    let active = true;

    const url = new URL(location.href);

    if (url.searchParams.has("auth")) {
      url.searchParams.delete("auth");
      history.replaceState(history.state, "", url);
    }

    checkService("/api/health", "ok").then(
      (ok) => active && setBackend(ok)
    );

    checkService("/api/ready", "ready").then(
      (ok) => active && setDatabase(ok)
    );

    // Only the backend response establishes account state.
    getAccount()
      .then((user) => {
        if (!active) return;

        setAccount(user ?? "signed-out");

        if (callback === "error") {
          setNotice(
            "Google sign-in did not finish. Review your account status and try again."
          );
        } else if (
          callback === "connected" &&
          !user?.connected
        ) {
          setNotice(
            "The server could not confirm a Google connection. Please reconnect."
          );
        }
      })
      .catch(() => {
        if (active) setAccount("unavailable");
      });

    function restore(event: PageTransitionEvent) {
      if (event.persisted) location.reload();
    }

    window.addEventListener("pageshow", restore);

    return () => {
      active = false;
      window.removeEventListener("pageshow", restore);
    };
  }, [callback]);

  async function handleDisconnect() {
    if (busy || typeof account === "string") return;

    if (
      !window.confirm(
        "Remove the Google credentials saved by WorkspaceAgent and sign out?"
      )
    ) {
      return;
    }

    setBusy(true);
    setNotice("");

    try {
      const result = await disconnect();

      if (result === "forbidden") {
        setAccount("unavailable");
        setNotice(
          "Security check failed. Refresh the page before trying again."
        );
      } else {
        setAccount("signed-out");

        setNotice(
          result === "done"
            ? "Disconnected from WorkspaceAgent."
            : "Your session expired. Sign in again to check your connection."
        );
      }
    } catch {
      setAccount("unavailable");
      setNotice(
        "We could not confirm disconnection. Refresh to check your account."
      );
    } finally {
      setBusy(false);
    }
  }
function handleReconnect(sheetWrite: boolean) {
  if (busy) return;

  if (!window.confirm(
    "Reconnect Google? Review outstanding actions first. " +
    "A successful reconnection invalidates the previous connection generation, " +
    "so saved workflows may need to be recreated.",
  )) return;

  location.assign(
    sheetWrite
      ? "/api/auth/google?sheet_write=true"
      : "/api/auth/google",
  );
}
  const handleAuthFailure = useCallback((status: 401 | 403) => {
  setAccount(status === 401 ? "signed-out" : "unavailable");

  setNotice(status === 401
    ? "Your session expired. Sign in again."
    : "Security check failed. Refresh the page.");
  }, []);
  
    const user = typeof account === "object" ? account : null;

  const accountPanel = (
    <section
      className={user?.connected ? "connected-account" : undefined}
      aria-labelledby="account"
      aria-busy={busy}
    >
      <p className="label">Google Workspace</p>

      {user?.connected ? (
        <h2 id="account">Account connected</h2>
      ) : (
        <h1 id="account">
          {account === "checking"
            ? "Checking your account…"
            : account === "unavailable"
              ? "Account status unavailable"
              : "Connect your account"}
        </h1>
      )}

      {!user?.connected && notice && (
        <p className="notice" role="status">
          {notice}
        </p>
      )}

      {user && <p className="email">{user.email}</p>}

      {account === "unavailable" && (
        <button onClick={() => location.reload()}>
          Refresh status
        </button>
      )}

      {(user || account === "signed-out") && (
        <>
          <p>
  WorkspaceAgent can read task spreadsheets, list meetings,
  check availability, create Gmail drafts and propose
  calendar changes. Spreadsheet write permission is optional,
  and external writes require approval.
</p>

          <p>
            Google grants broader permissions, including sending
            email. WorkspaceAgent has no email sending feature.
          </p>

          <div className="controls">
            {!user?.connected && !busy && (
              <>
  <a className="primary" href="/api/auth/google">
    {user
      ? "Reconnect Google account"
      : "Connect Google account"}
  </a>

  <a href="/api/auth/google?sheet_write=true">
    Connect with spreadsheet write access
  </a>
</>
            )}

            {user && (
              <button
                disabled={busy}
                onClick={handleDisconnect}
              >
                {busy ? "Disconnecting…" : "Disconnect"}
              </button>
            )}
          </div>

          {user && (
            <p className="fine">
              Disconnect removes credentials from WorkspaceAgent.
              To revoke access at Google, visit{" "}
              <a
                href="https://myaccount.google.com/connections"
                target="_blank"
                rel="noopener noreferrer"
              >
                Google Account connections
              </a>.
            </p>
          )}
        </>
      )}
    </section>
  );

  const serviceStatus = (
    <aside aria-label="System status">
      <Service name="FastAPI backend" online={backend} />
      <Service name="PostgreSQL database" online={database} />
    </aside>
  );

  if (user?.connected) {
    return (
      <WorkspaceShell
        page={page}
        onNavigate={setPage}
        email={user.email}
        disabled={busy}
      >
        {notice && (
          <p className="notice" role="status">
            {notice}
          </p>
        )}

       <div
  className="integration-hub"
  hidden={page !== "integrations"}
>
  {accountPanel}

  <IntegrationHub
  account={user}
  busy={busy}
  onReconnect={handleReconnect}
/>

  {serviceStatus}
</div>

        {!busy && (
          <WorkflowDashboard
  page={page}
  onOpenHistory={() => setPage("history")}
  onOpenWorkspace={() => setPage("workspace")}
  onAuthFailure={handleAuthFailure}
/>
        )}
      </WorkspaceShell>
    );
  }

  return (
    <main className="auth-screen">
      <header>
        <svg
          viewBox="0 0 32 36"
          width="32"
          height="36"
          aria-hidden="true"
        >
          <path d="M16 2 29 7v10q0 10-13 17Q3 27 3 17V7Z" />
          <path d="m10 17 4 4 8-9" />
        </svg>
        WorkspaceAgent
      </header>

      {accountPanel}
      {serviceStatus}
    </main>
  );
}