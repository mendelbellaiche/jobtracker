from django import forms

from accounts.forms import BootstrapFormMixin

from .models import Candidature, Technologie


class CandidatureForm(BootstrapFormMixin, forms.ModelForm):
    technologies_texte = forms.CharField(
        label="Technologies",
        required=False,
        help_text="Séparées par des virgules : Python, Django, MySQL",
    )

    class Meta:
        model = Candidature
        fields = [
            "poste", "entreprise", "lieu", "url_offre",
            "type_contrat", "teletravail", "salaire_min", "salaire_max",
            "source", "statut", "date_candidature", "date_relance",
            "contact_nom", "contact_email", "description", "notes",
        ]
        widgets = {
            "date_candidature": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "date_relance": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "description": forms.Textarea(attrs={"rows": 5}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            noms = self.instance.technologies.values_list("nom", flat=True)
            self.fields["technologies_texte"].initial = ", ".join(noms)

    def clean_technologies_texte(self):
        """Transforme 'Python, django , PYTHON' en ['Python', 'django'] (sans doublons)."""
        noms = {}
        for nom in self.cleaned_data["technologies_texte"].split(","):
            nom = nom.strip()
            if not nom:
                continue
            if len(nom) > 50:
                raise forms.ValidationError(f"« {nom[:20]}… » est trop long (50 caractères max).")
            noms.setdefault(nom.lower(), nom)
        return list(noms.values())

    def save_for_user(self, user):
        """Enregistre la candidature pour l'utilisateur et synchronise les technologies."""
        candidature = self.save(commit=False)
        if candidature.user_id is None:
            candidature.user = user
        candidature.save()
        self.save_m2m()

        technologies = []
        for nom in self.cleaned_data["technologies_texte"]:
            tech = Technologie.objects.filter(nom__iexact=nom).first()
            if tech is None:
                tech = Technologie.objects.create(nom=nom)
            technologies.append(tech)
        candidature.technologies.set(technologies)

        return candidature

class ImportOffreForm(BootstrapFormMixin, forms.Form):
    url = forms.URLField(
        label="Lien de l'annonce",
        max_length=500,
        widget=forms.URLInput(attrs={"placeholder": "https://www.hellowork.com/fr-fr/emplois/..."}),
    )