from django.urls import path

from regulations import views

app_name = "regulations"
urlpatterns = [
    path("", views.regulation_list, name="list"),
    path("files/<path:name>", views.document_file, name="file"),
]
