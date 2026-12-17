from django.urls import path

from . import views

app_name = "borrowing"

urlpatterns = [
    path("", views.tracker_view, name="tracker"),
    path("borrow/<uuid:book_id>/", views.borrow_view, name="borrow"),
    path("return/<uuid:record_id>/", views.return_view, name="return"),
    path("reconcile/<uuid:book_id>/", views.reconcile_view, name="reconcile"),
    path("api/borrow/", views.api_borrow_view, name="api_borrow"),
    path("api/return/", views.api_return_view, name="api_return"),
]
