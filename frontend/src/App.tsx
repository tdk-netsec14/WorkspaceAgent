import { useEffect, useState } from "react";

type Status = "checking" | "online" | "offline";

async function checkService(
  path: string,
  expected: string,
  signal: AbortSignal
): Promise<Status> {
  try {
    const response = await fetch(path, {
      signal,
      cache: "no-store",
    });

    if (!response.ok) {
      return "offline";
    }

    const data = await response.json();

    return data.status === expected
      ? "online"
      : "offline";
  } catch {
    return "offline";
  }
}

export default function App() {
  const [backend, setBackend] = useState<Status>("checking");
  const [database, setDatabase] = useState<Status>("checking");

  useEffect(() => {
    const controller = new AbortController();

    checkService(
      "/api/health",
      "ok",
      controller.signal
    ).then((status) => {
      if (!controller.signal.aborted) {
        setBackend(status);
      }
    });

    checkService(
      "/api/ready",
      "ready",
      controller.signal
    ).then((status) => {
      if (!controller.signal.aborted) {
        setDatabase(status);
      }
    });

    return () => controller.abort();
  }, []);

  return (
    <main className="container">
      <header className="header">
        <span className="brand-label">
          SECURE WORKSPACE AUTOMATION
        </span>

        <h1>WorkspaceAgent<span>.</span></h1>

        <p>
          Secure, policy-driven AI automation
          with human approval.
        </p>
      </header>

      <section className="panel">
        <h2>System status</h2>

        <p className="subtitle">
          Infrastructure connectivity checks
        </p>

        <div className="status-row">
          <span>FastAPI Backend</span>
          <span className={`status ${backend}`}>
            {backend}
          </span>
        </div>

        <div className="status-row">
          <span>PostgreSQL Database</span>
          <span className={`status ${database}`}>
            {database}
          </span>
        </div>
      </section>

      <footer>
        WorkspaceAgent from v0.1.0 — Development environment
      </footer>
    </main>
  );
}