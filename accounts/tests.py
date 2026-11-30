import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

User = get_user_model()

MOT_DE_PASSE = "Un-mot-de-passe-solide-42"


class InscriptionTests(TestCase):
    def test_inscription_cree_le_compte_et_connecte(self):
        response = self.client.post(reverse("accounts:signup"), {
            "username": "alice",
            "email": "alice@example.com",
            "password1": MOT_DE_PASSE,
            "password2": MOT_DE_PASSE,
        })
        self.assertRedirects(response, reverse("candidatures:home"))
        self.assertTrue(User.objects.filter(username="alice").exists())
        self.assertIn("_auth_user_id", self.client.session)

    def test_email_deja_utilise_refuse_sans_tenir_compte_de_la_casse(self):
        User.objects.create_user("bob", "bob@example.com", MOT_DE_PASSE)
        response = self.client.post(reverse("accounts:signup"), {
            "username": "bob2",
            "email": "BOB@example.com",
            "password1": MOT_DE_PASSE,
            "password2": MOT_DE_PASSE,
        })
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"], "email", "Un compte existe déjà avec cette adresse e-mail."
        )


class ConnexionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("alice", "alice@example.com", MOT_DE_PASSE)

    def test_connexion_redirige_vers_next_interne(self):
        response = self.client.post(reverse("accounts:login"), {
            "username": "alice", "password": MOT_DE_PASSE, "next": "/candidatures/nouvelle/",
        })
        self.assertRedirects(response, "/candidatures/nouvelle/")

    def test_connexion_ignore_un_next_vers_un_autre_site(self):
        response = self.client.post(reverse("accounts:login"), {
            "username": "alice", "password": MOT_DE_PASSE, "next": "https://site-malveillant.example/",
        })
        self.assertRedirects(response, reverse("candidatures:home"))

    def test_deconnexion_refuse_get(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 405)


class MotDePasseOublieTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("alice", "alice@example.com", MOT_DE_PASSE)

    def test_parcours_complet_et_lien_a_usage_unique(self):
        self.client.post(reverse("accounts:password_reset"), {"email": "alice@example.com"})
        self.assertEqual(len(mail.outbox), 1)

        lien = re.search(r"http://testserver(\S+)", mail.outbox[0].body).group(1)

        # 1er passage : le jeton est retiré de l'URL
        response = self.client.get(lien)
        url_formulaire = response.url
        self.assertTrue(url_formulaire.endswith("/set-password/"))

        response = self.client.post(url_formulaire, {
            "new_password1": "Nouveau-mot-de-passe-42",
            "new_password2": "Nouveau-mot-de-passe-42",
        })
        self.assertRedirects(response, reverse("accounts:login"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Nouveau-mot-de-passe-42"))

        # Le lien ne fonctionne plus après usage
        response = self.client.get(lien)
        self.assertFalse(response.context["validlink"])

    def test_email_inconnu_meme_reponse_et_aucun_envoi(self):
        response = self.client.post(reverse("accounts:password_reset"), {"email": "inconnu@example.com"})
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertEqual(len(mail.outbox), 0)