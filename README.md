# WorkspaceAgent

**A secure, tool-using AI agent for Google Workspace automation with human approval.**

WorkspaceAgent turns natural-language requests into real actions across Google Sheets, Gmail and Google Calendar. Unlike a basic chatbot or API connector, it can select tools dynamically, retrieve workspace data, analyse tasks, propose changes and execute approved actions through the official Google APIs.

The LLM proposes actions; the backend independently decides what is permitted. All external writes require explicit human approval.

**Live demo:** [workspaceagent.onrender.com](https://workspaceagent.onrender.com) · [Source code](https://github.com/tdk-netsec14/WorkspaceAgent)

## Live demo — reviewer access

> **Open [WorkspaceAgent](https://workspaceagent.onrender.com) and select Continue with Google.** The hosted review build supports sign-in with eligible Google accounts without a pre-registered test email or a private reviewer code. A second Google account that was not previously registered as a test user has successfully signed in.

### Important: Google OAuth verification warning

During sign-in, Google may display the screen shown in the demo screenshot: **“Google hasn't verified this app”**, with an option labeled **“Go to workspaceagent.onrender.com (unsafe)”** after expanding the advanced options.

This is Google's security warning for an application requesting sensitive or restricted permissions without completed OAuth verification. WorkspaceAgent is a limited-audience software engineering demonstration, not a Google-verified public service. The warning is real and should not be ignored.

1. Open the official deployment URL above and click **Continue with Google**.
2. Choose your own Google account. Prefer a dedicated test account with synthetic workspace data.
3. If Google's warning appears, read it, check the application address, developer identity and requested permissions, and decide whether you trust the application.
4. If you understand and accept the risks, Google may offer **Advanced** followed by **Go to workspaceagent.onrender.com (unsafe)**, as shown in the screenshot. Otherwise choose **Back to safety**.
5. Review the OAuth consent screen and grant only permissions you are comfortable granting. Spreadsheet write operations require the additional write permission.
6. Enter your workspace and try one of the sample requests below.

Some work or school accounts may block unverified applications entirely; this project does not bypass organization security controls. If you cannot sign in or the authorization limit is reached, contact the repository maintainer or use the recorded demonstration and local setup.

### Access policy and data handling

- The review deployment is intended for a small evaluation audience. Google may apply a lifetime limit of 100 new authorizations for unverified sensitive or restricted scopes.
- No advance email registration or reviewer passcode is needed in the enabled reviewer-access configuration. The deployment can be returned to single-account mode.
- Each user connects their own Google account. The backend scopes workflows, action approvals and integration credentials to the authenticated user.
- Connected Google accounts do not grant unlimited agent authority: every workflow has explicitly selected capabilities and resources, and external writes require separate approval.
- User requests and relevant tool results may be processed by the OpenAI API to perform the requested workflow. Workflow records, audit history and encrypted Google credentials are stored server-side. Use synthetic, non-confidential data for evaluation; review the application's privacy disclosures before granting access.
- Users can disconnect their integration from WorkspaceAgent and manage or revoke third-party Google access in [Google Account permissions](https://myaccount.google.com/connections).

Google's Gmail compose permission is classified as restricted and can authorize more than draft creation at the provider level. WorkspaceAgent's backend exposes draft creation only; it has no automatic email-sending tool. The application does not claim completed Google verification.

**Hosting note:** The first request may take longer if the Render service has been idle. Agent execution also depends on available OpenAI credits and provider quotas.

References: [Google OAuth audience and user cap](https://support.google.com/cloud/answer/15549945) · [Unverified app warnings](https://support.google.com/cloud/answer/7454865) · [Gmail API scopes](https://developers.google.com/workspace/gmail/api/auth/scopes) · [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy)

## Features

### Eight real Google Workspace operations

| Integration | Operation | Approval required |
| --- | --- | --- |
| Google Sheets | Read spreadsheet task data | No |
| Google Sheets | Add a new task | Yes |
| Google Sheets | Update an existing task's status | Yes |
| Gmail | Create an email draft | Yes |
| Google Calendar | Check availability | No |
| Google Calendar | List upcoming events | No |
| Google Calendar | Create a calendar event | Yes |
| Google Calendar | Reschedule an eligible existing event | Yes |

These are **eight real external operations: three read operations and five approval-gated writes**. They call the official Google APIs using the connected user's authorization. The agent also calculates task progress, completion percentage and overdue tasks using deterministic Python analysis of spreadsheet data.

### Application workspace

| Page | Capabilities |
| --- | --- |
| Home | Product overview and Google account sign-in |
| Workspace | Conversational request composer, flexible capability selection, resource permissions, Action Manifest confirmation, live tool activity, task analysis, calendar results and inline action review |
| Automations | Eleven reusable templates, template search and integration filters; prefill the request and capabilities for a new run |
| Approvals | Central inbox, exact action previews, confirmation, approve or reject independently, and synchronize action status with workflow history |
| History | Search, status filtering, pagination, past workflow results, action outcomes, activity history and recovery of uncertain actions |
| Integrations | Connect, reconnect or disconnect Google Workspace, inspect authorized capabilities, detect missing permissions and request optional Sheets write access |

The responsive interface includes clear loading, empty and error states. The execution timeline displays live activity, successful results, blocked or failed operations and pending approvals without treating a proposal as an executed action.

### Reusable automation templates

| Template | What it does |
| --- | --- |
| Task health report | Analyse completion and overdue tasks |
| Follow-up email | Propose a professional Gmail draft |
| Meeting planner | Find a free slot and propose a meeting |
| Project status email | Turn spreadsheet analysis into an email draft |
| Task review meeting | Combine task analysis and calendar planning |
| Meeting coordination | Propose an event and related draft |
| Project review pack | Analyse tasks, prepare a report and propose a meeting |
| Upcoming meetings | List events within a selected date range |
| Add a project task | Propose a new row with owner and deadline |
| Update task progress | Propose a status change for a matching task |
| Reschedule a meeting | Propose moving an eligible event while preserving its duration |

Templates are reusable starting points for user-triggered workflows, not unattended schedules.

## How it works

1. The user describes a task and confirms the resources and capabilities in an Action Manifest.
2. The agent uses native OpenAI function calling to select tools according to the request.
3. The backend validates every proposed tool call against its policy and validated arguments.
4. Permitted read operations execute; deterministic results are returned to the agent.
5. Write operations become stored, immutable action proposals instead of immediate API calls.
6. The user reviews the exact proposed changes and approves or rejects them.
7. The backend rechecks permissions and preconditions, claims the action and executes the approved payload.
8. Results and action outcomes are recorded in workflow history.

```mermaid
flowchart TD
    U[User] --> UI[React workspace]
    UI --> API[FastAPI]
    API --> A[Custom agent orchestrator]
    A <--> LLM[OpenAI Responses API]
    A --> P[Tool registry and policy engine]
    P --> R[Permitted read tools]
    P --> Q[Stored action proposals]
    Q --> H[Human review]
    H -->|Approve| E[Controlled action executor]
    H -->|Reject| DB[(PostgreSQL)]
    R --> G[Google Workspace APIs]
    E --> G
    API --> DB
    Q --> DB
    E --> DB
```

### Agent tools

| Tool | Responsibility |
| --- | --- |
| `read_sheet` | Retrieve permitted spreadsheet data |
| `analyse_tasks` | Calculate task statistics and overdue tasks |
| `check_availability` | Find an available calendar slot |
| `list_events` | Retrieve events within the permitted time window |
| `propose_draft` | Prepare a Gmail draft proposal |
| `propose_event` | Prepare a new calendar event proposal |
| `propose_add_task` | Prepare a spreadsheet task addition |
| `propose_update_task_status` | Prepare a task status change |
| `propose_reschedule_event` | Prepare a calendar rescheduling proposal |

The five proposal tools do not directly perform external writes. The additional tool, `analyse_tasks`, performs local deterministic analysis rather than another Google API operation.

## Security and reliability

| Control | Purpose |
| --- | --- |
| Google OAuth, state validation, PKCE and identity verification | Protect account connection and authentication |
| Encrypted credentials and server-managed sessions | Keep provider credentials outside the browser and agent context |
| CSRF protection and ownership checks | Protect authenticated operations |
| Action Manifest and deterministic policy engine | Restrict the tools, resources, recipients and time windows available to each workflow |
| Validated tool arguments | Reject malformed or unauthorized model-generated parameters |
| Prompt-injection defences | Treat retrieved content as untrusted data and enforce permissions outside the LLM |
| Immutable payloads and integrity hashes | Bind approval to the exact proposed action |
| Atomic claims and duplicate-action safeguards | Prevent replay and concurrent execution of the same approval |
| Execution-time precondition checks | Reduce the risk of approving stale spreadsheet or calendar changes |
| Recovery and reconciliation | Handle uncertain provider outcomes without blindly retrying writes |
| Sanitized audit records | Provide visibility into workflow and action outcomes |

These controls reduce risk; they do not eliminate prompt injection, guarantee exactly-once execution across external systems or provide a tamper-proof audit ledger. External resources can also change concurrently.

The Gmail implementation creates drafts only. It does not automatically send emails.

## Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | React, TypeScript, Vite |
| Backend | Python 3.12, FastAPI, Pydantic |
| Agent | OpenAI Responses API, native function calling, custom orchestration |
| Database | PostgreSQL, SQLAlchemy, Alembic |
| Integrations | Google OAuth 2.0 and official Google Workspace APIs |
| Testing | pytest, frontend TypeScript production build |
| Deployment | Docker, Render, managed PostgreSQL |

The agent is implemented without LangChain or MCP. Direct function calling and a custom registry keep the execution flow and authorization boundary explicit.

## Run locally

### Prerequisites

- Python 3.12
- Node.js 22.12 or later
- Docker Desktop or Docker Engine with Docker Compose
- Google Cloud project with the Sheets, Gmail and Calendar APIs enabled
- Google OAuth web application credentials and an approved test account
- OpenAI API key with available API credits

### 1. Clone the repository

```powershell
git clone https://github.com/tdk-netsec14/WorkspaceAgent.git
cd WorkspaceAgent
Copy-Item .env.example .env
```

### 2. Configure environment variables

Edit the root `.env` using `.env.example` and `backend/app/config.py` as the sources of truth.

| Variable | Purpose |
| --- | --- |
| `ENVIRONMENT` | `development` locally; `production` on Render |
| `POSTGRES_PASSWORD` | Password for the local Docker database |
| `DATABASE_URL` | PostgreSQL SQLAlchemy connection URL |
| `APP_ORIGIN` | Frontend origin; `http://localhost:5173` locally |
| `GOOGLE_REDIRECT_URI` | `http://localhost:5173/api/auth/callback` locally |
| `GOOGLE_CLIENT_ID` | OAuth web application client ID |
| `GOOGLE_CLIENT_SECRET` | OAuth web application client secret |
| `DEMO_ALLOWED_EMAIL` | Authorized demo account when reviewer access is disabled |
| `REVIEWER_ACCESS_ENABLED` | `false` by default; `true` enables other verified, supported Google accounts |
| `TOKEN_ENCRYPTION_KEY` | Persistent Fernet key for encrypting stored Google credentials |
| `OPENAI_API_KEY` | OpenAI API credential |
| `OPENAI_MODEL` | Model supported by the configured Responses API integration |

Use a local database URL matching the Docker Compose configuration. The local PostgreSQL service is exposed on port `5433` and uses the `ops` database.

For local development, keep `REVIEWER_ACCESS_ENABLED=false` and set `DEMO_ALLOWED_EMAIL` to your test account. Register the exact OAuth callback in Google Cloud and add the account to the test-user list if the OAuth app is in Testing mode.

Never commit real credentials or the local `.env` file.

### 3. Start PostgreSQL

From the repository root:

```powershell
docker compose up -d --wait db
docker compose ps
```

### 4. Start the backend

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
cd backend
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 5. Start the frontend

Open another terminal from the repository root:

```powershell
cd frontend
npm ci
npm run dev
```

Open [http://localhost:5173](http://localhost:5173). Vite proxies API requests to FastAPI during development.

## Try all eight real actions

Use a test spreadsheet with a tab named `Tasks` and the following columns:

| Task | Owner | Status | DueDate |
| --- | --- | --- | --- |
| Prepare project report | Alex | In progress | 2027-01-15 |
| Review documentation | Sam | Pending | 2027-01-18 |

Supported statuses: `Pending`, `In progress`, and `Completed`. Use `YYYY-MM-DD` dates and the supported range `Tasks!A1:D51`. Set one incomplete task's deadline to a past date to demonstrate overdue-task detection.

In the Workspace page, select the relevant capabilities, supply the resource details and confirm the Action Manifest. For write operations, inspect the complete proposed change and explicitly approve it.

| # | Try this request | Verify the result |
| --- | --- | --- |
| 1 | Read my task spreadsheet, identify overdue work and summarize progress. | Compare the task statistics with the spreadsheet. |
| 2 | Add a task named Security testing, assigned to Alex, with a specified due date. | Approve the proposal, then check the new row in Google Sheets. |
| 3 | Mark Review documentation as Completed. | Approve the proposal and check the updated status cell. |
| 4 | Draft a short project update for the permitted recipient. | Approve the proposal and open Gmail Drafts. No message is sent. |
| 5 | Find a free 30-minute slot tomorrow. | Review the returned available time within the confirmed window. |
| 6 | List my calendar events for the next seven days. | Compare with Google Calendar. |
| 7 | Find a free slot and propose a 30-minute Project Review meeting. | Approve the event and verify it in Google Calendar. |
| 8 | Move the eligible Project Review meeting to a specified available time. | Approve the exact change and verify the new time in Calendar. |

For the reschedule example, use an eligible event you created for testing and select the relevant listing and rescheduling windows.

### Combined workflow demonstration

> Analyse the task spreadsheet, identify overdue tasks, prepare a progress report email draft, and find a free 30-minute slot for a task review meeting.

Select Sheets, Gmail and Calendar, supply the permitted spreadsheet, recipient and time window, then confirm the permissions. The agent can retrieve and analyse data, find availability, propose a draft and propose an event in a single workflow. The two write actions remain pending until individually approved.

To demonstrate the safety controls, reject one pending proposal and confirm that no corresponding external change occurs. Approve the other and verify the provider-side result. Review workflow history to see the distinction between proposed, rejected and executed actions.

Always use test resources when demonstrating write actions.

## Testing and verification

**Latest confirmed backend test result: 478 passed**, including 11 new configurable reviewer-access tests. The earlier 467-test baseline also passed the frontend production build and live Google Sheets, Gmail, Calendar and OpenAI workflow checks. The hosted reviewer sign-in has been confirmed using a second Google account not previously registered as a test user. This does not claim that all post-deployment multi-user regression tests or a complete production security audit have been performed.

The tests cover authentication, manifests, policy enforcement, adversarial tool calls, approvals, payload tampering, ownership, duplicate execution, external failures and recovery. External writes are mocked in security regression tests.

To rerun the backend tests, start the local database and configure `TEST_DATABASE_URL` to point to a separate test database, never a development or production database. From `backend/` with the virtual environment active:

```powershell
python -m pytest -q -rs
```

From `frontend/`:

```powershell
npm ci
npm run build
```

Check the current commit again after changing access-control settings. The historical test count is not a claim that an untested production change passed.

## Deployment

WorkspaceAgent is deployed on Render as a Docker web service backed by PostgreSQL. The production image serves the React frontend and FastAPI backend from the same origin.

**Live application:** https://workspaceagent.onrender.com

Production configuration:

| Setting | Value |
| --- | --- |
| Repository | `tdk-netsec14/WorkspaceAgent` |
| Branch | `main` |
| Runtime | Docker |
| Root directory | Repository root |
| Health check path | `/api/ready` |
| Application origin | `https://workspaceagent.onrender.com` |
| Google OAuth callback | `https://workspaceagent.onrender.com/api/auth/callback` |
| Review deployment account setting | `REVIEWER_ACCESS_ENABLED=true` |

Deploy the PostgreSQL and web services in the same region. Configure the production secrets in Render, register the exact HTTPS callback in Google Cloud, and apply Alembic migrations before serving requests. Keep the credential encryption key persistent across deployments.

The readiness endpoint checks database connectivity. A successful readiness check alone does not verify Google authorization or LLM functionality; perform a separate smoke test with an eligible account. To restore restricted mode, set `REVIEWER_ACCESS_ENABLED=false`, retain your configured `DEMO_ALLOWED_EMAIL`, and redeploy.

See [Render environment configuration](https://render.com/docs/configure-environment-variables) and [health checks](https://render.com/docs/health-checks).

## Project structure

```text
WorkspaceAgent/
├── backend/
│   ├── app/
│   │   ├── agent/       # LLM client, registry and orchestration
│   │   ├── security/    # Manifest, policy, approvals and audit
│   │   ├── tools/       # Google integrations and task analysis
│   │   ├── auth.py      # OAuth and session management
│   │   ├── models.py    # Database models
│   │   └── workflows.py # Workflow and action APIs
│   ├── alembic/         # Database migrations
│   ├── tests/           # Backend tests
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/  # Workspace, approvals, history and integrations
│   │   ├── api.ts       # Validated frontend API client
│   │   └── types.ts     # Shared frontend contracts
│   └── package.json
├── docs/
├── .env.example
├── compose.yaml
├── Dockerfile
└── README.md
```

## Limitations and future improvements

- The hosted demo supports eligible reviewer sign-in but remains unverified by Google. Account policies, scope restrictions and authorization caps can prevent access.
- Spreadsheet operations use a bounded range and a defined task schema.
- Calendar rescheduling supports eligible events only.
- Provider quotas, token expiry, exhausted OpenAI credits and transient network or model failures can interrupt workflows.
- Concurrent external changes and uncertain provider responses may require manual review.
- Automation templates are reusable requests, not unattended scheduled workflows.

Future improvements include OAuth verification for broader access, stronger per-user usage limits, durable background workflow processing, expanded resource support and more recovery automation.

## Development approach

I built the project around a working agent and real workspace operations first, then added explicit policy checks, action-specific approval, failure recovery and a simpler interface. The main goal was to make the model useful without treating its output as trusted executable instructions. During development, OAuth restrictions, provider failures and uncertain write outcomes were practical challenges; the implementation uses independent validation, explicit error states and recovery rather than assuming every call succeeds.

## Author

Developed by [tdk-netsec14](https://github.com/tdk-netsec14) as a software engineering take-home project focused on secure, real-world tool use and human-controlled workspace automation.
