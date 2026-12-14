from django.urls import path

from core import views

app_name = "core"
urlpatterns = [
    path("", views.home, name="home"),
    path("about/", views.about, name="about"),
    path("team/", views.team, name="team"),
    path("team/<int:pk>/", views.member_detail, name="member_detail"),
    path("team/<int:pk>/cv/", views.member_resume, name="member_resume"),
    path("about/resume/", views.company_resume, name="company_resume"),
    path("quality/", views.quality, name="quality"),
    path("rnd/", views.rnd, name="rnd"),
    path("contact/", views.contact, name="contact"),
]
