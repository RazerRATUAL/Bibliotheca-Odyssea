from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("books/create/", views.book_create, name="book_create"),
    path("books/<uuid:book_id>/", views.book_detail, name="book_detail"),
    path("books/<uuid:book_id>/edit/", views.book_edit, name="book_edit"),
    path("books/<uuid:book_id>/delete/", views.book_delete, name="book_delete"),
    path("api/books/search/", views.api_search, name="api_search"),
    path("api/books/<uuid:book_id>/location/", views.api_location, name="api_location"),
    path("api/books/<uuid:book_id>/enrich/", views.api_enrich, name="api_enrich"),
    path("api/assistant/chat/", views.api_assistant_chat, name="api_assistant_chat"),
]
