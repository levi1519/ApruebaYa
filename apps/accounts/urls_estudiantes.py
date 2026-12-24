"""
URLs específicas para ESTUDIANTES (acceso Ecuador).
Todas estas rutas están protegidas por GeoRestrictionMiddleware.
Accesibles para usuarios ubicados en Ecuador.
"""
from django.urls import path
from . import views
from apps.academicTutoring import views as core_views

urlpatterns = [
    # Landing de estudiantes
    path('', core_views.student_landing_view, name='student_landing'),

    # Autenticación de estudiantes
    path('login/', views.StudentLoginView.as_view(), name='student_login'),
]
