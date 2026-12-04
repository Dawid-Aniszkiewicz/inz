from django.urls import path

from . import views

urlpatterns = [
    path("", views.event_list, name="event_list"),
    path("wydarzenia/<int:pk>/", views.event_detail, name="event_detail"),

    path("wydarzenia/<int:pk>/komentarz/", views.add_comment, name="add_comment"),
]