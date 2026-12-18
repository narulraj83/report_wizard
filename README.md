# CLMS Dynamic Report Wizard

An AI-assisted, metadata-driven report builder for a **Contract Labour Management System (CLMS)**.
Business users design, preview, save, share, schedule and export reports across contractors, licences,
employees, work orders, attendance, payroll, statutory compliance and violations, without writing SQL.

| Layer    | Technology |
|----------|------------|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, shadcn-style UI (Radix), TanStack Table and Query, React Hook Form + Zod, React Router, Recharts, dnd-kit |
| Backend  | Python 3.11, FastAPI, SQLAlchemy 2, Pydantic 2, Alembic, pandas, openpyxl, ReportLab, APScheduler, JWT |
| Database | SQLite (foreign keys enforced, WAL mode) managed through Alembic migrations |
| AI       | Any OpenAI-compatible Chat Completions API (JSON mode), or the built-in rule engine when no key is configured |

---

## 1. Quick start

Prerequisites: **Python 3.11+** and **Node.js 18+**.

```bash
# --- backend ---
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env
python -m app.utils.init_db       # runs Alembic migrations and loads the demo data
uvicorn app.main:app --reload --port 8000

# --- frontend (second terminal) ---
cd frontend
npm install
npm run dev                       # http://localhost:5173  (proxies /api to :8000)
```

If port 8000 is taken, start the backend on another port (e.g. `--port 8001`) and point the frontend at it:
`API_PROXY_TARGET=http://127.0.0.1:8001 npm run dev` (PowerShell: `$env:API_PROXY_TARGET="http://127.0.0.1:8001"; npm run dev`).

Open http://localhost:5173 and sign in with one of the demo accounts:

| Username          | Password      | Role            | Data scope |
|-------------------|---------------|-----------------|------------|
| `admin`           | `Admin@123`   | ADMIN           | All data |
| `designer`        | `Designer@123`| REPORT_DESIGNER | All data, including sensitive fields |
| `madurai.manager` | `Manager@123` | MANAGER         | Madurai unit only |
| `viewer`          | `Viewer@123`  | VIEWER          | One legal entity; can only run reports |

The demo passwords are for local evaluation only. Change or disable these accounts before any shared deployment.

**Single-port mode:** after `npm run build`, the FastAPI app serves `frontend/dist` itself, so
`uvicorn app.main:app --port 8000` alone serves the full application at http://localhost:8000.

Interactive API docs are available at http://localhost:8000/docs.

### Database commands

```bash
python -m app.utils.init_db             # migrate and seed (idempotent: existing data is kept)
python -m app.utils.init_db --reset     # drop the database file, re-migrate and re-seed
python -m app.utils.init_db --no-history  # seed without sample execution history
alembic upgrade head                    # migrations only
alembic revision --autogenerate -m "…"  # new migration after model changes
```

Sample data is generated relative to **today's date**, so expiry, attendance-gap and "this month" reports
always contain meaningful rows. The demo organisation is the fictitious "Sunrise Industries Group": 3 legal
entities, 6 units, 14 contractors, about 470 employees, about 20k attendance rows, payroll, compliance records and violations.

---

## 2. Configuration (`backend/.env`)

All settings are read from environment variables or `.env`. API keys are never hard-coded. See
[`backend/.env.example`](backend/.env.example) for the complete list.

| Variable | Purpose |
|----------|---------|
| `DATABASE_URL` | SQLite file (default `storage/clms_reports.db`) |
| `JWT_SECRET_KEY` | **Must be changed** outside development |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Token lifetime |
| `CORS_ORIGINS` | Allowed frontend origins |
| `EXPORT_DIR`, `EXPORT_CHUNK_SIZE` | Export folder; exports larger than the chunk size run in the background |
| `AI_PROVIDER` | `rules` (default, no key needed) or `openai` |
| `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_MODEL` | Any OpenAI-compatible endpoint, including Azure, a local gateway or vLLM |
| `SCHEDULER_ENABLED`, `SCHEDULER_POLL_SECONDS`, `SCHEDULE_MAX_RETRIES` | Report scheduler |
| `SMTP_*` | Email delivery. When `SMTP_HOST` is empty, emails are written as `.eml` files to `storage/outbox/` |
| `COMPANY_NAME` | Shown in export headers |

### AI provider

* `AI_PROVIDER=rules` works offline. A deterministic natural-language parser maps phrases such as
  *"unit-wise contractor-wise employee count"*, *"licences expiring within 30 days"*,
  *"employees from Trichy unit who joined after January 2026"* or *"employees with more than 16 overtime hours this month"*
  to report configurations.
* `AI_PROVIDER=openai` with `OPENAI_API_KEY` set sends the **approved field catalogue** (never the database schema)
  to the LLM and asks for a JSON report configuration. If the LLM fails or times out, the rule engine takes over.

In both modes the output is a `ReportConfig` JSON that passes through the same validator as manually built reports.
Invalid output is repaired once or rejected. The AI never produces or executes SQL, and nothing runs until the user
confirms the proposal in the wizard.

---

## 3. Features

### Six-step Report Wizard
1. **Report information**: name, description, category, module, type (Tabular, Grouped, Summary, Chart), visibility, owner.
2. **Field selection**: search, category filter, select all / clear all, drag-and-drop ordering, and per-column heading, width, alignment, default value and hide/show.
3. **Filter builder**: all 15 operators (equals, not equals, contains, does not contain, starts with, ends with,
   greater/less than, ≥, ≤, between, in list, not in list, is empty, is not empty), AND/OR logic, nested groups, date pickers,
   relative dates (`today`, `month start`, `today+30` and so on), multi-select lookups from master data, numeric ranges and null checks.
   It also includes a natural-language filter box ("employees in Trichy who joined this year"); proposed conditions are applied only after confirmation.
4. **Grouping and sorting**: up to 5 group levels, multi-column sort, and a subtotal toggle.
5. **Aggregation and summary**: COUNT, DISTINCT COUNT, SUM, AVG, MIN, MAX; detail or summary output; HAVING conditions; grand total; bar, line, pie or KPI chart.
6. **Preview and save**: server-side pagination, search and column sort, grouped rows with subtotals and a grand total, refresh, Save, Save as new, Duplicate, Save draft, and export to Excel, PDF or CSV.

The wizard blocks **Next** until the current step is valid. Before preview it runs server-side validation.

### Report management
* **My Reports, Shared Reports and Report Templates** (12 ready-made CLMS templates), plus favourites.
* Run, edit, customise a copy, duplicate, delete (soft delete), share with users (view, edit, execute, export or schedule rights), and schedule.
* Reports can define parameters (`@param:key` values in filters), which are prompted for at run time.
* **Execution history** records every preview, execution, export and scheduled run with status, row count, duration and errors.

### Templates
Contractor Employee Details · Contractor Licence Expiry · Unit-wise Manpower Summary · Department-wise Employee Summary ·
Daily Attendance Summary · Monthly Attendance Summary · Overtime Analysis · Contractor-wise Wage Summary ·
Pending Compliance Report · Statutory Violation Report · Work Order Expiry Report · Contractor Performance Report.

### AI features
| Feature | Where | Notes |
|---------|-------|-------|
| Natural-language report generator | AI Assistant, Dashboard | Shows the proposed config with an explanation; *Confirm & open in wizard* |
| Conversational assistant | AI Assistant, side panel in the wizard | Aware of the current config; can modify it ("add basic wage", "group by unit") |
| AI result summary | Preview and report viewer | Computed with pandas from the **actual validated result**, then narrated |
| Anomaly review | AI Assistant | 11 checks, including duplicate employee codes, expired licences, overtime outliers, wage discrepancies and attendance gaps. Findings are shown as **items to review**, not confirmed violations |
| Recommendations | Dashboard, AI Assistant | Based on role, recent and popular reports, and templates |
| Natural-language filter builder | Wizard step 3 | Returns filter conditions for confirmation |

Every AI request and response is stored in `report_ai_history`.

### Exports
* **Excel**: title, company, generated-by and timestamp, applied filters, styled header, frozen panes, group header, subtotal and grand-total rows, number and date formats.
* **PDF**: landscape A4 with header and footer, "Page x of y", repeating table headers, and grouped output with subtotals.
* **CSV**: UTF-8 with BOM, so Excel opens it correctly.
* Exports run synchronously when small. Large exports are **streamed in chunks in a background job**; the UI polls and downloads the file when it is ready.

### Scheduling
Daily, weekly, monthly or custom cron schedules, delivering Excel, PDF or CSV attachments by email.
APScheduler polls the persistent `report_schedule` table. Each due run is **claimed atomically** (conditional
`UPDATE` with a lock token), so a schedule never runs twice, even with several workers. Failed runs retry with
back-off up to `max_retries`, and every attempt is logged. Schedules can be paused, resumed, edited or run on demand.

---

## 4. Security model

* **No SQL from clients or AI.** The frontend and the AI send only `ReportConfig` JSON that references field keys from
  the metadata registry. `query_builder.validate_config` rejects unknown modules, fields, operators, aggregations,
  joins and malformed values before any query is built. Queries are built with SQLAlchemy Core and use bound parameters only.
* **Approved joins only.** Joins come from `report_join_master` and only tables in an allow-list are reachable.
  Computed fields come from a fixed expression registry.
* **No schema exposure.** Metadata endpoints return field keys, labels and types, never table or column names.
* **Authentication:** JWT bearer tokens and PBKDF2 password hashing.
* **Authorisation, enforced in the backend:**
  * Role permissions (`report.create / execute / export / schedule / share`, `ai.use`, `admin`).
  * Report ownership and per-user share rights.
  * Sensitive fields (PAN, UAN, mobile, email) are hidden and rejected for users without `field.sensitive`.
  * **Hierarchical data scope** (Group → Legal Entity → Unit → Contractor) is AND-ed into every query, including previews, exports, schedules, AI summaries, anomaly checks and lookup values.
* Export downloads are restricted to the requesting user, with a path-traversal guard.

---

## 5. Tests

```bash
cd backend  && .venv\Scripts\python -m pytest -q     # 102 tests: query builder, security/scope, API, exports, scheduler, AI
cd frontend && npm test                               # 18 tests: wizard flow, filters, grouping, aggregation, preview, save, export, AI
cd frontend && npm run typecheck && npm run build
```

The backend tests run against a fresh temporary database that is migrated and seeded for the session.

---

## 6. Project structure

```
clms_dynamic_report/
├── backend/
│   ├── app/
│   │   ├── main.py                 FastAPI app, lifespan (scheduler), error handlers, SPA hosting
│   │   ├── core/                   config, database (engine, audit mixin), security (JWT, roles, scope)
│   │   ├── models/                 CLMS business tables + 15 report tables + exports
│   │   ├── schemas/                ReportConfig (canonical report JSON) and API schemas
│   │   ├── api/endpoints/          auth, metadata, reports, schedules, exports, ai, admin
│   │   ├── services/               metadata, query_builder, filter, report, export, scheduler,
│   │   │                           ai_report, nl_parser, anomaly
│   │   ├── utils/                  metadata definitions, seed data, init_db
│   │   └── tests/                  pytest suite
│   ├── migrations/                 Alembic environment and versions
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   └── src/
│       ├── components/ui           shadcn-style primitives
│       ├── components/wizard       Stepper and the six wizard steps
│       ├── components/report       ResultGrid, ReportChart, ExportMenu, Share and Schedule dialogs
│       ├── components/ai           Generator, chat, summary, anomaly panels
│       ├── pages/ layouts/ hooks/ services/ types/ utils/
│       └── __tests__/              Vitest + Testing Library
├── storage/                        SQLite database and email outbox
├── exports/                        generated export files
└── docs/                           architecture, API and metadata guides
```

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/API.md](docs/API.md), [docs/METADATA.md](docs/METADATA.md).
