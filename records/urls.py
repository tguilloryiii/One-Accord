from django.urls import path

from . import api, views

root = "w/<int:team_id>/databases/"
table = root + "tables/<int:sheet_id>/"
api_root = "api/v1/workspaces/<int:team_id>/databases/"
rows = api_root + "tables/<int:sheet_id>/records/"
urlpatterns = [
    path(api_root, api.Catalog.as_view()),
    path(rows, api.Records.as_view()),
    path(rows + "<int:pk>/", api.Record.as_view()),
    path(root, views.databases, name="databases"),
    path(root + "<int:db_id>/", views.databases, name="database"),
    path(table, views.grid, name="grid"),
    path(table + "design/", views.design, name="design"),
    path(table + "design/<int:field_id>/", views.design, name="field"),
    path(table + "new/", views.record, name="new-record"),
    path(table + "records/<int:pk>/", views.record, name="record"),
    path(table + "queries/<int:pk>/remove/", views.remove_query, name="remove-query"),
]
