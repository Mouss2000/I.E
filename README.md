# Gestion Labo

Plateforme web de gestion pour les laboratoires de prothèse dentaire au Maroc. Elle relie le **dentiste**, le **laboratoire** et le **coursier** dans une seule application, de la prescription jusqu’à la facture, en français et en dirhams (MAD).

> Installation sur un nouveau PC : voir **[INSTALLATION.md](INSTALLATION.md)**.

## Les quatre espaces

| Espace | Rôle |
|---|---|
| Dentiste | Prescrit (schéma FDI, teinte VITA, matériau, fichier STL), suit ses commandes, valide le design et l’essayage |
| Laboratoire | Fabrique et gère : file de travail par poste, planning, personnel, stocks, facturation, tableau de bord |
| Coursier | Ramasse et livre, avec étiquette QR signée et code PIN du dentiste |
| Administration | Crée les laboratoires et les comptes, réinitialise les mots de passe, consulte le journal et l’assistance |

## Fonctionnalités principales

- **Parcours complet d’un cas** : prescription → acceptation et analyse → réception et contrôle → planification → conception CAO et validation par le dentiste → fabrication et finition → contrôle qualité → expédition → livraison → essayage.
- **Traçabilité** : les contrôles, photos et reprises enregistrés ne peuvent plus être modifiés, même en base de données.
- **Planning automatique** : répartit les tâches selon les postes (y compris les postes secondaires), les compétences, les horaires, les absences, les machines et les échéances. Propose les remplaçants quand quelqu’un est absent.
- **Personnel** : contrats, ancienneté, présence du jour, compétences, diplômes et certifications (avertissement avant expiration), charge de la semaine, ajout d’un collaborateur en une étape.
- **Vue technicien simplifiée** : « À faire », « Mon planning » et « Commandes ».
- **Stocks et lots** : matériaux, seuils d’alerte, réapprovisionnement, journal des mouvements, lots de production.
- **Facturation** : relevés mensuels par cabinet, factures, avoirs, paiements (chèque, virement), chèques impayés, retards par ancienneté.
- **Tableau de bord** interactif : cas par étape, ponctualité, charge de l’équipe, chiffre d’affaires, impayés.
- **Multi-laboratoires** : chaque laboratoire a ses données séparées (un schéma PostgreSQL par laboratoire).
- **Comptes** : mot de passe personnel, changement obligatoire après un mot de passe remis par l’administrateur, demande « mot de passe oublié ».

## Architecture

| Partie | Technologie |
|---|---|
| Interface | React 19, Vite, Tailwind CSS, Recharts |
| API | Django 6, Django REST Framework, django-tenants |
| Base de données | PostgreSQL 18, installé sur le PC (base `gestion_labo`) |
| Tâches de fond | Celery (worker et beat) avec Redis |
| Exécution | Docker Compose : interface, API, Celery et Redis dans des conteneurs |

```
Navigateur ──► Interface (nginx, port 28080) ──► API Django (port 28000) ──► PostgreSQL du PC (5432)
                                                     │
                                                     └──► Redis ──► Celery (planning, PDF, notifications)
```

## Démarrage rapide

Une fois l’installation faite ([INSTALLATION.md](INSTALLATION.md)) :

```powershell
docker compose up -d --build   # démarrer
docker compose stop            # arrêter
```

Puis ouvrir http://localhost:28080.

Au premier démarrage, l’application crée trois laboratoires de présentation (**Labo Oasis**, **Labo Ain Sebaa**, **Labo Anoual**) avec leur équipe, leurs dentistes et un administrateur. Toutes ces données sont **fictives** et les adresses e-mail se terminent par `.example`. Aucune n’envoie de message.

## Tests

```powershell
# Backend (dans le conteneur)
docker compose exec backend python manage.py test api customers

# Interface
cd cabinet_frontend
npm ci
npm test               # tests unitaires
npm run lint
npx playwright test    # tests navigateur (API simulée)
```

## Structure

```
cabinet_backend/    API Django : api/ (laboratoire), customers/ (plateforme, comptes, laboratoires)
cabinet_frontend/   Interface React
docker-compose.yml  Services Docker
requirements.txt    Dépendances Python du backend
```

## Données et confidentialité

Les patients ne sont identifiés que par une référence. Avant d’enregistrer des données réelles, respectez la loi 09-08 et les obligations de la CNDP.
