from django.urls import path

from . import views

app_name = "candidatures"

urlpatterns = [
    path("", views.home, name="home"),
]