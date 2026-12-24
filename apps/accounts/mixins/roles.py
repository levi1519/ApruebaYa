from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied


class TutorOrClientRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """
    Mixin que garantiza que el usuario esté autenticado y
    tenga el rol 'tutor' O 'client' — para vistas accesibles
    por ambos roles (ej. perfil público de tutor, visible
    tanto para el estudiante que lo busca como para el propio
    tutor revisando cómo se ve su perfil).
    """
    def test_func(self):
        return (
            self.request.user.is_authenticated
            and self.request.user.user_type in ('tutor', 'client')
        )

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            raise PermissionDenied(
                "Acceso restringido. Esta sección requiere una cuenta de tutor o estudiante."
            )
        return super().handle_no_permission()


class _RoleRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Base mixin for single-role access checks (client or tutor)."""
    required_role = None
    permission_denied_message = ""

    def test_func(self):
        return (
            self.request.user.is_authenticated
            and self.request.user.user_type == self.required_role
        )

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            raise PermissionDenied(self.permission_denied_message)
        return super().handle_no_permission()


class ClientRequiredMixin(_RoleRequiredMixin):
    """
    Mixin que garantiza que el usuario esté autenticado y tenga el rol 'client'.
    """
    required_role = 'client'
    permission_denied_message = "Acceso restringido. Esta sección es exclusiva para estudiantes."


class TutorRequiredMixin(_RoleRequiredMixin):
    """
    Mixin que garantiza que el usuario esté autenticado y tenga el rol 'tutor'.
    """
    required_role = 'tutor'
    permission_denied_message = "Acceso restringido. Esta sección es exclusiva para tutores."
