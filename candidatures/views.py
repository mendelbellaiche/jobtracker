from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from .forms import CandidatureForm, ImportOffreForm
from .models import Candidature
from .services.import_offre import ImportOffreError, importer_depuis_url, nettoyer_url
from .technos import detecter_technos


def _get_candidature(request, pk):
    """Récupère une candidature de l'utilisateur connecté, sinon 404."""
    return get_object_or_404(Candidature, pk=pk, user=request.user)


@login_required
def candidature_list(request):
    candidatures = request.user.candidatures.prefetch_related("technologies")

    statut = request.GET.get("statut", "")
    source = request.GET.get("source", "")
    q = request.GET.get("q", "").strip()

    if statut in Candidature.Statut.values:
        candidatures = candidatures.filter(statut=statut)
    else:
        statut = ""

    if source in Candidature.Source.values:
        candidatures = candidatures.filter(source=source)
    else:
        source = ""

    if q:
        candidatures = candidatures.filter(
            Q(poste__icontains=q)
            | Q(entreprise__icontains=q)
            | Q(lieu__icontains=q)
            | Q(technologies__nom__icontains=q)
        ).distinct()

    page_obj = Paginator(candidatures, 10).get_page(request.GET.get("page"))

    # Compteurs par statut pour les onglets.
    # .order_by() vide est indispensable : sinon l'ordering du Meta
    # s'ajoute au GROUP BY et fausse les comptes.
    compteurs = {
        row["statut"]: row["nb"]
        for row in request.user.candidatures.values("statut").annotate(nb=Count("id")).order_by()
    }
    onglets = [(value, label, compteurs.get(value, 0)) for value, label in Candidature.Statut.choices]

    return render(request, "candidatures/list.html", {
        "page_obj": page_obj,
        "onglets": onglets,
        "total": sum(compteurs.values()),
        "statut_actif": statut,
        "source_active": source,
        "sources": Candidature.Source.choices,
        "q": q,
    })


@login_required
def candidature_detail(request, pk):
    candidature = _get_candidature(request, pk)
    return render(request, "candidatures/detail.html", {
        "candidature": candidature,
        "statuts": Candidature.Statut.choices,
    })


@login_required
def candidature_create(request):
    if request.method == "POST":
        form = CandidatureForm(request.POST)
        if form.is_valid():
            candidature = form.save_for_user(request.user)
            messages.success(request, f"Candidature « {candidature} » ajoutée.")
            return redirect(candidature)
    else:
        form = CandidatureForm(initial={
            "statut": Candidature.Statut.POSTULE,
            "date_candidature": timezone.localdate(),
        })

    return render(request, "candidatures/form.html", {"form": form, "titre": "Nouvelle candidature"})


@login_required
def candidature_update(request, pk):
    candidature = _get_candidature(request, pk)

    if request.method == "POST":
        form = CandidatureForm(request.POST, instance=candidature)
        if form.is_valid():
            candidature = form.save_for_user(request.user)
            messages.success(request, "Candidature mise à jour.")
            return redirect(candidature)
    else:
        form = CandidatureForm(instance=candidature)

    return render(request, "candidatures/form.html", {
        "form": form,
        "titre": "Modifier la candidature",
        "candidature": candidature,
    })


@login_required
@require_http_methods(["GET", "POST"])
def candidature_delete(request, pk):
    candidature = _get_candidature(request, pk)

    if request.method == "POST":
        nom = str(candidature)
        candidature.delete()
        messages.success(request, f"Candidature « {nom} » supprimée.")
        return redirect("candidatures:home")

    return render(request, "candidatures/confirm_delete.html", {"candidature": candidature})


@login_required
@require_POST
def candidature_changer_statut(request, pk):
    candidature = _get_candidature(request, pk)
    statut = request.POST.get("statut")

    if statut not in Candidature.Statut.values:
        messages.error(request, "Statut invalide.")
        return redirect(candidature)

    candidature.statut = statut
    if statut == Candidature.Statut.POSTULE and candidature.date_candidature is None:
        candidature.date_candidature = timezone.localdate()
    candidature.save(update_fields=["statut", "date_candidature", "updated_at"])

    messages.success(request, f"Statut passé à « {candidature.get_statut_display()} ».")
    return redirect(candidature)

@login_required
def candidature_importer(request):
    """Lit une annonce depuis son URL et affiche le formulaire de création prérempli."""
    if request.method == "POST":
        form = ImportOffreForm(request.POST)
        if form.is_valid():
            url = nettoyer_url(form.cleaned_data["url"])

            existante = request.user.candidatures.filter(url_offre=url).first()
            if existante:
                messages.info(request, "Tu suis déjà cette offre.")
                return redirect(existante)

            try:
                donnees, complet = importer_depuis_url(url)
            except ImportOffreError as exc:
                form.add_error("url", str(exc))
            else:
                donnees["statut"] = Candidature.Statut.A_POSTULER
                texte = f"{donnees.get('poste', '')} {donnees.get('description', '')}"
                donnees["technologies_texte"] = ", ".join(detecter_technos(texte))

                if complet:
                    messages.success(request, "Offre lue avec succès : vérifie les informations puis enregistre.")
                else:
                    messages.warning(
                        request,
                        "Ce site ne fournit pas de données structurées : seuls le titre et le résumé "
                        "ont été récupérés. Complète le reste.",
                    )

                # Formulaire NON lié, prérempli : rien n'est enregistré tant que l'utilisateur ne valide pas
                return render(request, "candidatures/form.html", {
                    "form": CandidatureForm(initial=donnees),
                    "titre": "Nouvelle candidature (importée)",
                    "form_action": reverse("candidatures:create"),
                })
    else:
        form = ImportOffreForm()

    return render(request, "candidatures/importer.html", {"form": form})