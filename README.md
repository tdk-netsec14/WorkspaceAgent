# WorkspaceAgent

**A secure, tool-using AI agent for Google Workspace automation with human-in-the-loop approvals.**

WorkspaceAgent turns natural-language requests into controlled workflows across Google Sheets, Gmail and Google Calendar. It combines LLM function calling with deterministic business logic, permission enforcement and explicit human approval before external writes.

## Features

| Integration | Capabilities |
| --- | --- |
| Google Sheets | Read task data, analyse progress and overdue tasks, add tasks and update task status |
| Gmail | Prepare and create email drafts after approval; no automatic email sending |
| Google Calendar | Check availability, list events, create meetings and reschedule eligible events |
| Workflow management | Review permissions, approve or reject actions, inspect history and recover uncertain operations |

The responsive React interface includes a conversational workspace, 11 reusable automation templates, an approval inbox, workflow history and integration management.

## Architecture

```mermaid
flowchart TD
    U[User] --> UI[React and TypeScript]
    UI --> API[FastAPI]
    API --> A[Agent orchestrator]
    A <--> LLM[OpenAI Responses API]
    A --> P[Tool registry and policy engine]
    P --> R[Read-only tools]
    P --> Q[Immutable action proposals]
    Q --> H[Human approval]
    H --> E[Controlled action executor]
    R --> G[Google Workspace APIs]
    E --> G
    API --> DB[(PostgreSQL)]
    Q --> DB
    E --> DB
```

The model plans and proposes actions through a restricted tool interface. The backend validates permissions and parameters, performs deterministic analysis and stores action proposals. External writes are executed by the backend only after explicit approval.

## Technology stack

| Layer | Technology |
| --- | --- |
| Frontend | React, TypeScript, Vite |
| Backend | Python 3.12, FastAPI, Pydantic |
| AI | OpenAI Responses API, native function calling |
| Database | PostgreSQL, SQLAlchemy, Alembic |
| Authentication | Google OAuth 2.0 |
| Testing | pytest, TypeScript production build |
| Infrastructure | Docker Compose for local database |

## Agent tools

| Tool | Purpose |
| --- | --- |
| `read_sheet` | Read permitted spreadsheet data |
| `analyse_tasks` | Calculate task statistics deterministically |
| `check_availability` | Find an available calendar slot |
| `list_events` | List events within the permitted window |
| `propose_draft` | Propose a Gmail draft |
| `propose_event` | Propose a calendar event |
| `propose_add_task` | Propose adding a spreadsheet task |
| `propose_update_task_status` | Propose updating a task status |
| `propose_reschedule_event` | Propose rescheduling an eligible event |

Proposal tools do not directly perform external writes.

## Security and reliability

- Google OAuth with state validation, PKCE and identity verification.
- Encrypted stored Google credentials and server-managed sessions.
- CSRF protection and ownership checks for protected operations.
- Explicit, per-workflow resource and capability permissions.
- Untrusted spreadsheet content is treated as data, not instructions.
- Immutable action payloads with integrity hashes and explicit approval.
- Atomic action claiming and duplicate-execution safeguards.
- Recovery and reconciliation for uncertain external operations rather than blind retries.
- Sanitized workflow and action audit records.
- Optional spreadsheet write permissions; no automatic email sending or guest invitations.

These controls reduce risk but do not guarantee exactly-once execution across external APIs or eliminate all prompt-injection risks. Calendar availability and spreadsheet preconditions can change concurrently. Audit records are not a tamper-proof ledger.

## Getting started

### Prerequisites

- Python 3.12
- Node.js 22 (22.12 or later recommended)
- Docker with Docker Compose
- Google Cloud project with Sheets, Gmail and Calendar APIs enabled
- Google OAuth web application credentials
- OpenAI API key with available credits

### 1. Clone the repository

```bash
git clone https://github.com/tdk-netsec14/WorkspaceAgent.git
cd WorkspaceAgent
```

### 2. Configure the environment

Use the repository's environment example, if present, and the settings defined in `backend/app/config.py` to configure your local `.env` file. Configure the database connection, OpenAI API key and model, Google OAuth credentials, callback URL, application origin and credential encryption key.

Never commit real credentials or share your `.env` file.

In Google Cloud, configure the OAuth consent screen and add your account as a test user if the application is in testing mode. Register the exact local callback URL used by the backend configuration. Enable only the required APIs and permissions.

### 3. Start PostgreSQL

From the repository root:

```powershell
docker compose up -d --wait db
```

### 4. Start the backend

Windows PowerShell, from the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
cd backend
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Use the dependency installation instructions in the repository if its dependency manifest differs from `requirements.txt`.

### 5. Start the frontend

Open a separate terminal from the repository root:

```powershell
cd frontend
npm ci
npm run dev
```

Open **http://localhost:5173**. Use the configured hostname consistently for OAuth and session security.

## Example workflow

1. Connect your Google account.
2. Enter a request or select an automation template.
3. Configure the permitted resources and review the requested capabilities.
4. Run the agent and inspect the results.
5. Review the exact payload of any proposed external action.
6. Approve or reject each proposal.
7. Inspect the recorded outcome in workflow history.

Example request:

> Analyse my project task spreadsheet, identify overdue tasks and prepare a progress report email draft for the permitted recipient.

For task workflows, use a spreadsheet tab named `Tasks` with the following columns:

| Task | Owner | Status | DueDate |
| --- | --- | --- | --- |
| Prepare project report | Alex | In progress | 2027-01-15 |
| Review documentation | Sam | Pending | 2027-01-18 |

The supported statuses are `Pending`, `In progress` and `Completed`. Use `YYYY-MM-DD` dates. The supported task range is `Tasks!A1:D51`.

## Testing

Configure `TEST_DATABASE_URL` to point to a dedicated test database, never the development or production database.

From the backend directory, with the virtual environment active:

```powershell
python -m pytest -q -rs
```

From the frontend directory:

```powershell
npm ci
npm run build
```

The previously verified development baseline was 467 passing backend tests. Run the suite again against the current commit before release.

## Project structure

```text
WorkspaceAgent/
├── backend/
│   ├── app/              # API, agent, policy and persistence
│   ├── alembic/          # Database migrations
│   └── tests/            # Backend tests
├── frontend/
│   ├── src/              # React application and components
│   └── package.json
├── docker-compose.yml    # Local infrastructure (see repository)
└── README.md
```

## Deployment status

Production deployment is pending. The intended architecture is a same-origin Docker web service serving the React frontend and FastAPI backend, backed by managed PostgreSQL on Render.

Production readiness includes HTTPS, secure cookies, production OAuth callback configuration, persistent encryption keys, database migrations, CI checks and live smoke tests. No public deployment URL is claimed yet.

## Limitations

- Gmail operations create drafts rather than sending messages.
- Spreadsheet task operations use a bounded range and supported task schema.
- Calendar rescheduling is restricted to eligible events.
- External API quotas, OAuth token expiry and model availability can affect execution.
- Uncertain provider outcomes may require manual inspection.

## Author

Developed by [tdk-netsec14](https://github.com/tdk-netsec14) as a software engineering project demonstrating secure agentic automation, full-stack development and human-in-the-loop execution.
