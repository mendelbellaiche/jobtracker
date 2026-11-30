import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from candidatures.models import Candidature
from candidatures.services import import_offre
from candidatures.services.import_offre import ImportOffreError, importer_depuis_url, nettoyer_url

URL = "https://www.hellowork.com/fr-fr/emplois/123.html"

JOB_POSTING = {
    "@context": "https://schema.org",
    "@type": "JobPosting",
    "title": "Développeur Python &amp; Django H/F",
    "description": "<p>Vous travaillerez avec Django et PostgreSQL.</p><p>Docker apprécié.</p>",
    "hiringOrganization": {"@type": "Organization", "name": "Initech"},
    "employmentType": "FULL_TIME",
    "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": "Lyon"}},
    "jobLocationType": "TELECOMMUTE",
    "baseSalary": {
        "@type": "MonetaryAmount",
        "currency": "EUR",
        "value": {"@type": "QuantitativeValue", "minValue": 45000, "maxValue": 55000, "unitText": "YEAR"},
    },
}


def page_html(job_posting=None, titre="Offre Emploi CDI Développeur Python", corps=""):
    script = ""
    if job_posting:
        script = f'<script type="application/ld+json">{json.dumps(job_posting)}</script>'
    return f"<html><head><title>{titre}</title>{script}</head><body>{corps}</body></html>".encode()


class ImporterDepuisUrlTests(SimpleTestCase):
    """Le téléchargement est simulé : aucun appel réseau."""

    @patch("candidatures.services.import_offre._telecharger")
    def test_lecture_du_bloc_job_posting(self, mock_telecharger):
        mock_telecharger.return_value = (page_html(JOB_POSTING), URL)

        donnees, complet = importer_depuis_url(URL)

        self.assertTrue(complet)
        self.assertEqual(donnees["poste"], "Développeur Python & Django H/F")
        self.assertEqual(donnees["entreprise"], "Initech")
        self.assertEqual(donnees["lieu"], "Lyon")
        self.assertEqual(donnees["type_contrat"], "cdi")  # trouvé dans le titre de la page
        self.assertEqual((donnees["salaire_min"], donnees["salaire_max"]), (45000, 55000))
        self.assertEqual(donnees["teletravail"], "hybride")  # TELECOMMUTE + une ville
        self.assertEqual(donnees["source"], "hellowork")
        self.assertIn("PostgreSQL", donnees["description"])
        self.assertNotIn("<p>", donnees["description"])

    @patch("candidatures.services.import_offre._telecharger")
    def test_plan_b_salaire_lu_dans_le_texte(self, mock_telecharger):
        offre = {
            **JOB_POSTING,
            "baseSalary": {"@type": "MonetaryAmount", "currency": "EUR", "value": {"@type": "QuantitativeValue"}},
        }
        mock_telecharger.return_value = (
            page_html(offre, corps="<div>Salaire : 36 200 € - 50 000 € par an</div>"), URL
        )

        donnees, _ = importer_depuis_url(URL)

        self.assertEqual((donnees["salaire_min"], donnees["salaire_max"]), (36200, 50000))

    @patch("candidatures.services.import_offre._telecharger")
    def test_sans_job_posting_utilise_open_graph(self, mock_telecharger):
        html = (
            b'<html><head><meta property="og:title" content="Dev PHP">'
            b'<meta property="og:description" content="Super poste"></head><body></body></html>'
        )
        mock_telecharger.return_value = (html, "https://exemple.fr/offre")

        donnees, complet = importer_depuis_url("https://exemple.fr/offre")

        self.assertFalse(complet)
        self.assertEqual(donnees["poste"], "Dev PHP")
        self.assertEqual(donnees["source"], "autre")


class OutilsImportTests(SimpleTestCase):
    def test_nettoyer_url_retire_le_tracking(self):
        self.assertEqual(
            nettoyer_url("https://site.fr/offre/1?gclid=abc&utm_source=x&id=7#haut"),
            "https://site.fr/offre/1?id=7",
        )

    def test_salaire_depuis_texte(self):
        cas = {
            "36 200 € - 50 000 € par an": (36200, 50000),
            "Entre 45k et 55k € brut annuel": (45000, 55000),
            "2 800 € / mois": (33600, None),
            "Code postal 75011": (None, None),
        }
        for texte, attendu in cas.items():
            with self.subTest(texte=texte):
                self.assertEqual(import_offre._salaire_depuis_texte(texte), attendu)

    def test_type_contrat(self):
        self.assertEqual(import_offre._type_contrat("Offre Emploi CDI Développeur"), "cdi")
        self.assertEqual(import_offre._type_contrat(["FULL_TIME", "CONTRACTOR"]), "freelance")
        self.assertEqual(import_offre._type_contrat("FULL_TIME"), "")

    def test_protection_ssrf(self):
        urls_interdites = [
            "http://127.0.0.1:8000/admin/",
            "http://192.168.1.10/",
            "http://[::1]/",
            "ftp://exemple.fr/fichier",
        ]
        for url in urls_interdites:
            with self.subTest(url=url):
                with self.assertRaises(ImportOffreError):
                    import_offre._verifier_url(url)


class ImporterVueTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("alice", "alice@example.com", "mdp-Alice-42")
        self.client.force_login(self.user)

    @patch("candidatures.services.import_offre._telecharger")
    def test_formulaire_prerempli_sans_rien_enregistrer(self, mock_telecharger):
        mock_telecharger.return_value = (page_html(JOB_POSTING), URL)

        response = self.client.post(reverse("candidatures:importer"), {"url": URL + "?gclid=abc"})

        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertEqual(form.initial["entreprise"], "Initech")
        self.assertEqual(form.initial["url_offre"], URL)  # tracking retiré
        self.assertIn("Django", form.initial["technologies_texte"])
        self.assertEqual(Candidature.objects.count(), 0)

    @patch("candidatures.services.import_offre._telecharger")
    def test_offre_deja_suivie_redirige_sans_telecharger(self, mock_telecharger):
        existante = Candidature.objects.create(
            user=self.user, poste="Dev", entreprise="Initech", url_offre=URL
        )

        response = self.client.post(reverse("candidatures:importer"), {"url": URL})

        self.assertRedirects(response, existante.get_absolute_url())
        mock_telecharger.assert_not_called()