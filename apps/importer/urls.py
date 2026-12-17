from django.urls import path

from . import views

app_name = "importer"

urlpatterns = [
    path("", views.sync_console, name="sync_console"),
    path("export/", views.export_xlsx, name="export_xlsx"),
    path("export-csv/", views.export_csv, name="export_csv"),
]
