from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse


class Technologie(models.Model):
    nom = models.CharField("nom", max_length=50, unique=True)

    class Meta:
        ordering = ["nom"]
        verbose_name = "technologie"
        verbose_name_plural = "technologies"

    def __str__(self):
        return self.nom


class Candidature(models.Model):

    class Statut(models.TextChoices):
        A_POSTULER = "a_postuler", "À postuler"
        POSTULE = "postule", "Postulé"
        RELANCE = "relance", "Relancé"
        ENTRETIEN = "entretien", "Entretien"
        TEST_TECHNIQUE = "test_technique", "Test technique"
        OFFRE = "offre", "Offre reçue"
        ACCEPTE = "accepte", "Accepté"
        REFUSE = "refuse", "Refusé"
        ABANDONNE = "abandonne", "Abandonné"

    class Source(models.TextChoices):
        FRANCE_TRAVAIL = "france_travail", "France Travail"
        ADZUNA = "adzuna", "Adzuna"
        INDEED = "indeed", "Indeed"
        HELLOWORK = "hellowork", "HelloWork"
        LINKEDIN = "linkedin", "LinkedIn"
        WTTJ = "wttj", "Welcome to the Jungle"
        SPONTANEE = "spontanee", "Candidature spontanée"
        AUTRE = "autre", "Autre"

    class TypeContrat(models.TextChoices):
        CDI = "cdi", "CDI"
        CDD = "cdd", "CDD"
        FREELANCE = "freelance", "Freelance"
        STAGE = "stage", "Stage"
        ALTERNANCE = "alternance", "Alternance"
        INTERIM = "interim", "Intérim"

    class Teletravail(models.TextChoices):
        SUR_SITE = "sur_site", "Sur site"
        HYBRIDE = "hybride", "Hybride"
        FULL_REMOTE = "full_remote", "Full remote"

    # Groupes de statuts utilisés par le tableau de bord
    STATUTS_ENVOYES = [
        Statut.POSTULE,
        Statut.RELANCE,
        Statut.ENTRETIEN,
        Statut.TEST_TECHNIQUE,
        Statut.OFFRE,
        Statut.ACCEPTE,
        Statut.REFUSE,
    ]

    STATUTS_REPONSE = [
        Statut.ENTRETIEN,
        Statut.TEST_TECHNIQUE,
        Statut.OFFRE,
        Statut.ACCEPTE,
        Statut.REFUSE,
    ]

    STATUTS_ENTRETIEN = [Statut.ENTRETIEN, Statut.TEST_TECHNIQUE, Statut.OFFRE, Statut.ACCEPTE]

    STATUTS_EN_COURS = [
        Statut.POSTULE,
        Statut.RELANCE,
        Statut.ENTRETIEN,
        Statut.TEST_TECHNIQUE,
        Statut.OFFRE,
    ]

    COULEURS_STATUT = {
        Statut.A_POSTULER: "secondary",
        Statut.POSTULE: "primary",
        Statut.RELANCE: "info",
        Statut.ENTRETIEN: "warning",
        Statut.TEST_TECHNIQUE: "warning",
        Statut.OFFRE: "success",
        Statut.ACCEPTE: "success",
        Statut.REFUSE: "danger",
        Statut.ABANDONNE: "dark",
    }

    # --- Propriétaire ---
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="candidatures",
        verbose_name="utilisateur",
    )

    # --- L'offre ---
    poste = models.CharField("intitulé du poste", max_length=200)
    entreprise = models.CharField("entreprise", max_length=200)
    lieu = models.CharField("lieu", max_length=150, blank=True)
    url_offre = models.URLField("lien de l'offre", max_length=500, blank=True)
    description = models.TextField("description de l'offre", blank=True)
    type_contrat = models.CharField(
        "type de contrat", max_length=20, choices=TypeContrat.choices, blank=True
    )
    teletravail = models.CharField(
        "télétravail", max_length=20, choices=Teletravail.choices, blank=True
    )
    salaire_min = models.PositiveIntegerField("salaire min (€ brut/an)", null=True, blank=True)
    salaire_max = models.PositiveIntegerField("salaire max (€ brut/an)", null=True, blank=True)
    technologies = models.ManyToManyField(
        Technologie, related_name="candidatures", blank=True, verbose_name="technologies"
    )

    # --- Provenance ---
    source = models.CharField("source", max_length=20, choices=Source.choices, default=Source.AUTRE)
    # Identifiant de l'offre côté API (France Travail, Adzuna…) pour éviter les doublons à l'import.
    # null=True volontaire : MySQL autorise plusieurs NULL dans une contrainte d'unicité.
    reference_externe = models.CharField("référence externe", max_length=100, null=True, blank=True)

    # --- Suivi ---
    statut = models.CharField(
        "statut", max_length=20, choices=Statut.choices, default=Statut.A_POSTULER
    )
    date_candidature = models.DateField("date de candidature", null=True, blank=True)
    date_relance = models.DateField("date de relance prévue", null=True, blank=True)
    contact_nom = models.CharField("nom du contact", max_length=150, blank=True)
    contact_email = models.EmailField("e-mail du contact", blank=True)
    notes = models.TextField("notes personnelles", blank=True)

    created_at = models.DateTimeField("créée le", auto_now_add=True)
    updated_at = models.DateTimeField("modifiée le", auto_now=True)

    class Meta:
        ordering = ["-date_candidature", "-created_at"]
        verbose_name = "candidature"
        verbose_name_plural = "candidatures"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "source", "reference_externe"],
                name="unique_offre_importee_par_user",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "statut"]),
        ]

    def __str__(self):
        return f"{self.poste} — {self.entreprise}"

    def clean(self):
        if (
            self.salaire_min is not None
            and self.salaire_max is not None
            and self.salaire_min > self.salaire_max
        ):
            raise ValidationError({"salaire_max": "Le salaire max doit être supérieur ou égal au salaire min."})

    @property
    def salaire_affiche(self):
        def fmt(n):
            return f"{n:,}".replace(",", " ") + " €"

        if self.salaire_min and self.salaire_max:
            return f"{fmt(self.salaire_min)} – {fmt(self.salaire_max)}"
        if self.salaire_min:
            return f"à partir de {fmt(self.salaire_min)}"
        if self.salaire_max:
            return f"jusqu'à {fmt(self.salaire_max)}"
        return "Non précisé"

    def get_absolute_url(self):
        return reverse("candidatures:detail", args=[self.pk])

    @property
    def statut_couleur(self):
        """Couleur Bootstrap du badge de statut."""
        return self.COULEURS_STATUT.get(self.statut, "secondary")