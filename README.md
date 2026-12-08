# SQL Query Agent

Ask a question in plain English, inspect the answer and its source SQL, and explore the results as a table or interactive chart. The starter database represents a retailer selling across Indian states, with revenue and spend measured in whole rupees (INR).

## Features

- **Natural Language to SQL**: Powered by Groq (`llama-3.3-70b-versatile` with automatic fallbacks to `openai/gpt-oss-120b` and `llama-3.1-8b-instant`) using a multi-step tool-calling loop (`list_tables`, `describe_table`, `run_sql`, up to 8 rounds per turn).
- **Strict Read-Only Safety**:
  - `sqlglot` AST validation allows only single `SELECT` / `WITH ... SELECT` / set-operation queries (max 16,000 characters), strips comments, blocks DML/DDL and vendor directives (`PRAGMA`, `ATTACH`, `COPY`, `INTO`, etc.), and restricts SQL functions to an analytics allowlist.
  - Upfront refusal of write-intent prompts (`DELETE`, `DROP`, `TRUNCATE`, `INSERT`, `ALTER`, `UPDATE`).
  - SQLite opens in `mode=ro` with `PRAGMA query_only=ON` and a 5-second timeout.
  - PostgreSQL and MySQL enforce read-only transactions and 5-second statement timeouts; remote PostgreSQL hosts default to `sslmode=require`.
- **User Accounts & Saved Connections**:
  - Sign up / sign in with `scrypt`-hashed passwords and 7-day HMAC-SHA256 bearer tokens.
  - Per-user isolated database engines (up to 64 active engines with LRU eviction and 30-minute idle auto-disconnect).
  - Previously connected databases (up to 10 recent entries) are stored with authenticated encryption (`enc:v1:` derived from `AUTH_SECRET`) for quick reconnection from the sidebar.
- **Multi-Database Support**: Connect to SQLite, PostgreSQL (including Neon and Supabase), or MySQL 8 via connection URL, or upload a `.sqlite` / `.db` file (up to 25 MB) directly from the UI.
- **File & Image Attachments**: Attach up to 5 files per message — text/data files (`.csv`, `.tsv`, `.json`, `.txt`, `.md`, `.sql`, `.log`, `.yaml`, `.yml`, `.xml` up to 1 MB, 24,000 characters read) or images (`PNG`, `JPG`, `WEBP`, `GIF` up to 4 MB, including clipboard paste) analyzed with Groq Vision (`meta-llama/llama-4-scout-17b-16e-instruct` with fallback to `meta-llama/llama-4-maverick-17b-128e-instruct`).
- **Interactive React UI**:
  - Landing page (`HomePage`), authentication view (`AuthPage`), resizable sidebar (220–520 px, persisted in `localStorage`), and per-user chat history (`localStorage`, up to 30 conversations).
  - Automatic Recharts visualization (`BarChart` for categorical results, `LineChart` for `YYYY-MM` / `YYYY-MM-DD` date series) with a table toggle and **Show SQL** drawer.
  - Live schema inspector modal (`SchemaModal`), connection modal with Supabase/Neon/MySQL/SQLite presets and read-only role SQL helper (`ConnectDbModal`), profile modal (`ProfileModal`), and **How to use & works** guide (`HowItWorksModal`).

## Project Structure

```text
SQL-Query-Agent/
├── Dockerfile                   # Multi-stage build (Node 22 frontend + Python 3.12 backend)
├── docker-compose.yml           # Hardened local container setup (read-only rootfs, cap_drop ALL)
├── render.yaml                  # Render deployment configuration
├── neon.ts                      # Neon branching configuration
├── package.json                 # Root Neon config dependencies (@neon/config, @neon/env)
├── .github/workflows/verify.yml # CI: backend tests, frontend tests/build/Playwright, Docker smoke test
└── sql-agent/
    ├── backend/
    │   ├── app/
    │   │   ├── main.py          # FastAPI routes, CORS, security headers, concurrency semaphore, static UI
    │   │   ├── agent.py         # Groq tool-calling loop, vision extraction, LRU session history
    │   │   ├── auth.py          # User signup/login, HMAC tokens, encrypted saved DB history
    │   │   ├── config.py        # Environment loading (.env & .env.local) & validation
    │   │   ├── db.py            # Per-user read-only SQLAlchemy engines, SQLite uploads, idle expiry
    │   │   ├── safety.py        # sqlglot AST validation & analytics function allowlist
    │   │   └── tools.py         # Schema inspection, sample rows, and 100-row capped query runner
    │   ├── seed_db.py           # Seeds retail.sqlite (or PostgreSQL) with sample retail data
    │   ├── test_agent.py        # Backend unit & API test suite
    │   ├── requirements.txt
    │   └── .env.example
    └── frontend/
        ├── src/
        │   ├── App.jsx          # Workspace state, auth lifecycle, modal & chat orchestration
        │   ├── api.js           # Fetch client for /api/* endpoints with Bearer token & keepalive
        │   ├── chart.js         # Chart spec detection for 2-column categorical/date results
        │   ├── format.js        # Value & INR currency formatting helpers
        │   ├── main.jsx         # React entry point
        │   ├── styles.css       # Application & Tailwind styles
        │   └── components/      # AuthPage, HomePage, Sidebar, Chat, MessageBubble, ResultChart,
        │                        # ResultTable, ConnectDbModal, SchemaModal, ProfileModal, HowItWorksModal
        ├── test/
        │   ├── chart.test.js    # Chart detection unit tests
        │   └── browser.test.js  # Playwright end-to-end browser tests
        ├── index.html
        ├── package.json
        ├── tailwind.config.js
        ├── postcss.config.js
        └── vite.config.js
```

## Run Locally

Use Python 3.10 or newer, Node.js 22.12 or newer, and two terminals. The commands below assume you start at the repository root.

### 1. Backend

```powershell
cd sql-agent/backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python seed_db.py
```

On macOS or Linux, use `python3 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt`, `cp .env.example .env`, and `.venv/bin/python seed_db.py`.

Sign in to the [Groq console](https://console.groq.com/keys), create an API key, and set `GROQ_API_KEY` in `sql-agent/backend/.env`. Keep credentials out of Vite settings.

| Backend setting | Default or example | Notes |
|---|---|---|
| `GROQ_API_KEY` | Your Groq project key | Required in production and for live queries |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Primary tool-calling model |
| `GROQ_VISION_MODEL` | `meta-llama/llama-4-scout-17b-16e-instruct` | Used when images are attached |
| `DB_URL` | `sqlite:///retail.sqlite` | Also checks `DATABASE_URL_POOLED` and `DATABASE_URL` |
| `DATABASE_URL_UNPOOLED` | Optional | Optional unpooled Postgres URL |
| `FRONTEND_ORIGIN` | `http://localhost:5173` | Comma-separated allowed CORS origins (empty in production by default) |
| `APP_ENV` | `development` | `development` or `production` (disables `/openapi.json` in production) |
| `AUTH_SECRET` | Auto-generated if unset | Set a stable secret in production to keep tokens & saved DB encryption valid across restarts |
| `AUTH_DB_URL` | Uses `DB_URL` (if Postgres) or temp SQLite | Optional dedicated database for `users` and `saved_databases` |

Start the backend:

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

On macOS or Linux use `.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`.

### 2. Frontend

In a second terminal:

```sh
cd sql-agent/frontend
npm ci
npm run dev
```

Open **http://localhost:5173**. Vite proxies `/api` requests to FastAPI on port `8000`. For a production build, run `npm run build`; FastAPI automatically serves `sql-agent/frontend/dist` (or `static/` in Docker) when present.

Restart the backend after changing environment settings. The seed script preserves an existing database; a fresh seed creates **18 customers**, **8 products**, **360 orders**, and corresponding `order_items` from January of the previous year through today.

## Docker Startup

With Docker installed and `sql-agent/backend/.env` configured, run from the repository root:

```sh
docker compose up --build
```

Open **http://localhost:8000**. The multi-stage `Dockerfile` builds the React app (`node:22-alpine`), bundles it into `static/` served by FastAPI (`python:3.12-slim`), and seeds `retail.sqlite` during the build. `docker-compose.yml` runs the container with `read_only: true`, `/tmp` tmpfs, `no-new-privileges:true`, and `cap_drop: ALL`. To use an existing SQLite file in the container, mount it read-only and set `DB_URL` to its container path.

## Architecture

```text
 React UI  ──(Bearer token + question/files)──►  FastAPI (/api/chat)
                                                        │
                                                        ▼
                                            Groq LLM (tools + schema)
                                                        │
                                     "run_sql: SELECT ..."
                                                        │
                                                        ▼
                                       sqlglot AST validation (safety.py)
                                                        │
                                                        ▼
                                     Read-only SQLAlchemy connection (db.py)
                                                        │
                                                        ▼
                                   Up to 100 rows returned to Groq & browser
```

- `app/main.py` enforces security headers (`X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, and `Cache-Control: no-store` on `/api/*`) and limits concurrent chat executions with `BoundedSemaphore(4)`.
- `app/agent.py` sends the question, conversation context, compact schema, SQL dialect, current date, and three tool definitions (`list_tables`, `describe_table`, `run_sql`) on each completion, allowing up to 8 completion rounds per turn.
- In-memory history retains up to 8 exchanges (16 messages) per session across up to 100 LRU sessions in one server process and is cleared by **New chat**. Keep Uvicorn on 1 worker so in-memory sessions stay consistent.
- `app/tools.py` lists tables/views (across non-system schemas in PostgreSQL), describes columns/keys with up to 3 sample rows, and executes validated SQL capped at 100 rows. Table descriptions, sample values, and result rows are transmitted to Groq; connect only datasets appropriate for that disclosure.

### Why Tool-Calling SQL Agent Instead of RAG?

This project uses a **schema-grounded tool-calling SQL agent** rather than vector-based RAG (Retrieval-Augmented Generation):

- **Exact analytics**: Aggregations (`SUM`, `COUNT`, `AVG`, `GROUP BY`, joins, and date filters) are computed directly by SQLite, PostgreSQL, or MySQL instead of being approximated from chunked text.
- **Zero indexing lag**: Connecting a new database URL or uploading a `.sqlite` file works immediately without building or syncing vector embeddings.
- **Full verifiability**: Every answer backed by data exposes the exact `sql_used` alongside the returned rows and charts.
- **When RAG applies**: Vector retrieval is suited for unstructured documents or massive schemas (hundreds of tables) where a hybrid **Schema RAG + SQL tool-calling** layer can pre-filter relevant tables before running `run_sql`.

## Example Questions

1. How many customers do we have?
2. Top 5 customers by total spend.
3. Only show customers from Tamil Nadu. *(Ask immediately after question 2.)*
4. Revenue by month this year.
5. Which product category sold the most units?
6. What was the average order value in rupees for each state?

For monthly revenue, the agent returns a chronological `YYYY-MM` label and numeric revenue. The UI automatically charts two-column categorical or date series and provides a table toggle plus **Show SQL**.

## Switching Databases

Set `DB_URL` in the backend environment (or connect directly in the UI via **Connect database**).

| Database | `DB_URL` example | Account requirements |
|---|---|---|
| SQLite | `sqlite:///retail.sqlite` | Readable existing file. Relative paths resolve from `sql-agent/backend/`. |
| PostgreSQL | `postgresql+psycopg2://sql_agent_reader:PASSWORD@HOST:5432/analytics` | Dedicated login with `CONNECT`, schema `USAGE`, and `SELECT` on approved tables. |
| MySQL 8 | `mysql+pymysql://sql_agent_reader:PASSWORD@HOST:3306/analytics` | Dedicated login with `SELECT` on approved tables in the selected database. |

Use a least-privileged reader account with no administrative, file, write, or privileged routine grants. URL-encode special characters in credentials, and use TLS (`sslmode=require`) for remote databases. When deploying to Render via `render.yaml`, configure `GROQ_API_KEY`, `DB_URL`, and `AUTH_SECRET` in the Render dashboard.

## API Reference

All endpoints except `/api/health`, `/api/ready`, `/api/auth/signup`, and `/api/auth/login` require an `Authorization: Bearer <token>` header.

| Endpoint | Description |
|---|---|
| `POST /api/auth/signup` | Register with `name`, `email`, `password`; returns `{token, user}`. |
| `POST /api/auth/login` | Sign in with `email`, `password`; returns `{token, user}`. |
| `GET /api/auth/me` | Validate token and return current `user`. |
| `GET /api/health` | Server liveness check (`{"status": "ok"}`). |
| `GET /api/ready` | Readiness check (verifies `GROQ_API_KEY` and SQLite connectivity without calling Groq). |
| `GET /api/schema` | Returns `tables` (columns, types, keys) and `db` status for the active connection. |
| `GET /api/db` | Returns active `db` connection metadata. |
| `POST /api/db/connect` | Connect to a PostgreSQL, MySQL, or SQLite URL (`db_url`, optional `password`, `verify_password`). |
| `POST /api/db/upload` | Upload a base64-encoded SQLite file (`filename`, `data_base64`, max 25 MB). |
| `POST /api/db/reset` | Restore the default configured `DB_URL`. |
| `POST /api/db/disconnect` | Disconnect the active user database engine. |
| `GET /api/db/history` | List saved database connections for the signed-in user (up to 10 recent entries). |
| `POST /api/db/reconnect/{item_id}` | Reconnect to a saved database (verifying password if applicable). |
| `POST /api/db/history/{item_id}/delete` | Remove a saved database from history. |
| `POST /api/chat` | Send `{"session_id": "...", "message": "...", "attachments": [...]}`. Returns `answer`, `columns`, `rows`, `sql_used`, and `truncated`. |
| `POST /api/reset` | Send `{"session_id": "..."}` to clear in-memory conversation history. |

## Tests & Release Checks

### Backend tests

From `sql-agent/backend`:

```powershell
.\.venv\Scripts\python -m unittest -v test_agent
```

### Frontend & Browser tests

From `sql-agent/frontend`:

```sh
npm ci
npm test
npm run build
node --test test/browser.test.js
```

`test/browser.test.js` uses Playwright with Chrome/Chromium to exercise the compiled app against deterministic API responses. The GitHub Actions workflow (`.github/workflows/verify.yml`) runs backend tests, frontend tests/build/browser checks, and a Docker container smoke test.
