from django.urls import path

from . import views

app_name = "spatial"

urlpatterns = [
    path("", views.explore_3d, name="explore_3d"),
    path("labels/", views.shelf_labels, name="shelf_labels"),
    path("api/rooms/", views.api_rooms, name="api_rooms"),
    path("api/rooms/<uuid:room_id>/layout/", views.api_room_layout, name="api_room_layout"),
    path("api/shelves/<uuid:shelf_id>/books/", views.api_shelf_books, name="api_shelf_books"),
    path("api/shelves/<uuid:shelf_id>/position/", views.api_shelf_position, name="api_shelf_position"),
]
