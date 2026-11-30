# JobTracker

Application web Django pour **suivre ses candidatures** : centraliser les offres, suivre leur statut
(postulé, relancé, entretien, refus…), ne pas oublier ses relances, et **importer une annonce
en collant simplement son lien**.

![Liste des candidatures](docs/screenshots/liste.png)

## Fonctionnalités

- **Comptes utilisateurs** : inscription, connexion, déconnexion, mot de passe oublié
  (lien par e-mail à usage unique, valable 1 h)
- **Suivi des candidatures** : création, modification, suppression, changement de statut rapide,
  recherche, filtres par statut et par source, pagination
- **Import d'une offre depuis son URL** : lecture des données structurées `JobPosting`
  (schema.org), avec plan B sur le texte de la page pour le contrat et le salaire ;
  détection automatique des technologies
- **Tableau de bord** : taux de réponse, entretiens obtenus, relances en retard,
  technos les plus demandées, activité des 6 derniers mois
- **Administration Django** complète : filtres, recherche, actions groupées, inline

| Tableau de bord | Import d'une offre |
|---|---|
| ![Tableau de bord](docs/screenshots/dashboard.png) | ![Import](docs/screenshots/import.png) |

## Stack technique

- Python 3.12+ · Django 6
- MySQL 8
- Bootstrap 5 (sans framework JavaScript)
- requests + BeautifulSoup (import d'offres)
- Envoi d'e-mails par SMTP (Mailpit en développement, Gmail ou autre serveur SMTP)
- Tests : `django.test`, `unittest.mock`

## Choix techniques

- **Vues en fonctions** (pas de vues génériques en classes), y compris pour la réinitialisation
  du mot de passe, réécrite à partir des briques de Django (`PasswordResetForm`,
  `default_token_generator`).
- **Modèle `User` personnalisé** dès le départ (e-mail unique et obligatoire).
- **Isolation des données** : chaque requête est filtrée sur l'utilisateur connecté ;
  accéder à la candidature d'un autre renvoie une 404 (testé).
- **Sécurité** :
  - déconnexion en POST uniquement ;
  - protection contre les *open redirects* sur le paramètre `next` ;
  - jeton de réinitialisation retiré de l'URL (pas de fuite via l'en-tête `Referer`) ;
  - message identique que l'e-mail existe ou non (pas d'énumération des comptes) ;
  - **protection SSRF** sur l'import d'URL : seules les IP publiques sont autorisées,
    redirections revérifiées une par une, timeout et taille de page limités ;
  - tous les secrets (clé Django, base de données, SMTP) sont dans des variables
    d'environnement, jamais dans le code.
- **Import d'offre isolé dans `services/`** : la vue ne fait qu'appeler le service, qui est
  testé sans réseau grâce aux mocks.
- **Contrainte d'unicité** `(user, source, reference_externe)` et nettoyage des paramètres
  de tracking des URL pour éviter les doublons.
- **Requêtes optimisées** : `prefetch_related`, `select_related`, agrégations
  (`Count` avec `filter`, `TruncMonth`) plutôt que des boucles Python.

## Installation

### Prérequis

- Python 3.12 ou plus
- MySQL 8 (`brew install mysql pkg-config` sur macOS)
- Pour tester les e-mails en local : [Mailpit](https://mailpit.axllent.org/) (optionnel)

### Étapes

```bash
git clone https://github.com/mendelbellaiche/jobtracker.git
cd jobtracker
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

Créer la base de données :

```sql
CREATE DATABASE jobtracker CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'jobtracker'@'localhost' IDENTIFIED BY 'mot-de-passe';
GRANT ALL PRIVILEGES ON jobtracker.* TO 'jobtracker'@'localhost';
GRANT ALL PRIVILEGES ON test_jobtracker.* TO 'jobtracker'@'localhost';
```

Copier le fichier d'environnement et le compléter :

```bash
cp .env.example .env
```

| Variable | Description |
|---|---|
| `DJANGO_SECRET_KEY` | Clé secrète Django |
| `DJANGO_DEBUG` | `True` en développement |
| `DJANGO_ALLOWED_HOSTS` | Hôtes autorisés, séparés par des virgules |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Connexion MySQL |
| `MAIL_HOST`,