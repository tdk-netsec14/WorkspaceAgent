import type { ReactNode } from "react";

export type WorkspacePage =
  | "workspace"
  | "automations"
  | "history"
  | "approvals"
  | "integrations";

const pages: {
  id: WorkspacePage;
  label: string;
}[] = [
  { id: "workspace", label: "Workspace" },
  { id: "automations", label: "Automations" },
  { id: "history", label: "History" },
  { id: "approvals", label: "Approvals" },
  { id: "integrations", label: "Integrations" },
];

interface Props {
  page: WorkspacePage;
  onNavigate: (page: WorkspacePage) => void;
  email: string;
  disabled?: boolean;
  children: ReactNode;
}

export default function WorkspaceShell({
  page,
  onNavigate,
  email,
  disabled = false,
  children,
}: Props) {
  const title = pages.find(item => item.id === page)?.label;

  return (
    <div className="app-shell">
        <a className="skip-link" href="#workspace-main">
  Skip to main content
</a>
      <div className="app-sidebar">
        <div className="workspace-brand">
          <svg
            viewBox="0 0 32 36"
            width="28"
            height="32"
            aria-hidden="true"
          >
            <path d="M16 2 29 7v10q0 10-13 17Q3 27 3 17V7Z" />
            <path d="m10 17 4 4 8-9" />
          </svg>
          <span>WorkspaceAgent</span>
        </div>

        <nav
          className="workspace-nav"
          aria-label="Main navigation"
        >
          {pages.map(item => (
            <button
              key={item.id}
              type="button"
              aria-current={
                page === item.id ? "page" : undefined
              }
              disabled={disabled}
              onClick={() => onNavigate(item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>

        <div className="sidebar-connection">
          <span
            className="connection-dot"
            aria-hidden="true"
          />
          Google connected
        </div>
      </div>

      <main
  id="workspace-main"
  className="app-main"
  tabIndex={-1}
>
        <header className="app-topbar">
          <h1>{title}</h1>

          <div className="topbar-account">
            <span
              className="account-avatar"
              aria-hidden="true"
            >
              {email.charAt(0).toUpperCase()}
            </span>
            <span className="account-address" title={email}>
  {email}
</span>
          </div>
        </header>

        <div className="app-content">{children}</div>
      </main>
    </div>
  );
}