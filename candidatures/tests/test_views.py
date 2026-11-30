from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from candidatures.models import Candidature, Technologie

User = get_user_model()


class CandidatureViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice = User.objects.create_user("alice", "alice@example.com", "mdp-Alice-42")
        cls.bob = User.objects.create_user("bob", "bob@example.com", "mdp-Bob-42")
        cls.candidature_bob = Candidature.objects.create(user=cls.bob, poste="Dev Python", entreprise="Acme")

    def setUp(self):
        self.client.force_login(self.alice)

    def donnees_formulaire(self, **extra):
        donnees = {"poste": "Dev Python", "entreprise": "Initech", "source": "autre", "statut": "postule"}
        donnees.update(extra)
        return donnees

    def test_liste_exige_d_etre_connecte(self):
        self.client.logout()
        response = self.client.get(reverse("candidatures:home"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next=/")

    def test_liste_ne_montre_que_mes_candidatures(self):
        Candidature.objects.create(user=self.alice, poste="Dev Django", entreprise="Initech")
        response = self.client.get(reverse("candidatures:home"))
        self.assertContains(response, "Initech")
        self.assertNotContains(response, "Acme")

    def test_candidature_d_un_autre_utilisateur_renvoie_404(self):
        pk = self.candidature_bob.pk
        for nom in ("detail", "update", "delete"):
            with self.subTest(vue=nom):
                response = self.client.get(reverse(f"candidatures:{nom}", args=[pk]))
                self.assertEqual(response.status_code, 404)

        response = self.client.post(reverse("candidatures:delete", args=[pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Candidature.objects.filter(pk=pk).exists())

    def test_creation_avec_technos_sans_doublon(self):
        Technologie.objects.create(nom="Python")
        response = self.client.post(
            reverse("candidatures:create"),
            self.donnees_formulaire(technologies_texte="python, Django, PYTHON"),
        )
        candidature = Candidature.objects.get(user=self.alice)
        self.assertRedirects(response, candidature.get_absolute_url())
        self.assertEqual(
            sorted(candidature.technologies.values_list("nom", flat=True)), ["Django", "Python"]
        )
        self.assertEqual(Technologie.objects.filter(nom__iexact="python").count(), 1)

    def test_salaire_min_superieur_au_max_refuse(self):
        response = self.client.post(
            reverse("candidatures:create"),
            self.donnees_formulaire(salaire_min=50000, salaire_max=40000),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFormError(
            response.context["form"], "salaire_max",
            "Le salaire max doit être supérieur ou égal au salaire min.",
        )
        self.assertFalse(Candidature.objects.filter(user=self.alice).exists())

    def test_passage_au_statut_postule_renseigne_la_date(self):
        candidature = Candidature.objects.create(user=self.alice, poste="Dev", entreprise="Initech")
        self.client.post(
            reverse("candidatures:changer_statut", args=[candidature.pk]), {"statut": "postule"}
        )
        candidature.refresh_from_db()
        self.assertEqual(candidature.statut, "postule")
        self.assertEqual(candidature.date_candidature, timezone.localdate())

    def test_suppression_seulement_apres_confirmation(self):
        candidature = Candidature.objects.create(user=self.alice, poste="Dev", entreprise="Initech")
        url = reverse("candidatures:delete", args=[candidature.pk])

        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertTrue(Candidature.objects.filter(pk=candidature.pk).exists())

        response = self.client.post(url)
        self.assertRedirects(response, reverse("candidatures:home"))
        self.assertFalse(Candidature.objects.filter(pk=candidature.pk).exists())


class TableauDeBordTests(TestCase):
    def test_statistiques_et_relances(self):
        alice = User.objects.create_user("alice", "alice@example.com", "mdp-Alice-42")
        self.client.force_login(alice)
        aujourd_hui = timezone.localdate()

        for statut in ["postule", "postule", "entretien", "refuse", "a_postuler"]:
            Candidature.objects.create(
                user=alice, poste="Dev", entreprise="X", statut=statut, date_candidature=aujourd_hui
            )
        Candidature.objects.create(
            user=alice, poste="À relancer", entreprise="Y", statut="postule",
            date_relance=aujourd_hui - timedelta(days=1),
        )

        contexte = self.client.get(reverse("candidatures:dashboard")).context

        self.assertEqual(contexte["total"], 6)
        self.assertEqual(contexte["envoyees"], 5)  # 3 postulé + 1 entretien + 1 refus
        self.assertEqual(contexte["taux_reponse"], 40)  # 2 réponses sur 5
        self.assertEqual(contexte["entretiens"], 1)
        self.assertEqual([c.poste for c in contexte["relances"]], ["À relancer"])