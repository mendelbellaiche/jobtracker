import ipaddress
import json
import logging
import re
import socket
from html import unescape
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlsplit, urlunsplit

import requests
from bs4 import BeautifulSoup
from django.utils.html import strip_tags

logger = logging.getLogger(__name__)

TIMEOUT = 10
TAILLE_MAX = 3 * 1024 * 1024  # 3 Mo
MAX_REDIRECTIONS = 3
# User-Agent honnête : on dit qui on est
USER_AGENT = "Mozilla/5.0 (compatible; JobTracker/1.0; +https://github.com/mendelbellaiche/jobtracker)"

SOURCES_PAR_DOMAINE = {
    "hellowork.com": "hellowork",
    "indeed.com": "indeed",
    "indeed.fr": "indeed",
    "linkedin.com": "linkedin",
    "welcometothejungle.com": "wttj",
}

# (mot recherché, valeur de Candidature.TypeContrat) — l'ordre compte
CORRESPONDANCES_CONTRAT = [
    ("alternance", "alternance"),
    ("apprentissage", "alternance"),
    ("intérim", "interim"),
    ("interim", "interim"),
    ("cdi", "cdi"),
    ("cdd", "cdd"),
    ("temporary", "cdd"),
    ("freelance", "freelance"),
    ("contractor", "freelance"),
    ("indépendant", "freelance"),
    ("stage", "stage"),
    ("intern", "stage"),
]

# Conversion en salaire annuel (approximations : 218 jours et 1607 heures travaillés par an)
MULTIPLICATEURS_SALAIRE = {"YEAR": 1, "MONTH": 12, "WEEK": 52, "DAY": 218, "HOUR": 1607}


# Paramètres de tracking à retirer des URL (Google Ads, newsletters…)
PARAMS_SUIVI = re.compile(r"^(utm_\w+|gclid|gbraid|wbraid|fbclid|_gl|mc_\w+|xtor)$", re.IGNORECASE)

# Un montant : "36 200", "36.200", "36200" ou "45k"
_NOMBRE = r"\d{1,3}(?:[\s\u00a0\u202f.]\d{3})+|\d+(?:[.,]\d+)?\s?[kK]|\d{3,6}"
_UNITE = r"(?P<unite>an|année|annuel|mois|mensuel|jour|heure|h)\b"

# "36 200 € - 50 000 € par an", "45k à 55k € / an", "36200 - 50000 € brut annuel"
SALAIRE_FOURCHETTE = re.compile(
    rf"(?P<min>{_NOMBRE})\s*(?:€|euros?)?\s*(?:-|–|à|et)\s*(?P<max>{_NOMBRE})\s*(?:€|euros?)"
    rf"(?:\s*bruts?)?(?:\s*(?:/|par)\s*{_UNITE}|\s*(?P<unite2>annuel|mensuel))?",
    re.IGNORECASE,
)
# "40 000 € par an", "2 800 € / mois"
SALAIRE_SIMPLE = re.compile(
    rf"(?P<min>{_NOMBRE})\s*(?:€|euros?)(?:\s*bruts?)?\s*(?:/|par)\s*{_UNITE}",
    re.IGNORECASE,
)

UNITES_SALAIRE = {
    "an": "YEAR", "année": "YEAR", "annuel": "YEAR",
    "mois": "MONTH", "mensuel": "MONTH",
    "jour": "DAY", "heure": "HOUR", "h": "HOUR",
}

class ImportOffreError(Exception):
    """Erreur d'import, avec un message affichable à l'utilisateur."""


def nettoyer_url(url):
    """Retire les paramètres de tracking et l'ancre d'une URL."""
    parties = urlsplit(url)
    params = [
        (cle, valeur)
        for cle, valeur in parse_qsl(parties.query, keep_blank_values=True)
        if not PARAMS_SUIVI.match(cle)
    ]
    return urlunsplit((parties.scheme, parties.netloc, parties.path, urlencode(params), ""))


def importer_depuis_url(url):
    """
    Télécharge la page d'une offre et renvoie (donnees, complet) :
    - donnees : dict pour préremplir CandidatureForm
    - complet : True si un bloc JobPosting a été trouvé, False si on n'a que le titre/résumé
    """
    contenu, url_finale = _telecharger(url)
    soup = BeautifulSoup(contenu, "html.parser")  # détecte l'encodage tout seul

    offre = _trouver_job_posting(soup)
    if offre:
        donnees, complet = _depuis_job_posting(offre), True
    else:
        donnees, complet = _depuis_meta(soup), False

    if not donnees.get("poste"):
        raise ImportOffreError("Aucune information d'offre n'a été trouvée sur cette page.")

    _completer_depuis_texte(donnees, soup)

    donnees["url_offre"] = url
    donnees["source"] = _source_depuis_url(url_finale)
    return donnees, complet

# --- Téléchargement sécurisé ---------------------------------------------------


def _verifier_url(url):
    """Refuse les schémas exotiques et les adresses non publiques (protection SSRF)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ImportOffreError("L'adresse doit commencer par http:// ou https://.")

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(parsed.hostname, port)
    except socket.gaierror as exc:
        raise ImportOffreError("Ce site est introuvable.") from exc

    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global:
            raise ImportOffreError("Cette adresse n'est pas autorisée.")


def _telecharger(url):
    session = requests.Session()
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "fr-FR,fr;q=0.9",
    }

    # On suit les redirections nous-mêmes pour revérifier chaque adresse
    for _ in range(MAX_REDIRECTIONS + 1):
        _verifier_url(url)
        try:
            response = session.get(
                url, headers=headers, timeout=TIMEOUT, allow_redirects=False, stream=True
            )
        except requests.RequestException as exc:
            logger.warning("Import URL impossible (%s) : %s", url, type(exc).__name__)
            raise ImportOffreError("Impossible de joindre ce site.") from exc

        if response.is_redirect:
            url = urljoin(url, response.headers.get("Location", ""))
            response.close()
            continue
        break
    else:
        raise ImportOffreError("Trop de redirections.")

    if response.status_code in (401, 403, 429):
        response.close()
        raise ImportOffreError(
            "Ce site refuse la lecture automatique de ses pages (c'est souvent le cas "
            "d'Indeed ou LinkedIn). Saisis l'offre manuellement."
        )
    if response.status_code != 200:
        response.close()
        raise ImportOffreError(f"Le site a répondu avec une erreur ({response.status_code}).")
    if "html" not in response.headers.get("Content-Type", ""):
        response.close()
        raise ImportOffreError("Cette adresse ne pointe pas vers une page web.")

    contenu = b""
    for morceau in response.iter_content(chunk_size=64 * 1024):
        contenu += morceau
        if len(contenu) > TAILLE_MAX:
            response.close()
            raise ImportOffreError("La page est trop volumineuse.")
    response.close()

    return contenu, url


# --- Lecture des données structurées ---------------------------------------------


def _trouver_job_posting(soup):
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.get_text())
        except json.JSONDecodeError:
            continue
        offre = _chercher_type(data, "JobPosting")
        if offre:
            return offre
    return None


def _chercher_type(data, type_cherche):
    """Parcourt récursivement le JSON-LD (listes, @graph…) à la recherche d'un @type donné."""
    if isinstance(data, list):
        for element in data:
            trouve = _chercher_type(element, type_cherche)
            if trouve:
                return trouve
    elif isinstance(data, dict):
        types = data.get("@type")
        if types == type_cherche or (isinstance(types, list) and type_cherche in types):
            return data
        for valeur in data.values():
            if isinstance(valeur, (dict, list)):
                trouve = _chercher_type(valeur, type_cherche)
                if trouve:
                    return trouve
    return None


def _depuis_job_posting(offre):
    salaire_min, salaire_max = _salaire(offre.get("baseSalary"))
    lieu = _lieu(offre.get("jobLocation"))[:150]

    # schema.org : TELECOMMUTE + une adresse = télétravail possible (hybride),
    # TELECOMMUTE sans adresse = 100 % à distance
    teletravail = ""
    if offre.get("jobLocationType") == "TELECOMMUTE":
        teletravail = "hybride" if lieu else "full_remote"

    return {
        "poste": _texte(offre.get("title"))[:200],
        "entreprise": _texte(_nom(offre.get("hiringOrganization")))[:200],
        "lieu": lieu,
        "description": _texte_html(offre.get("description")),
        "type_contrat": _type_contrat(offre.get("employmentType")),
        "teletravail": teletravail,
        "salaire_min": salaire_min,
        "salaire_max": salaire_max,
    }


def _depuis_meta(soup):
    """Plan B : titre et résumé depuis les balises Open Graph."""

    def meta(nom):
        balise = soup.find("meta", property=nom) or soup.find("meta", attrs={"name": nom})
        return balise.get("content", "").strip() if balise else ""

    titre = meta("og:title")
    if not titre and soup.title and soup.title.string:
        titre = soup.title.string.strip()

    return {
        "poste": unescape(titre)[:200],
        "description": unescape(meta("og:description") or meta("description")),
    }


# --- Plan B : compléter à partir du texte de la page ------------------------------


def _completer_depuis_texte(donnees, soup):
    """Complète le contrat, le salaire et le télétravail quand les données structurées sont incomplètes."""
    titre_page = soup.title.get_text(" ", strip=True) if soup.title else ""
    entete = f"{donnees.get('poste', '')} {titre_page}"
    description = donnees.get("description", "")

    # Texte visible de la page (sans scripts ni styles), utilisé en dernier recours
    for balise in soup(["script", "style", "noscript"]):
        balise.decompose()
    texte_page = soup.get_text(" ", strip=True)

    # Contrat : d'abord le titre (« Offre Emploi CDI … »), puis la description.
    # On ne cherche pas dans toute la page : elle contient d'autres offres « similaires ».
    if not donnees.get("type_contrat"):
        donnees["type_contrat"] = _type_contrat(entete) or _type_contrat(description)

    # Salaire : description, puis texte de la page (premier montant trouvé = celui de l'offre, en haut)
    if not donnees.get("salaire_min") and not donnees.get("salaire_max"):
        for texte in (description, texte_page):
            mini, maxi = _salaire_depuis_texte(texte)
            if mini or maxi:
                donnees["salaire_min"], donnees["salaire_max"] = mini, maxi
                break

    # Télétravail : une mention explicite l'emporte
    texte_offre = f"{entete} {description}"
    if re.search(r"full[\s-]?remote|100\s?%\s*(?:télétravail|remote|à distance)", texte_offre, re.IGNORECASE):
        donnees["teletravail"] = "full_remote"
    elif not donnees.get("teletravail") and re.search(
        r"\bhybride\b|télétravail partiel|jours? de télétravail", texte_offre, re.IGNORECASE
    ):
        donnees["teletravail"] = "hybride"


def _salaire_depuis_texte(texte):
    """Cherche une fourchette ou un salaire unique dans un texte. Renvoie (min, max) annuels."""
    match = SALAIRE_FOURCHETTE.search(texte) or SALAIRE_SIMPLE.search(texte)
    if not match:
        return None, None

    mini = _montant(match.group("min"))
    maxi = _montant(match.group("max")) if "max" in match.groupdict() else None
    unite_texte = (match.groupdict().get("unite") or match.groupdict().get("unite2") or "").lower()

    unite = UNITES_SALAIRE.get(unite_texte)
    if unite is None:  # pas d'unité : on devine selon l'ordre de grandeur
        unite = "MONTH" if (mini or 0) < 10_000 else "YEAR"

    multiplicateur = MULTIPLICATEURS_SALAIRE[unite]
    mini = int(mini * multiplicateur) if mini else None
    maxi = int(maxi * multiplicateur) if maxi else None

    # Garde-fou : on ignore les valeurs absurdes (numéros, codes postaux…)
    def plausible(valeur):
        return valeur is not None and 15_000 <= valeur <= 300_000

    mini = mini if plausible(mini) else None
    maxi = maxi if plausible(maxi) else None
    if mini and maxi and mini == maxi:
        maxi = None
    return mini, maxi


def _montant(texte):
    """'36 200' -> 36200.0 ; '45k' -> 45000.0"""
    if not texte:
        return None
    texte = texte.strip().lower()
    if texte.endswith("k"):
        try:
            return float(texte[:-1].strip().replace(",", ".")) * 1000
        except ValueError:
            return None
    try:
        return float(re.sub(r"[\s\u00a0\u202f.]", "", texte))
    except ValueError:
        return None

# --- Petits utilitaires de conversion --------------------------------------------


def _premier(valeur):
    return valeur[0] if isinstance(valeur, list) and valeur else valeur


def _texte(valeur):
    return unescape(str(valeur or "")).strip()


def _texte_html(html):
    """Convertit une description HTML en texte lisible (sauts de ligne conservés)."""
    if not html:
        return ""
    texte = unescape(str(html))
    texte = re.sub(r"<\s*(br|/p|/li|/h\d|/div)\s*/?>", "\n", texte, flags=re.IGNORECASE)
    texte = unescape(strip_tags(texte))
    texte = re.sub(r"[ \t]+", " ", texte)
    texte = re.sub(r"\n\s*\n+", "\n\n", texte)
    return texte.strip()


def _nom(organisation):
    organisation = _premier(organisation)
    if isinstance(organisation, dict):
        return organisation.get("name", "")
    return organisation or ""


def _lieu(localisations):
    if not isinstance(localisations, list):
        localisations = [localisations]
    lieux = []
    for loc in localisations:
        if not isinstance(loc, dict):
            continue
        adresse = loc.get("address") or {}
        if isinstance(adresse, str):
            ville = adresse
        else:
            ville = adresse.get("addressLocality") or adresse.get("addressRegion") or ""
        if ville and ville not in lieux:
            lieux.append(ville)
    return ", ".join(lieux)


def _type_contrat(valeur):
    if isinstance(valeur, list):
        valeur = " ".join(map(str, valeur))
    texte = str(valeur or "").lower()
    for mot, contrat in CORRESPONDANCES_CONTRAT:
        if re.search(rf"\b{re.escape(mot)}\b", texte):
            return contrat
    return ""


def _salaire(base):
    """Renvoie (min, max) en euros bruts annuels, ou (None, None)."""
    base = _premier(base)
    if not isinstance(base, dict):
        return None, None
    if base.get("currency", "EUR") != "EUR":
        return None, None

    valeur = base.get("value")
    if isinstance(valeur, dict):
        mini = valeur.get("minValue", valeur.get("value"))
        maxi = valeur.get("maxValue", valeur.get("value"))
        unite = valeur.get("unitText") or base.get("unitText") or "YEAR"
    elif isinstance(valeur, (int, float, str)):
        mini = maxi = valeur
        unite = base.get("unitText") or "YEAR"
    else:
        return None, None

    multiplicateur = MULTIPLICATEURS_SALAIRE.get(str(unite).upper())
    if multiplicateur is None:
        return None, None

    mini, maxi = _annuel(mini, multiplicateur), _annuel(maxi, multiplicateur)
    if mini and maxi and mini == maxi:
        maxi = None
    return mini, maxi


def _annuel(montant, multiplicateur):
    try:
        return int(float(montant) * multiplicateur) or None
    except (TypeError, ValueError):
        return None


def _source_depuis_url(url):
    hote = (urlparse(url).hostname or "").lower()
    for domaine, source in SOURCES_PAR_DOMAINE.items():
        if hote == domaine or hote.endswith("." + domaine):
            return source
    return "autre"