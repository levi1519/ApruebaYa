"""Middleware de aplicación de baneo: cierra la sesión de un usuario baneado."""

from django.contrib import messages
from django.contrib.auth import logout
from django.core.exceptions import ObjectDoesNotExist
from django.shortcuts import redirect

SUSPENSION_MESSAGE = (
    'Esta cuenta ha sido suspendida permanentemente. '
    'Si crees que esto es un error, comunicate con administracion.'
)


class BanEnforcementMiddleware:
    """
    Termina la sesión de cualquier usuario autenticado cuyo perfil esté baneado:
    hace logout y lo redirige al login de su rol con un mensaje de suspensión.
    Surte efecto en la siguiente petición del usuario baneado.
    """

    # Rutas que deben seguir accesibles para que el logout/redirect no cicle.
    EXCLUDED_PREFIXES = ('/admin/', '/static/', '/media/', '/accounts/logout/')

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        if (user is not None and user.is_authenticated and not user.is_staff
                and not any(request.path.startswith(p) for p in self.EXCLUDED_PREFIXES)
                and self._is_banned(user)):
            login_url = 'tutor_login' if user.user_type == 'tutor' else 'student_login'
            logout(request)
            messages.error(request, SUSPENSION_MESSAGE)
            return redirect(login_url)
        return self.get_response(request)

    @staticmethod
    def _is_banned(user):
        try:
            if user.user_type == 'tutor':
                return user.tutor_profile.is_banned
            if user.user_type == 'client':
                return user.client_profile.is_banned
        except ObjectDoesNotExist:
            # A user without the expected profile cannot be banned; let them pass.
            return False
        return False
