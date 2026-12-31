from django.contrib.auth.views import LoginView, LogoutView
from django.urls import include, path
from drf_spectacular.views import SpectacularJSONAPIView

from . import api, views, profiles

tasks = "api/v1/workspaces/<int:team_id>/tasks/"
item = tasks + "<int:pk>/"
urlpatterns = [
    path("w/<int:team_id>/people/", profiles.people, name="people"),
    path("w/<int:team_id>/people/<int:pk>/", profiles.person, name="person"),
    path("w/<int:team_id>/links/<int:sheet_id>/<int:entry_id>/<str:action>/",
         profiles.link_person, name="link-person"),
    path("api/v1/workspaces/<int:team_id>/people/", profiles.PeopleAPI.as_view()),
    path("api/v1/workspaces/<int:team_id>/people/<int:pk>/", profiles.PersonAPI.as_view()),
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
