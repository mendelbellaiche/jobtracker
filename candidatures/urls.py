from django.urls import path

from . import views

app_name = "candidatures"

urlpatterns = [
    path("", views.candidature_list, name="home"),
    path("candidatures/nouvelle/", views.candidature_create, name="create"),
    path("candidatures/<int:pk>/", views.candidature_detail, name="detail"),
    path("candidatures/<int:pk>/modifier/", views.candidature_update, name="update"),
    path("candidatures/<int:pk>/supprimer/", views.candidature_delete, name="delete"),
    path("candidatures/<int:pk>/statut/", views.candidature_changer_statut, name="changer_statut"),
    path("candidatures/importer/", views.candidature_importer, name="importer"),
    path("tableau-de-bord/", views.tableau_de_bord, name="dashboard"),
]