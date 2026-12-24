"""
URLs específicas para TUTORES (Todo Ecuador).
Todas estas rutas están protegidas por GeoRestrictionMiddleware.
Solo accesibles si country='Ecuador'.
"""
from django.urls import path
from . import views
from apps.academicTutoring import views as core_views

urlpatterns = [
    # Public landing page for prospective tutors
    path('', core_views.tutor_landing_view, name='tutor_landing'),

    # Login entry point for tutor role
    path('login/', views.TutorLoginView.as_view(), name='tutor_login'),
]
