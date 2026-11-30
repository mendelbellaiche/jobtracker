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
- MySQL 8 :
  - macOS : `brew install mysql pkg-config`
  - Debian / Ubuntu : `sudo apt install mysql-server libmysqlclient-dev pkg-config python3-dev build-essential`
  - Fedora / RHEL : `sudo dnf install mysql-server mysql-devel pkgconf-pkg-config python3-devel gcc`
- Pour tester les e-mails en local : [Mailpit](https://mailpit.axllent.org/) (optionnel)
  - macOS : `brew install mailpit`
  - Linux : `sudo sh < <(curl -sL https://raw.githubusercontent.com/axllent/mailpit/develop/install.sh)`

### Déploiement dans un conteneur LXC (Ubuntu 24.04)

Les commandes ci-dessous utilisent LXD (`lxc`). Le conteneur fait tourner
Django (Gunicorn derrière Nginx sur le port 80), MySQL et Mailpit. L'hôte
redirige ses ports vers le conteneur :

| Hôte | Conteneur | Service |
|---|---|---|
| `8080` | `80` | JobTracker (Nginx) |
| `8081` | `8025` | Interface web de Mailpit |

**1. Créer le conteneur (sur l'hôte)**

```bash
sudo snap install lxd
sudo lxd init --auto
lxc launch ubuntu:24.04 jobtracker
lxc exec jobtracker -- bash
```

**2. Mettre à jour le système et Python (dans le conteneur)**

Ubuntu 24.04 fournit Python 3.12. S'il est déjà présent, la mise à jour le
met simplement à niveau :

```bash
apt update && apt upgrade -y
apt install -y python3 python3-venv python3-dev build-essential pkg-config git curl nginx
python3 --version
```

**3. Installer MySQL et créer la base**

```bash
apt install -y mysql-server libmysqlclient-dev
mysql <<'SQL'
CREATE DATABASE jobtracker CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'jobtracker'@'localhost' IDENTIFIED BY 'mot-de-passe';
GRANT ALL PRIVILEGES ON jobtracker.* TO 'jobtracker'@'localhost';
GRANT ALL PRIVILEGES ON test_jobtracker.* TO 'jobtracker'@'localhost';
SQL
```

**4. Installer Mailpit et le lancer comme service**

```bash
sh < <(curl -sL https://raw.githubusercontent.com/axllent/mailpit/develop/install.sh)

cat > /etc/systemd/system/mailpit.service <<'EOF'
[Unit]
Description=Mailpit
After=network.target

[Service]
ExecStart=/usr/local/bin/mailpit --smtp 127.0.0.1:1025 --listen 0.0.0.0:8025
Restart=always
User=nobody

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now mailpit
```

**5. Installer le projet**

```bash
useradd --system --create-home --home-dir /opt/jobtracker --shell /usr/sbin/nologin jobtracker
sudo -u jobtracker git clone https://github.com/mendelbellaiche/jobtracker.git /opt/jobtracker/app
cd /opt/jobtracker/app
sudo -u jobtracker python3 -m venv venv
sudo -u jobtracker venv/bin/pip install -r requirements.txt gunicorn
sudo -u jobtracker cp .env.example .env
```

Compléter `/opt/jobtracker/app/.env` : `DJANGO_DEBUG=False`,
`DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,<ip-de-l-hôte>`, les accès MySQL, et
`MAIL_HOST=127.0.0.1` / `MAIL_PORT=1025` pour Mailpit. Puis :

```bash
sudo -u jobtracker venv/bin/python manage.py migrate
sudo -u jobtracker venv/bin/python manage.py collectstatic --noinput
sudo -u jobtracker venv/bin/python manage.py createsuperuser
```

**6. Créer le service JobTracker (Gunicorn)**

```bash
cat > /etc/systemd/system/jobtracker.service <<'EOF'
[Unit]
Description=JobTracker (Gunicorn)
After=network.target mysql.service

[Service]
User=jobtracker
Group=jobtracker
WorkingDirectory=/opt/jobtracker/app
ExecStart=/opt/jobtracker/app/venv/bin/gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 3
Restart=always

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now jobtracker
```

**7. Configurer Nginx sur le port 80**

```bash
cat > /etc/nginx/sites-available/jobtracker <<'EOF'
server {
    listen 80;
    server_name _;

    location /static/ {
        alias /opt/jobtracker/app/staticfiles/;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $http_host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
EOF

ln -sf /etc/nginx/sites-available/jobtracker /etc/nginx/sites-enabled/jobtracker
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx
exit
```

**8. Rediriger les ports de l'hôte vers le conteneur (sur l'hôte)**

```bash
lxc config device add jobtracker web proxy listen=tcp:0.0.0.0:8080 connect=tcp:127.0.0.1:80
lxc config device add jobtracker mailpit proxy listen=tcp:0.0.0.0:8081 connect=tcp:127.0.0.1:8025
```

L'application est alors disponible sur http://localhost:8080 et Mailpit sur
http://localhost:8081.

Pour suivre les journaux : `lxc exec jobtracker -- journalctl -u jobtracker -f`.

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
| `MAIL_HOST`, `MAIL_PORT` | Serveur SMTP (par défaut `127.0.0.1:1025`, soit Mailpit) |
| `MAIL_USE_TLS` | `True` pour activer STARTTLS (Gmail) |
| `MAIL_USERNAME`, `MAIL_PASSWORD` | Identifiants SMTP (vides pour Mailpit) |
| `DEFAULT_FROM_EMAIL` | Expéditeur des e-mails |

Générer une clé secrète :

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

### Configuration des e-mails

**Mailpit (développement)** : lancer `mailpit`, garder les valeurs par défaut
de `.env.example`, puis ouvrir http://localhost:8025 pour lire les e-mails
envoyés par l'application.

**Gmail** : créer un [mot de passe d'application](https://myaccount.google.com/apppasswords)
(la validation en deux étapes doit être activée), puis :

```dotenv
MAIL_HOST=smtp.gmail.com
MAIL_PORT=587
MAIL_USE_TLS=True
MAIL_USERNAME=adresse@gmail.com
MAIL_PASSWORD=mot-de-passe-d-application
DEFAULT_FROM_EMAIL=JobTracker <adresse@gmail.com>
```

### Lancement

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

L'application est disponible sur http://127.0.0.1:8000 et l'administration
sur http://127.0.0.1:8000/admin/.

## Tests

```bash
python manage.py test
```

Les tests couvrent l'authentification, l'isolation des données entre
utilisateurs, le tableau de bord et l'import d'offre (requêtes HTTP simulées,
protection SSRF). Ils utilisent la base `test_jobtracker`, d'où le droit
accordé plus haut.
