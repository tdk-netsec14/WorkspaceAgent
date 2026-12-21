import { BrandMark, GoogleSignInIcon, ProductIcon, type WorkspaceProduct } from "./WorkspaceIcons";
import "../landing.css";

const SIGN_IN = "/api/auth/google";
const SIGN_IN_WRITE = "/api/auth/google?sheet_write=true";

const capabilities: { product: WorkspaceProduct; title: string; text: string }[] = [
  {
    product: "sheets",
    title: "Google Sheets",
    text: "Read trackers, analyse completion and overdue tasks, and propose new rows or status updates.",
  },
  {
    product: "gmail",
    title: "Gmail",
    text: "Prepare clear status updates and follow-up drafts tailored to your spreadsheet data, ready for approval.",
  },
  {
    product: "calendar",
    title: "Google Calendar",
    text: "Check availability, list upcoming meetings, and propose new events or reschedules.",
  },
];

const examples = [
  {
    label: "Sheets + Gmail",
    title: "Find overdue tasks and draft a team update.",
    text: "WorkspaceAgent reads your tracker, highlights blockers, and prepares a Gmail draft for your review.",
  },
  {
    label: "Calendar",
    title: "Check my Thursday afternoon and schedule a 30-minute review.",
    text: "Checks your calendar within the selected window and proposes an available slot before creating the meeting.",
  },
  {
    label: "Sheets",
    title: "Mark the API migration task as completed.",
    text: "Locates the task and shows a before-and-after status comparison for your confirmation.",
  },
];

function SignInLink({ compact = false }: { compact?: boolean }) {
  return (
    <a className={`primary landing-sign-in${compact ? " landing-sign-in-compact" : ""}`}
      href={SIGN_IN} aria-label="Continue with Google">
      <GoogleSignInIcon size={compact ? 14 : 18} />
      <span className="landing-sign-in-full">Continue with Google</span>
      {compact && <span className="landing-sign-in-short" aria-hidden="true">Sign in</span>}
    </a>
  );
}

function PublicHeader({ showSignIn = true }: { showSignIn?: boolean }) {
  return (
    <header className="landing-header">
      <div className="landing-container landing-header-inner">
        <a href="#top" className="landing-brand" aria-label="WorkspaceAgent home">
          <BrandMark size={24} />
          <span>WorkspaceAgent</span>
        </a>
        {showSignIn && (
          <>
            <nav aria-label="Primary navigation" className="landing-nav">
              <a href="#capabilities">Capabilities</a>
              <a href="#examples">Examples</a>
              <a href="#human-control">Human control</a>
            </nav>
            <SignInLink compact />
          </>
        )}
      </div>
    </header>
  );
}

function DemoPreview() {
  return (
    <figure className="landing-preview">
      <figcaption>Example workspace</figcaption>
      <div className="landing-preview-card landing-preview-prompt">
        <span className="landing-demo-avatar" aria-hidden="true">SL</span>
        <p>Check Q4 Launch Tracker for overdue tasks and draft an update for Maya.</p>
      </div>
      <div className="landing-preview-card">
        <div className="landing-preview-heading">
          <span className="landing-icon-label"><ProductIcon product="sheets" size={16} /> Q4 Launch Tracker</span>
          <span className="landing-overdue">3 overdue</span>
        </div>
        <dl className="landing-preview-metrics">
          <div><dt>Total</dt><dd>18</dd></div>
          <div><dt>Done</dt><dd className="landing-metric-success">12</dd></div>
          <div><dt>Rate</dt><dd>67%</dd></div>
        </dl>
      </div>
      <article className="landing-preview-card">
        <div className="landing-preview-heading">
          <span className="landing-draft-title"><ProductIcon product="gmail" size={16} /> Gmail draft ready for review</span>
          <span className="landing-pending">Awaiting approval</span>
        </div>
        <p className="landing-preview-subject">To: maya@example.com · Subject: Q4 Launch Tracker — 3 overdue items</p>
        {/* These are illustrative labels, not approval controls. */}
        <div className="landing-preview-actions" aria-hidden="true">
          <span>Reject</span>
          <span>Approve draft</span>
        </div>
      </article>
    </figure>
  );
}

export default function LandingPage({ notice }: { notice?: string }) {
  return (
    <div className="landing-page" id="top">
      <a className="skip-link" href="#landing-main">Skip to main content</a>
      <PublicHeader />
      <main id="landing-main" className="landing-main" tabIndex={-1}>
        {notice && <div className="landing-container"><p className="landing-notice" role="status">{notice}</p></div>}
        <section aria-labelledby="landing-heading" className="landing-container landing-hero">
          <div className="landing-hero-copy">
            <h1 id="landing-heading">Your Google Workspace, one conversation away.</h1>
            <p>Analyse spreadsheets, prepare emails and manage meetings with an AI assistant that asks before making changes.</p>
            <div className="landing-hero-actions">
              <SignInLink />
              <a href="#capabilities" className="landing-secondary">Explore capabilities</a>
            </div>
          </div>
          <DemoPreview />
        </section>

        <section id="capabilities" aria-labelledby="capabilities-heading" className="landing-container landing-section">
          <div className="landing-capabilities">
            <div className="landing-capabilities-intro">
              <h2 id="capabilities-heading">What you can do with Google Workspace</h2>
              <p>Combine spreadsheets, email, and calendar in a single plain-English request.</p>
            </div>
            <div className="landing-capability-grid">
              {capabilities.map(item => (
                <article className="landing-capability-card" key={item.product} id={`capability-${item.product}`}>
                  <div className="landing-capability-title">
                    <h3 className="landing-brackets">{item.title}</h3>
                    <ProductIcon product={item.product} />
                  </div>
                  <p>{item.text}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section id="examples" aria-labelledby="examples-heading" className="landing-container landing-section">
          <h2 id="examples-heading">Example requests</h2>
          <div className="landing-example-grid">
            {examples.map(example => (
              <article className="landing-example-card" key={example.title}>
                <div>
                  <span className="landing-example-category">{example.label}</span>
                  <h3>“{example.title}”</h3>
                </div>
                <p>{example.text}</p>
              </article>
            ))}
          </div>
        </section>

        <section id="human-control" aria-labelledby="control-heading" className="landing-container landing-section">
          <div className="landing-control-panel">
            <div>
              <p className="landing-brackets landing-control-label">Human-in-the-loop</p>
              <h2 id="control-heading">Read within your permissions. Approve every change.</h2>
              <p>WorkspaceAgent retrieves and analyses permitted information directly. Before creating a Gmail draft, scheduling or moving a meeting, or modifying a spreadsheet, it prepares a proposal and waits for your explicit approval.</p>
              <p className="landing-control-note">WorkspaceAgent creates email drafts and never sends emails.</p>
            </div>
            <div className="landing-control-actions">
              <SignInLink />
              <a href={SIGN_IN_WRITE} className="landing-optional-link">Connect with spreadsheet write access</a>
            </div>
          </div>
        </section>
      </main>
      <footer className="landing-container landing-footer">
        <div className="landing-footer-inner">
          <div className="landing-footer-grid">
            <div>
              <h3>Product</h3>
              <a href="#capabilities">Capabilities</a>
              <a href="#examples">Examples</a>
              <a href="#human-control">Human control</a>
            </div>
            <div>
              <h3>Integrations</h3>
              <a href="#capability-sheets">Google Sheets</a>
              <a href="#capability-gmail">Gmail</a>
              <a href="#capability-calendar">Google Calendar</a>
            </div>
            <div>
              <h3>Account</h3>
              <a href={SIGN_IN}>Sign in</a>
              <a href="https://myaccount.google.com/connections"
                target="_blank" rel="noopener noreferrer">Google Account connections</a>
            </div>
          </div>
          <div className="landing-footer-end">
            <a className="landing-footer-brand" href="#top">WorkspaceAgent</a>
            <small>© {new Date().getFullYear()} WorkspaceAgent</small>
          </div>
        </div>
      </footer>
    </div>
  );
}

interface ConnectionScreenProps {
  state: "checking" | "unavailable" | "disconnected";
  notice?: string;
  email?: string;
  busy: boolean;
  onRefresh: () => void;
  onReconnect: (sheetWrite: boolean) => void;
  onDisconnect: () => void;
}

export function ConnectionScreen({
  state, notice, email, busy, onRefresh, onReconnect, onDisconnect,
}: ConnectionScreenProps) {
  return (
    <div className="landing-page" id="top">
      <PublicHeader showSignIn={false} />
      <main className="landing-connection-main">
        <section className="landing-connection-card" aria-labelledby="connection-heading"
          aria-busy={busy || state === "checking"}>
          {state === "checking" ? (
            <>
              <span className="landing-spinner" aria-hidden="true" />
              <h1 id="connection-heading">Checking your account…</h1>
              <p role="status">Getting your workspace ready.</p>
            </>
          ) : state === "unavailable" ? (
            <>
              <h1 id="connection-heading">Account status unavailable</h1>
              <p role="status">{notice || "We couldn't confirm your account. Refresh to try again."}</p>
              <button className="primary" onClick={onRefresh}>Refresh status</button>
            </>
          ) : (
            <>
              <h1 id="connection-heading">Reconnect Google Workspace</h1>
              {email && <p className="landing-connection-email">{email}</p>}
              {notice && <p className="landing-notice" role="status">{notice}</p>}
              <p>Reconnect your Google account to continue using WorkspaceAgent.</p>
              <div className="landing-connection-actions">
                <button className="primary" disabled={busy} onClick={() => onReconnect(false)}>
                  <GoogleSignInIcon /> Reconnect Google account
                </button>
                <button disabled={busy} onClick={() => onReconnect(true)}>
                  Reconnect with spreadsheet write access
                </button>
                <button disabled={busy} onClick={onDisconnect}>
                  {busy ? "Disconnecting…" : "Disconnect and sign out"}
                </button>
              </div>
              <p className="landing-control-note">Disconnect removes credentials from WorkspaceAgent. To revoke access at Google, open <a href="https://myaccount.google.com/connections" target="_blank" rel="noopener noreferrer">Google Account connections</a>.</p>
            </>
          )}
        </section>
      </main>
    </div>
  );
}
