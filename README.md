# Gestion Labo

**Gestion pour les laboratoires de prothèses dentaires.**

Gestion Labo connects dental laboratories, dental practices and couriers to follow prosthesis orders from prescription to fabrication, delivery and monthly billing.
Each laboratory has its own isolated database schema. The interface is in French, and amounts are in Moroccan dirhams (MAD).
The project was previously called **Cabinet 2.0**, and some directory names keep that name.

## Install

Follow **[docs/INSTALLATION.md](docs/INSTALLATION.md)**. It covers a fresh install, or a copy of an existing installation, on Windows. In short, the application runs:

- in Docker, with `compose.prod.yml`;
- with its data in a native PostgreSQL 18 database, `gestion_labo`;
- with its settings in a git-ignored `.env.prod` (template: [`.env.prod.example`](.env.prod.example)).

```powershell
docker compose -f compose.prod.yml --env-file .env.prod up -d --build
```

Then open **http://localhost:28080**.

`compose.demo.yml` and `compose.verify.yml` are only the isolated stack used by the automated tests (see Verification). They are not the real application.

## Features

| Area | Current frontend functionality |
| --- | --- |
| Laboratory workspace | Personal **À faire** queue, one shared case workspace, server-defined stages, alerts on the landing page and responsive navigation |
| Dentist portal | **Mes commandes** with stage progress and expected delivery date; teeth selected on an FDI chart with per-tooth function, form, shade and material (optional copy to all teeth); verified clinic selection; disinfection confirmation; actual STL upload with upload-retry recovery; Fonction / Forme / Teinte (VITA) dropdowns with "Autre…"; QR label download after submission |
| Fabrication | Shared workflow specification and command handlers; physical/digital/model/quality inspections, private evidence, design approval, pause/resume and documented rework; design upload and production-lot creation inside the case action; complete delivery note (contents, dates, lot, signatures) |
| Courier portal | Signed QR pickup, laboratory deposit and checkout; delivery confirmation using the entered four-digit PIN; the QR can be imported from a label image (decoded offline in the browser) |
| Stocks et lots | **Matériaux** and **Stock** tabs; material catalogue, stock balances, usage/restock movements, compensating corrections and linked production lots |
| Finance | Delivery-month statements, invoices, credits, immutable payments and reversals, receivables aging and exact decimal MAD totals; **Commandes livrées** table (work, service, amount, status, total) with the current month preselected |
| Management | Live operations/finance dashboard, provisional capacity preview and laboratory identity on new documents; interactive charts (Recharts 3.10.1, MIT, bundled offline) with hover tooltips, data tables and click-through on the dashboard, billing and planning load |
| Personnel (manager only) | One team view built on the planner's own data: contract, start date, seniority, presence today, skills, weekly load, diplomas/certifications (record only, no document) with renewal warnings; "Qui peut faire cette tâche ?" skill filter; one-step **Nouveau collaborateur** (identity, contract, hours, skills, certifications). An expired certification warns but never blocks the planner |
| Team coverage (Step 8.11) | Secondary posts per person (main post + extra production posts) used by permissions, work queue and planner; manager-only reassignment suggestions with one-click reassign and absence declaration; manager intervention recorded with its reason; short technician workspace (À faire, Mon planning, Commandes) |
| Diagnostic technique | Under Configuration (manager): failed or pending background jobs by default, durable retry and message-delivery reconciliation |
| Assistant IA | Read-only AI helper (Groq, OpenAI-compatible API) answering from the lab's own data: case status, history search, late cases, team load, billing; manager-only personnel, certifications, equipment/stock and configuration. A replan is only proposed and runs after the manager clicks. Isolated per laboratory |
| Administration | Password-based accounts, laboratory assignments, workstation roles and session-expiry handling. Sign-in asks only for an e-mail (or identifier) and a password; the account opens the right space and laboratory, and the signed-out page lists no laboratories or roles |

The site and browser tab share the teal tooth logo. Animations include tooth reveals and page transitions, with support for `prefers-reduced-motion`.

Quantity entry and display use **at most two decimal places**. Existing database precision is retained until a value is edited. The FDI tooth chart only selects teeth for a prescription; it does not generate clinical diagnoses.

### Business rules

- **Standard J+4:** normal delivery service.
- **Express J+2:** a **30% surcharge**, calculated by the server.
- **J+1:** requires a **manual laboratory urgency quote** before production.
- **Monthly statements:** group cases delivered during the month using the **Africa/Casablanca** calendar.
- **External email/WhatsApp delivery:** disabled by default until explicitly configured.

## Business rules

- **Standard J+4:** normal delivery service.
- **Express J+2:** a **30% surcharge**, calculated by the server.
- **J+1:** requires a **manual laboratory urgency quote** before production.
- **Monthly statements:** group the cases delivered during the month, using the **Africa/Casablanca** calendar.
- **External e-mail/WhatsApp sending:** disabled (`EXTERNAL_DELIVERY_ENABLED=0`). WhatsApp messages are click-to-chat links that a person sends.

## Technology stack

| Component | Technologies |
| --- | --- |
| Frontend | React 19, Vite 8, Tailwind CSS 4, Lucide React, Axios |
| Backend | Django, Django REST Framework, django-tenants, django-cors-headers |
| Database | PostgreSQL with laboratory-specific tenant schemas |
| Background processing | Celery worker, Celery Beat and Redis |
| Documents | ReportLab, QR codes and private file storage |
| AI helper | Groq free tier (`openai/gpt-oss-120b`), called from the backend with read-only tools; the key stays on the server |
| Frontend verification | Node test runner, Playwright/Chromium and Oxlint |

Backend versions are pinned in [`cabinet_backend/requirements.txt`](cabinet_backend/requirements.txt). Frontend dependencies and commands are defined in [`cabinet_frontend/package.json`](cabinet_frontend/package.json) and its lockfile.

## Verification

Frontend, from `cabinet_frontend` (the browser tests mock the API and need no database):

```powershell
npm.cmd test
npx.cmd playwright install chromium
npm.cmd run test:browser
npm.cmd run lint
npm.cmd run build
```

Backend, on the isolated verification stack. It has its own database and volumes, and never touches the real application:

```powershell
docker compose -p cabinet-ui-verification -f compose.demo.yml -f compose.verify.yml up -d --build backend
docker exec cabinet-ui-verification-backend-1 python manage.py test api customers --noinput
docker compose -p cabinet-ui-verification -f compose.demo.yml -f compose.verify.yml stop
```

Dated results (backend 292 tests, unit 63, browser 122, load test with 1,000 cases per laboratory) are in [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md).

## Project structure

```text
|-- cabinet_backend/      # Django apps, tenant migrations, Celery tasks, AI helper (api/assistant.py)
|-- cabinet_frontend/     # React portals, API clients, unit and browser tests
|-- docs/                 # Installation, user guide, workflow, planning, inventory, billing, test results
|-- compose.prod.yml      # The real application
|-- compose.demo.yml      # Isolated stack for automated tests
|-- compose.verify.yml    # Verification override for that stack
|-- .env.prod.example     # Template for the git-ignored .env.prod
`-- README.md
```

## Data and privacy

`.env.prod`, `.runtime/`, `private_media/`, database dumps and generated builds are git-ignored. A clone holds no data, uploaded files, passwords or signing key; to copy an installation, see section 11 of the installation guide.
Patient references are entered by the laboratory (for example `PAT-4829`), and the AI helper only receives these references, never patient names.

## Documentation

See the [documentation index](docs/README.md). Start with the [French user guide](docs/GUIDE_UTILISATEUR.md) for each role.
