from django.urls import path

from . import views

urlpatterns = [
    path("", views.event_list, name="event_list"),
    path("wydarzenia/<int:pk>/", views.event_detail, name="event_detail"),

    path("wydarzenia/<int:pk>/komentarz/", views.add_comment, name="add_comment"),

    path("panel/", views.moderation_queue, name="moderation_queue"),
    path("panel/komentarze/<int:pk>/<str:action>/", views.moderate_comment, name="moderate_comment"),

    path("panel/etykiety/<int:pk>/", views.verify_label, name="verify_label"),

    path("panel/komentarze/odpowiedzi/<int:pk>/", views.create_reply, name="create_reply"),

    path("panel/komentarze/odpowiedzi/<int:pk>/publikuj/", views.publish_reply, name="publish_reply"),
]