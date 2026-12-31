from django.contrib.auth.views import LoginView, LogoutView
from django.urls import include, path
from drf_spectacular.views import SpectacularJSONAPIView

from . import api, views

tasks = "api/v1/workspaces/<int:team_id>/tasks/"
item = tasks + "<int:pk>/"
urlpatterns = [
    path("", include("records.urls")),
    path("login/", LoginView.as_view(template_name="login.html")),
    path("logout/", LogoutView.as_view()),
    path("", views.home, name="home"),
    path("w/<int:team_id>/", views.board, name="board"),
    path("w/<int:team_id>/members/<int:pk>/remove/", views.revoke),
    path("w/<int:team_id>/tasks/<int:pk>/", views.detail, name="detail"),
    path("api/v1/schema/", SpectacularJSONAPIView.as_view()),
    path("api/v1/workspaces/", api.Teams.as_view()),
    path(tasks, api.Tasks.as_view()),
    path(item, api.Item.as_view()),
    path(item + "status/", api.Status.as_view()),
    path(item + "events/", api.History.as_view()),
]
