import LandingPage, { ConnectionScreen } from "./components/LandingPage";
import IntegrationHub from "./components/IntegrationHub";
import WorkspaceShell, {
  type WorkspacePage,
} from "./components/WorkspaceShell";
import { useCallback, useEffect, useRef, useState } from "react";
import WorkflowDashboard, { type WorkflowDashboardHandle } from "./components/WorkflowDashboard";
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
  const [page, setPage] = useState<WorkspacePage>("workspace");
  const dashboardRef = useRef<WorkflowDashboardHandle>(null);
  const [pendingCount, setPendingCount] = useState<number | null>(null);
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
      sheetWrite ? "/api/auth/google?sheet_write=true" : "/api/auth/google",
    );
  }

  const handleAuthFailure = useCallback((status: 401 | 403) => {
    setAccount(status === 401 ? "signed-out" : "unavailable");
    setNotice(status === 401
      ? "Your session expired. Sign in again."
      : "Security check failed. Refresh the page.");
  }, []);

  const user = typeof account === "object" ? account : null;

  if (account === "signed-out") {
    return <LandingPage notice={notice} />;
  }

  if (!user?.connected) {
    return (
      <ConnectionScreen
        state={
          account === "checking"
            ? "checking"
            : account === "unavailable"
              ? "unavailable"
              : "disconnected"
        }
        notice={notice}
        email={user?.email}
        busy={busy}
        onRefresh={() => location.reload()}
        onReconnect={handleReconnect}
        onDisconnect={handleDisconnect}
      />
    );
  }

  return (
    <WorkspaceShell
      page={page}
      onNavigate={setPage}
      onNewRequest={() => dashboardRef.current?.startNewRequest()}
      pendingCount={pendingCount}
      email={user.email}
      disabled={busy}
    >
      {notice && (
        <p className="notice" role="status">
          {notice}
        </p>
      )}

      <div className="integration-hub" hidden={page !== "integrations"}>
        <section className="connected-account" aria-labelledby="account" aria-busy={busy}>
          <p className="label">Google Workspace</p>
          <h2 id="account">Account connected</h2>
          <p className="email">{user.email}</p>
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
            <button disabled={busy} onClick={handleDisconnect}>
              {busy ? "Disconnecting…" : "Disconnect"}
            </button>
          </div>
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
        </section>

        <IntegrationHub
          account={user}
          busy={busy}
          onReconnect={handleReconnect}
        />

        <aside aria-label="System status">
          <Service name="FastAPI backend" online={backend} />
          <Service name="PostgreSQL database" online={database} />
        </aside>
      </div>

      {!busy && (
        <WorkflowDashboard
          dashboardRef={dashboardRef}
          onPendingCountChange={setPendingCount}
          page={page}
          onOpenHistory={() => setPage("history")}
          onOpenWorkspace={() => setPage("workspace")}
          onAuthFailure={handleAuthFailure}
        />
      )}
    </WorkspaceShell>
  );
}
