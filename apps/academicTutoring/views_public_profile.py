"""
Vistas para el perfil público del tutor y su edición.
Archivo: apps/academicTutoring/views_public_profile.py

Vistas:
  TutorPublicProfileView   - GET /tutors/<tutor_id>/profile/
      Estudiantes autenticados o tutores (TutorOrClientRequiredMixin).
      Muestra los campos del perfil público + estadísticas de sesiones.

  TutorEditPublicProfileView - GET/POST /tutor/profile/public/edit/
      Solo el tutor autenticado (TutorRequiredMixin).
      Edita headline, bio, education, teaching_style, languages, availability_note.
"""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.views.generic import TemplateView

from apps.accounts.mixins.roles import TutorOrClientRequiredMixin, TutorRequiredMixin
from apps.accounts.models import User, TutorProfile
from apps.academicTutoring.models import ClassSession


class TutorPublicProfileView(TutorOrClientRequiredMixin, TemplateView):
    """
    Perfil público de un tutor visible para estudiantes autenticados y los tutores como manera de ver resultados de su perfil público.

    URL: /tutors/<int:tutor_id>/profile/
    Nombre: tutor_public_profile

    Contexto:
      - tutor              User del tutor
      - tutor_profile      TutorProfile del tutor
      - subjects           QuerySet de materias del tutor
      - completed_sessions_count  int
      - average_rating     float|None  (promedio de student_rating de sesiones completadas)
    """

    template_name = "core/tutor_public_profile.html"

    def get_template_names(self):
        if self.request.user.user_type == 'tutor':
            return ['core/tutor_public_profile_for_tutor.html']
        return ['core/tutor_public_profile.html']

    def dispatch(self, request, *args, **kwargs):
        self.tutor_user = get_object_or_404(
            User,
            pk=kwargs["tutor_id"],
            user_type="tutor",
            is_active=True,
        )
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        tutor_profile = get_object_or_404(TutorProfile, user=self.tutor_user)

        # Sesiones completadas de este tutor
        completed_qs = ClassSession.objects.filter(
            tutor=self.tutor_user,
            status="completed",
        )
        completed_count = completed_qs.count()

        # Promedio de calificaciones del estudiante al tutor (1-5)
        ratings = [
            s.student_rating for s in completed_qs if s.student_rating is not None
        ]
        average_rating = round(sum(ratings) / len(ratings), 1) if ratings else None

        # Reseñas con comentario no vacío, ordenadas de más reciente a más antigua
        reviews = [
            s for s in completed_qs
            if s.student_rating is not None and s.student_rating_comment and s.student_rating_comment.strip()
        ]
        reviews.sort(key=lambda s: s.student_rated_at or s.scheduled_date, reverse=True)

        context.update(
            {
                "tutor": self.tutor_user,
                "tutor_profile": tutor_profile,
                "subjects": tutor_profile.subjects_taught.select_related(
                    "knowledge_area"
                ).all(),
                "completed_sessions_count": completed_count,
                "average_rating": average_rating,
                "ratings_count": len(ratings),
                "reviews": reviews,
            }
        )
        skills_raw = tutor_profile.technical_skills or ""
        context["technical_skills_list"] = [
            s.strip() for s in skills_raw.split(",") if s.strip()
        ]
        return context


class TutorEditPublicProfileView(TutorRequiredMixin, View):
    """
    Permite al tutor autenticado editar su perfil público.

    URL: /tutor/profile/public/edit/
    Nombre: tutor_edit_public_profile

    GET  → muestra el formulario con los valores actuales.
    POST → valida, guarda y redirige al dashboard con mensaje de éxito.
    """

    template_name = "core/tutor_edit_public_profile.html"

    def _get_form_and_profile(self, request, data=None):
        from apps.accounts.forms_public_profile import TutorPublicProfileForm

        profile = get_object_or_404(TutorProfile, user=request.user)
        form = TutorPublicProfileForm(data=data, instance=profile)
        return form, profile

    def get(self, request):
        form, profile = self._get_form_and_profile(request)
        return render(
            request,
            self.template_name,
            {
                "form": form,
                "profile": profile,
            },
        )

    def post(self, request):
        form, profile = self._get_form_and_profile(request, data=request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Perfil público actualizado correctamente.")
            return redirect("tutor_dashboard")
        return render(
            request,
            self.template_name,
            {
                "form": form,
                "profile": profile,
            },
        )
