from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from candidatures.models import Candidature

from .models import User


class CandidatureInline(admin.TabularInline):
    model = Candidature
    fields = ("poste", "entreprise", "statut", "date_candidature")
    extra = 0
    show_change_link = True


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "is_staff", "date_joined")
    list_filter = ("is_staff", "is_superuser", "is_active")
    search_fields = ("username", "email", "first_name", "last_name")
    ordering = ("-date_joined",)
    inlines = [CandidatureInline]

    add_fieldsets = (
        (None, {
            "classes": ("wide",),
            "fields": ("username", "email", "password1", "password2"),
        }),
    )

    def get_inlines(self, request, obj):
        # Pas d'inline sur la page de création d'un utilisateur
        return self.inlines if obj else []