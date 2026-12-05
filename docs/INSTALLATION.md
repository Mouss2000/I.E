# Installing Gestion Labo on a Windows PC

This guide installs the real application: Docker containers, with the data in a native PostgreSQL 18 on Windows.
Follow the steps in order; each step ends with a check.

Written for: the person or coding agent doing the install (Windows 10/11, PowerShell).

There are two paths:

- **Path A, fresh install:** an empty application with the three presentation laboratories and their accounts, and no cases yet.
- **Path B, copy an existing installation:** the same data, accounts, passwords, files and AI helper as another PC.
  It needs a transfer folder made on the source PC, holding:
  - a `pg_dump -Fc` file of database `gestion_labo`;
  - `media.tgz`, the Docker volume `gestion-labo_prod_media`;
  - `runtime.tgz`, the Docker volume `gestion-labo_prod_runtime`, which includes the signing key;
  - a `SHA256SUMS.txt`.

  How to make it is in section 11.

## 0. Rules (read first)

- **Never print, log, commit or upload** `.env.prod`, the signing key, database dumps, volume archives or `.runtime/`.
  - Read the database password from `.env.prod` into a variable. Never echo it.
  - Use only true/false checks for keys.
- **Never run `docker compose down -v`** and never delete Docker volumes. They hold the uploaded files and the signing key.
- **Do not edit application data with SQL.** Use the application, or the restore commands below.
- **Run each step's check before going on.** If a check fails, stop and report the exact error message. Don't improvise a fix that deletes something.
- External e-mail and WhatsApp sending stay disabled (`EXTERNAL_DELIVERY_ENABLED=0`).
- `compose.demo.yml` and `compose.verify.yml` are the isolated **test** stack, used only by the automated tests. Do not use them for the real application.

## 1. Path B only: check the transfer folder

In PowerShell, in the transfer folder:

```powershell
Get-Content SHA256SUMS.txt | ForEach-Object {
  $hash, $name = $_ -split '\s+\*?', 2
  $ok = (Get-FileHash $name -Algorithm SHA256).Hash.ToLower() -eq $hash
  "$name : $ok"
}
```

**Check:** every line says `True`.

## 2. Install the software

1. **Git for Windows**: https://git-scm.com/download/win
2. **Docker Desktop**: https://www.docker.com/products/docker-desktop/
   - Accept WSL 2 when asked, restart Windows if asked, then open Docker Desktop once and wait for "Engine running".
3. **PostgreSQL 18** (EDB Windows installer): https://www.postgresql.org/download/windows/
   - Keep port **5432**.
   - The owner chooses the **superuser (`postgres`) password**. The agent must never see it or ask for it.
   - Stack Builder is not needed.

**Check:**
```powershell
git --version; docker version --format '{{.Server.Version}}'
Get-Service postgresql* | Select-Object Name, Status
```
Docker answers with a version, and the PostgreSQL service is `Running`.

Ports **28000**, **28080** and **5432** must be free:
`Get-NetTCPConnection -LocalPort 28000,28080 -ErrorAction SilentlyContinue` should return nothing.

## 3. Get the code and create `.env.prod`

```powershell
cd $HOME\Desktop
git clone https://github.com/Mouss2000/I.E.git GestionLabo
cd GestionLabo
Test-Path compose.prod.yml
```

**Check:** `True`.

Create `.env.prod` beside `compose.prod.yml`:

- **Path B:** copy the `.env.prod` of the source PC as it is. It holds the database password the dump expects.
- **Path A:** `Copy-Item .env.prod.example .env.prod`. Then **the owner** opens `.env.prod` in Notepad and fills in:
  - `POSTGRES_PASSWORD`: a new, long password for the database user;
  - `LLM_API_KEY`: a Groq key (free at https://console.groq.com), optional.

```powershell
git check-ignore .env.prod
```

**Check:** it prints `.env.prod`, which means git will never commit it.

## 4. Create the database user and database (the owner runs this)

This step needs the PostgreSQL superuser password, so **the owner runs it in their own PowerShell window** in the project folder. It reads the app password from `.env.prod` without showing it, then asks for the superuser password.

```powershell
$pw = ((Get-Content .env.prod | Where-Object { $_ -match '^POSTGRES_PASSWORD=' }) -replace '^POSTGRES_PASSWORD=', '').Trim().Replace("'", "''")
$psql = "C:\Program Files\PostgreSQL\18\bin\psql.exe"
& $psql -h 127.0.0.1 -U postgres -d postgres -v ON_ERROR_STOP=1 -c "CREATE ROLE gestion_labo LOGIN PASSWORD '$pw';" -c "CREATE DATABASE gestion_labo OWNER gestion_labo ENCODING 'UTF8' TEMPLATE template0;"
Remove-Variable pw
```

(If PostgreSQL was installed elsewhere, adjust `$psql`.)

**Check:** the output is `CREATE ROLE` then `CREATE DATABASE`.

## 5. Path B only: restore the data

Path A skips this step. In the project folder, this restores the dump through Docker, which also proves Docker can reach PostgreSQL:

```powershell
$transfer = "<transfer folder>"   # full path of the folder with the dump and the archives
docker run --rm --env-file .env.prod -v "${transfer}:/in:ro" postgres:18-alpine sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -h host.docker.internal -U gestion_labo -d gestion_labo --no-owner --exit-on-error /in/<the .dump file name> && echo RESTORE_OK'
```

**Check:** the last line is `RESTORE_OK`.

Troubleshooting:
- **`no pg_hba.conf entry for host "172.x.x.x"` or `"192.168.65.x"`.** Docker's address is not allowed yet.
  1. The owner adds these two lines at the end of `C:\Program Files\PostgreSQL\18\data\pg_hba.conf`:
     ```
     host  gestion_labo  gestion_labo  172.16.0.0/12    scram-sha-256
     host  gestion_labo  gestion_labo  192.168.65.0/24  scram-sha-256
     ```
  2. Restart the PostgreSQL service (`Restart-Service postgresql-x64-18`, as administrator).
  3. Then drop and recreate the database (step 4, `CREATE DATABASE` only) before retrying, so it starts empty.
- **`connection refused`.** In `postgresql.conf`, `listen_addresses` must be `'*'` (the installer default), and the service must be running.
- **`password authentication failed`.** The password in step 4 differs from `.env.prod`. Redo step 4 with `ALTER ROLE gestion_labo PASSWORD '…'` using the same reading method.

## 6. Build the app and restore the two volumes

Create the containers and volumes **without starting** them, so Compose owns the volumes:

```powershell
docker compose -f compose.prod.yml --env-file .env.prod build
docker compose -f compose.prod.yml --env-file .env.prod create
docker volume ls --format '{{.Name}}' | Select-String gestion-labo
```

**Check:** `gestion-labo_prod_media`, `gestion-labo_prod_runtime` and `gestion-labo_prod_redis` are listed. The first build takes about 5–10 minutes.

**Path B only:** restore the files into the empty volumes:

```powershell
docker run --rm -v gestion-labo_prod_media:/v -v "${transfer}:/in:ro" alpine sh -c 'tar xzf /in/media.tgz -C /v && find /v -type f | wc -l'
docker run --rm -v gestion-labo_prod_runtime:/v -v "${transfer}:/in:ro" alpine sh -c 'tar xzf /in/runtime.tgz -C /v && test -s /v/signing-key && echo SIGNING_KEY_OK'
```

**Check:** the first command prints the number of uploaded files (2,932 in the 5 Dec 2026 copy), and the second prints `SIGNING_KEY_OK`. Never print the key itself.

## 7. Start the app

```powershell
New-Item -ItemType Directory -Force .runtime\prod | Out-Null
docker compose -f compose.prod.yml --env-file .env.prod up -d
docker compose -f compose.prod.yml --env-file .env.prod ps
```

The one-shot `bootstrap` container applies any pending migrations and exits with code 0. It's safe on restored data and keeps the existing accounts and passwords.
On an **empty database (path A)**, it creates the three presentation labs (Oasis, Ain Sebaa, Anoual) with fictional staff and dentists. The one-time passwords of these accounts are written **only** to `.runtime\prod\prod-credentials.csv` (git-ignored). The owner opens that file; never print it.

**Check:**
- `backend` is `healthy`;
- `frontend`, `celery_worker`, `celery_beat` and `redis` are `Up`;
- `bootstrap` is `Exited (0)`.

If `bootstrap` failed, show its last log lines (`docker compose -f compose.prod.yml --env-file .env.prod logs bootstrap --tail 40`) and stop.

## 8. Verify

Same data:

```powershell
@'
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'cabinet_backend.settings'); django.setup()
from django_tenants.utils import schema_context
from customers.models import Client, PlatformAccount
from api.models import Prescription
print('active accounts', PlatformAccount.objects.filter(is_active=True).count())
for c in Client.objects.exclude(schema_name='public').order_by('schema_name'):
    with schema_context(c.schema_name):
        print(c.schema_name, 'cases', Prescription.objects.count())
'@ | docker exec -i -e PYTHONPATH=/app gestion-labo-backend-1 python -
```

Expected for path B with the 5 Dec 2026 copy (path A: 3 labs with 0 cases):

```
active accounts 40
ainsebaa cases 1000
anoual cases 1000
oasis cases 1000
```

AI helper key loaded (true/false only):

```powershell
docker exec gestion-labo-backend-1 python -c "import os;k=os.environ.get('LLM_API_KEY','').strip();print('LLM key set:',bool(k),'| starts with gsk_:',k.startswith('gsk_'))"
```

Expected: `LLM key set: True | starts with gsk_: True`.

Lab list is not public (expected `401`):

```powershell
try { (Invoke-WebRequest http://127.0.0.1:28000/platform/laboratories/ -UseBasicParsing).StatusCode } catch { [int]$_.Exception.Response.StatusCode }
```

## 9. Hand over to the owner for a manual check

The owner opens **http://localhost:28080** and checks:
1. Login works: path B with the usual e-mail (or identifier) and password; path A with an account from `.runtime\prod\prod-credentials.csv`. The person must choose a new password at first login.
2. Path B: a case opens, and its photo or attachment displays (this proves the media files were restored).
3. "Assistant IA" (top right) answers "Quels dossiers sont en retard ?". If it says "ne répond pas", the network may block `api.groq.com`; try a phone hotspot.
4. Planning → Replanifier finishes in about 10–15 seconds.

## 10. Daily use

- Start: `docker compose -f compose.prod.yml --env-file .env.prod start`
- Stop: `docker compose -f compose.prod.yml --env-file .env.prod stop` (never `down -v`)
- Backup before any change:
  ```powershell
  docker run --rm --env-file .env.prod -v "$HOME\GestionLabo-snapshots:/out" postgres:18-alpine sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h host.docker.internal -U gestion_labo -d gestion_labo -Fc -f /out/gestion_labo-$(date +%Y%m%d-%H%M).dump'
  ```
- **Use only one PC for the demo.** The two copies don't sync, so changes made on one PC don't appear on the other.

## 11. Make a transfer folder on the source PC (for path B)

On the PC that runs the application, in its project folder (the app may stay running):

```powershell
$out = "$HOME\GestionLabo-transfer"; New-Item -ItemType Directory -Force $out | Out-Null
$name = "gestion_labo-$(Get-Date -Format yyyyMMdd-HHmm)-transfer.dump"
docker run --rm --env-file .env.prod -v "${out}:/out" postgres:18-alpine sh -c ('PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h host.docker.internal -U gestion_labo -d gestion_labo -Fc -f /out/' + $name)
docker run --rm -v gestion-labo_prod_media:/v:ro -v "${out}:/out" alpine tar czf /out/media.tgz -C /v .
docker run --rm -v gestion-labo_prod_runtime:/v:ro -v "${out}:/out" alpine tar czf /out/runtime.tgz -C /v .
Get-ChildItem $out -File | Where-Object Name -ne SHA256SUMS.txt | ForEach-Object { "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower()) *$($_.Name)" } | Set-Content "$out\SHA256SUMS.txt"
```

Then:
1. Add the source PC's `.env.prod` to the folder yourself.
2. Copy the folder with a USB stick, not a messaging app or cloud drive.
3. Delete the copy from the stick afterwards.

The copy is a snapshot. Data entered later on the source PC is not in it, and the two PCs never sync.
