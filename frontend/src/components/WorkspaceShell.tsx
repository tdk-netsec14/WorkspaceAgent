import { useRef, useState, type ReactNode } from "react";
import { BrandMark, NavigationIcon } from "./WorkspaceIcons";

export type WorkspacePage =
  | "workspace"
  | "automations"
  | "history"
  | "approvals"
  | "integrations";

const pages: { id: WorkspacePage; label: string }[] = [
  { id: "workspace", label: "Workspace" },
  { id: "automations", label: "Automations" },
  { id: "approvals", label: "Approvals" },
  { id: "history", label: "History" },
  { id: "integrations", label: "Integrations" },
];

interface Props {
  page: WorkspacePage;
  onNavigate: (page: WorkspacePage) => void;
  onNewRequest: () => void;
  pendingCount: number | null;
  email: string;
  disabled?: boolean;
  children: ReactNode;
}

export default function WorkspaceShell({
  page, onNavigate, onNewRequest, pendingCount, email,
  disabled = false, children,
}: Props) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const mainRef = useRef<HTMLElement>(null);
  const title = pages.find(item => item.id === page)?.label;
  const countLabel =
    pendingCount === null || pendingCount === 0
      ? null
      : pendingCount >= 50 ? "50+" : String(pendingCount);

  function navigate(next: WorkspacePage) {
    if (disabled) return;
    setMenuOpen(false);
    onNavigate(next);
    mainRef.current?.focus();
    window.scrollTo(0, 0);
  }

  function toggleMenu() {
    if (!menuOpen) window.scrollTo(0, 0);
    setMenuOpen(open => !open);
  }

  function newRequest() {
    if (disabled) return;
    setMenuOpen(false);
    onNewRequest();
    mainRef.current?.focus();
    window.scrollTo(0, 0);
  }

  return (
    <div className="app-shell"
      onKeyDown={event => {
        if (event.key === "Escape" && menuOpen) {
          setMenuOpen(false);
          menuButton.current?.focus();
        }
      }}>
      <a className="skip-link" href="#workspace-main">Skip to main content</a>

      <header className="mobile-app-header">
        <button ref={menuButton} type="button" className="mobile-menu-toggle"
          aria-label={menuOpen ? "Close navigation" : "Open navigation"}
          aria-expanded={menuOpen} aria-controls="workspace-sidebar"
          onClick={toggleMenu}>
          <NavigationIcon name={menuOpen ? "close" : "menu"} />
        </button>
        <span className="mobile-app-brand">WorkspaceAgent</span>
        <button type="button" className="primary mobile-new-request"
          aria-label="New request" disabled={disabled} onClick={newRequest}>
          <NavigationIcon name="add" size={18} />
          <span>New</span>
        </button>
      </header>

      <div id="workspace-sidebar" className="app-sidebar" data-open={menuOpen}>
        <div className="sidebar-primary">
          <button type="button" className="workspace-brand" onClick={() => navigate("workspace")}
            aria-label="WorkspaceAgent home" disabled={disabled}>
            <BrandMark size={28} />
            <span>WorkspaceAgent</span>
          </button>

          <button type="button" className="primary sidebar-new-request"
            disabled={disabled} onClick={newRequest}>
            <NavigationIcon name="add" />
            New request
          </button>

          <nav className="workspace-nav" aria-label="Main navigation">
            {pages.map(item => (
              <button key={item.id} type="button"
                aria-current={page === item.id ? "page" : undefined}
                aria-describedby={item.id === "approvals" && countLabel
                  ? "sidebar-pending-description" : undefined}
                disabled={disabled} onClick={() => navigate(item.id)}>
                <NavigationIcon name={item.id} />
                <span>{item.label}</span>
                {item.id === "approvals" && countLabel && (
                  <span className="sidebar-approval-count" aria-hidden="true">{countLabel}</span>
                )}
              </button>
            ))}
          </nav>
          {countLabel && (
            <span id="sidebar-pending-description" className="shell-visually-hidden">
              {pendingCount !== null && pendingCount >= 50
                ? "At least 50 pending proposals"
                : `${pendingCount} pending proposal${pendingCount === 1 ? "" : "s"}`}
            </span>
          )}
        </div>

        <button type="button" className="sidebar-account"
          title={email} aria-label={`Manage Google connection for ${email}`}
          disabled={disabled} onClick={() => navigate("integrations")}>
          <span className="account-avatar" aria-hidden="true">
            {email.charAt(0).toUpperCase()}
          </span>
          <span className="sidebar-account-details">
            <span className="account-address">{email}</span>
            <span className="sidebar-connection">
              <span className="connection-dot" aria-hidden="true" />
              Google connected
            </span>
          </span>
        </button>
      </div>

      <main ref={mainRef} id="workspace-main" className="app-main" tabIndex={-1}>
        <div className="app-content">
          <h1 className={page === "workspace" ? "shell-visually-hidden" : "app-page-title"}>
            {title}
          </h1>
          {children}
        </div>
      </main>
    </div>
  );
}
