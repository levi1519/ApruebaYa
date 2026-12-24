"""
Middleware para restricción geográfica del servicio basado en CountryConfig.
"""

import logging
from django.shortcuts import redirect
from geoconfig.geo import check_geo_restriction

logger = logging.getLogger(__name__)


class GeoRestrictionMiddleware:
    """
    Middleware que restringe el acceso basado en CountryConfig.
    """
    # Ecuador only — country_config is resolved in geo.py

    EXCLUDED_PATHS = [
        '/admin/',
        '/static/',
        '/media/',
        '/accounts/logout/',
        '/accounts/password-reset/',
        '/internal/',
        '/simulators/internal/',
        '/gestion-ay-2026-4/',
        # Geo-blocked users are redirected to 'geo_blocked'; the page itself must
        # be exempt or the redirect would loop forever.
        '/no-disponible/',
    ]

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path

        # A) Rutas Exentas
        if any(path.startswith(excluded) for excluded in self.EXCLUDED_PATHS):
            return self.get_response(request)

        # B) BYPASS: Usuarios Autenticados
        if request.user.is_authenticated:
            return self.get_response(request)

        # C) Obtener datos de geolocalización
        geo_data = check_geo_restriction(request)
        country_config = geo_data.get('country_config')

        # RULE-1: Country not in active CountryConfig
        if country_config is None or not country_config.get('active'):
            country_code = geo_data.get('country_code', 'Unknown')
            logger.warning("GEO DENIED: country=%s not in active CountryConfig", country_code)
            request.session['geo_blocked'] = True
            request.session['geo_city'] = geo_data.get('city', 'Unknown')
            request.session['geo_region'] = geo_data.get('region', 'Unknown')
            request.session['geo_country'] = geo_data.get('country', 'Unknown')
            return redirect('geo_blocked')

        # RULE-2: Active country — allow ALL routes
        if country_config.get('active'):
            country_code = country_config.get('country_code')
            logger.info("GEO ALLOWED: country=%s", country_code)
            request.geo_data = geo_data
            return self.get_response(request)

        # Fallback - deny access
        logger.warning("GEO DENIED: fallback for path=%s", path)
        return redirect('geo_blocked')
