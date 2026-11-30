from django.contrib.auth import views as auth
from django.urls import path, reverse_lazy
from . import views

app_name = 'portal'
urlpatterns = [
    path('', views.index, name='index'),
    path('login/', auth.LoginView.as_view(template_name='portal/login.html', next_page=reverse_lazy('portal:index')), name='login'),
    path('logout/', auth.LogoutView.as_view(next_page=reverse_lazy('portal:login')), name='logout'),
    path('project/<int:pk>/', views.project, name='project'),
    path('document/<int:pk>/', views.detail, name='detail'),
    path('file/<int:pk>/', views.attachment, name='attachment'),
    path('staff-file/<int:pk>/', views.staff_file, name='staff_file'),
]
