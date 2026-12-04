# Gestion Labo on this PC (real application)

The application runs in Docker; its data lives in the Windows PostgreSQL 18 service (`postgresql-x64-18`, port 5432), database `gestion_labo`. The test demo (`compose.demo.yml`, ports 18080/18000) is separate and unchanged.

| Part | Where |
|---|---|
| Data (cases, staff, invoices, audit trail) | Windows PostgreSQL, database `gestion_labo` |
| Interface | Docker, http://localhost:28080 |
| API | Docker, http://localhost:28000 |
| Background work (planning, PDFs) | Docker: Celery worker and beat, with Redis |
| Uploaded files (scans, photos, PDFs) | Docker volume `gestion-labo_prod_media` |

## Prerequisites

- PostgreSQL service running (it starts with Windows).
- Docker Desktop running.
- `.env.prod` in the project folder, containing `POSTGRES_PASSWORD=...` for the `gestion_labo` user. Git ignores this file; never share it.

## Start, stop, status

```powershell
cd "C:\Users\SetupGame\OneDrive\Desktop\I.E\Soutenance\Projet Innov"
docker compose -f compose.prod.yml up -d          # start (first time: creates tables and the 3 labs)
docker compose -f compose.prod.yml ps             # status
docker compose -f compose.prod.yml stop           # stop, keeps everything
```

Never use `down -v`, which deletes the uploaded files.

## Accounts

The first start created 40 accounts:
- 1 administrator;
- per lab (Labo Oasis, Labo Ain Sebaa, Labo Anoual): 10 staff and 3 dentists.

Each account has its own password, written once to `.runtime\prod\prod-credentials.csv`. The file is private and ignored by git: open it yourself, hand each person their password, then ask them to change it with **Mon compte → Changer mon mot de passe**.

All people, practices, addresses and emails (`@….example`) are fictional, and no email can be sent. Starting again never changes existing accounts or passwords.

To sign in, open http://localhost:28080, choose the space (Laboratoire, Dentiste, Coursier or Administration) and, for staff, the laboratory. Enter the full name exactly as in the credentials file.

## Backup and restore

```powershell
docker run --rm --env-file .env.prod -v "C:/Users/SetupGame/GestionLabo-snapshots/gestion_labo:/backup" postgres:18-alpine sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h host.docker.internal -U gestion_labo -Fc -f "/backup/gestion_labo-$(date +%Y%m%d-%H%M).dump" gestion_labo'
```

Take a backup before each presentation and after important changes. To restore, use `pg_restore` into an empty `gestion_labo` database, after stopping the application. Also keep the `gestion-labo_prod_media` volume, which holds the uploaded files.

## Showing it to someone elsewhere

Only `localhost` works for now. Opening it to other devices (domain + Cloudflare Tunnel) needs:
- the domain;
- `TENANT_DOMAIN_SUFFIX` changed in `compose.prod.yml`, so new labs get the right address;
- an HTTPS rebuild of the interface.
