# Installer Gestion Labo sur un nouveau PC (Windows)

Durée : environ 30 minutes, dont une partie de téléchargement.

L’application tourne dans Docker. Ses données sont dans **PostgreSQL installé sur le PC**.

## 1. Logiciels à installer

| Logiciel | Où le trouver | Remarque |
|---|---|---|
| Git | https://git-scm.com/download/win | Options par défaut |
| Docker Desktop | https://www.docker.com/products/docker-desktop/ | Accepter WSL 2 si demandé, puis redémarrer le PC |
| PostgreSQL 18 | https://www.postgresql.org/download/windows/ | Garder le port **5432**, cocher **pgAdmin 4**, noter le mot de passe de l’utilisateur `postgres` |

Python et Node.js ne sont pas nécessaires : Docker s’en charge.

Lancez Docker Desktop et attendez qu’il indique **Engine running**.

## 2. Récupérer le projet

Dans PowerShell :

```powershell
cd ([Environment]::GetFolderPath('Desktop'))   # Bureau, y compris s'il est synchronise avec OneDrive
git clone https://github.com/Mouss2000/I.E.git
cd I.E
```

## 3. Créer la base de données

1. Ouvrez **pgAdmin 4** et connectez-vous au serveur avec le mot de passe `postgres`.
2. Dépliez **Databases**, cliquez une fois sur **postgres**, puis **Tools → Query Tool**.
3. Collez les deux lignes, remplacez `choisir-un-mot-de-passe` (lettres, chiffres et tirets), puis appuyez sur **F5** :

```sql
CREATE ROLE gestion_labo LOGIN PASSWORD 'choisir-un-mot-de-passe';
CREATE DATABASE gestion_labo OWNER gestion_labo ENCODING 'UTF8' TEMPLATE template0;
```

4. Clic droit sur **Databases → Refresh** : `gestion_labo` apparaît.

## 4. Donner le mot de passe à l’application

Toujours dans le dossier `I.E`, exécutez ceci dans PowerShell. Tapez le **même** mot de passe qu’à l’étape 3 ; il ne s’affiche pas :

```powershell
$p = Read-Host "Mot de passe de gestion_labo" -AsSecureString
$plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($p))
Set-Content -Path ".env.prod" -Value "POSTGRES_PASSWORD=$plain" -Encoding ascii -NoNewline
Remove-Variable p, plain
```

Le fichier `.env.prod` est ignoré par Git : ne le partagez jamais.

## 5. Démarrer

```powershell
docker compose up -d --build
```

Le premier démarrage prend plusieurs minutes. Il crée les tables, puis les trois laboratoires de présentation et leurs comptes. Vérifiez que tout est démarré :

```powershell
docker compose ps
```

`backend`, `frontend`, `celery_worker`, `celery_beat` et `redis` doivent être **Up**. Le service `bootstrap` s’arrête normalement après l’initialisation.

Ouvrez **http://localhost:28080**.

## 6. Se connecter

Les comptes et leurs mots de passe initiaux sont dans **`.runtime\prod\prod-credentials.csv`** : 1 administrateur, et pour chaque laboratoire 10 membres d’équipe et 3 dentistes.

- Ouvrez ce fichier avec Excel (séparateur `;`).
- Pour vous connecter, choisissez l’espace (Laboratoire, Dentiste, Coursier ou Administration), le laboratoire pour l’équipe et le coursier, puis le **nom complet** et le mot de passe.
- À la première connexion, chacun doit **choisir son propre mot de passe**.
- Remettez à chaque personne uniquement sa ligne, puis gardez ce fichier en lieu sûr.

Mot de passe oublié : bouton **Mot de passe oublié ?** sur la page de connexion. L’administrateur voit la demande dans **Assistance** et réinitialise le compte dans **Comptes et affectations**.

## Utilisation au quotidien

| Action | Commande (dans le dossier `I.E`) |
|---|---|
| Démarrer | `docker compose up -d` |
| Arrêter | `docker compose stop` |
| État | `docker compose ps` |
| Mettre à jour après un `git pull` | `docker compose up -d --build` |

PostgreSQL démarre avec Windows. Docker Desktop doit être lancé avant `docker compose`.

**N’utilisez jamais `docker compose down -v`** : cela supprime les fichiers téléversés (scans, photos, PDF).

## Sauvegarde

```powershell
New-Item -ItemType Directory -Force "$HOME\GestionLabo-sauvegardes" | Out-Null
docker run --rm --env-file .env.prod -v "${HOME}/GestionLabo-sauvegardes:/backup" postgres:18-alpine sh -c 'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h host.docker.internal -U gestion_labo -Fc -f "/backup/gestion_labo-$(date +%Y%m%d-%H%M).dump" gestion_labo'
```

Faites une sauvegarde avant chaque présentation et après les changements importants.

## En cas de problème

| Symptôme | Solution |
|---|---|
| `bootstrap` en erreur, « password authentication failed » | Le mot de passe de `.env.prod` ne correspond pas à l’étape 3 : refaites l’étape 4 puis `docker compose up -d` |
| « connection refused » vers PostgreSQL | Vérifiez que le service PostgreSQL tourne (Windows → Services → `postgresql-x64-18`) et qu’il écoute sur le port 5432 |
| PostgreSQL sur un autre port | Changez `POSTGRES_PORT` dans `docker-compose.yml` |
| Port 28080 ou 28000 déjà utilisé | Changez la partie gauche du port dans `docker-compose.yml` (par ex. `127.0.0.1:28081:8080`) ; pour l’API, mettez la même valeur dans `API_ORIGIN` et `CORS_ALLOWED_ORIGINS` |
| La page ne se met pas à jour | `Ctrl + F5` dans le navigateur |
| Voir les erreurs | `docker compose logs backend --tail 50` (ou `bootstrap`, `celery_worker`) |
