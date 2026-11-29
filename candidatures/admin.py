from django.contrib import admin
from django.db.models import Count
from django.utils import timezone

from .models import Candidature, Technologie


@admin.register(Technologie)
class TechnologieAdmin(admin.ModelAdmin):
    list_display = ("nom", "nb_candidatures")
    search_fields = ("nom",)

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(_nb=Count("candidatures"))

    @admin.display(description="Nb de candidatures", ordering="_nb")
    def nb_candidatures(self, obj):
        return obj._nb


def _action_changer_statut(statut):
    """Fabrique une action d'admin qui passe les candidatures sélectionnées au statut donné."""
    label = Candidature.Statut(statut).label

    @admin.action(description=f"Passer au statut « {label} »")
    def action(modeladmin, request, queryset):
        # .update() ne déclenche pas auto_now : on met updated_at à jour nous-mêmes
        nb = queryset.update(statut=statut, updated_at=timezone.now())
        modeladmin.message_user(request, f"{nb} candidature(s) passée(s) au statut « {label} ».")

    action.__name__ = f"passer_{statut}"
    return action


@admin.register(Candidature)
class CandidatureAdmin(admin.ModelAdmin):
    list_display = (
        "poste",
        "entreprise",
        "user",
        "statut",
        "source",
        "lieu",
        "salaire_affiche",
        "date_candidature",
        "date_relance",
    )
    list_display_links = ("poste", "entreprise")
    list_editable = ("statut",)
    list_filter = ("statut", "source", "type_contrat", "teletravail", "technologies", "user")
    search_fields = ("poste", "entreprise", "lieu", "technologies__nom", "notes")
    date_hierarchy = "date_candidature"
    autocomplete_fields = ("technologies", "user")
    list_select_related = ("user",)
    readonly_fields = ("created_at", "updated_at")
    list_per_page = 25

    fieldsets = (
        ("Offre", {
            "fields": (
                "user",
                ("poste", "entreprise"),
                ("lieu", "url_offre"),
                ("type_contrat", "teletravail"),
                ("salaire_min", "salaire_max"),
                "technologies",
                "description",
            ),
        }),
        ("Suivi", {
            "fields": (
                "statut",
                ("date_candidature", "date_relance"),
                ("contact_nom", "contact_email"),
                "notes",
            ),
        }),
        ("Provenance", {
            "classes": ("collapse",),
            "fields": ("source", "reference_externe"),
        }),
        ("Dates techniques", {
            "classes": ("collapse",),
            "fields": ("created_at", "updated_at"),
        }),
    )

    actions = [
        _action_changer_statut(Candidature.Statut.POSTULE),
        _action_changer_statut(Candidature.Statut.RELANCE),
        _action_changer_statut(Candidature.Statut.ENTRETIEN),
        _action_changer_statut(Candidature.Statut.REFUSE),
        _action_changer_statut(Candidature.Statut.ABANDONNE),
    ]

    @admin.display(description="Salaire")
    def salaire_affiche(self, obj):
        return obj.salaire_affiche