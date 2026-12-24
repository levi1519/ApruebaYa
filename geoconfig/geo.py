"""
Utilidades de geolocalización para restricción geográfica del servicio.
"""

import os
import requests
import logging
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)


def get_client_ip(request):
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        ip = x_forwarded_for.split(',')[0].strip()
    else:
        ip = request.META.get('REMOTE_ADDR')

    if ip in ['127.0.0.1', 'localhost', '::1']:
        ip = request.session.get('test_ip', ip)

    return ip


def get_location_from_ip(ip_address):
    cache_key = f'geo_ip_{settings.CACHE_VERSION}_{ip_address}'
    cached_data = cache.get(cache_key)
    if cached_data:
        logger.debug("Geo data from cache for IP %s", ip_address)
        return cached_data

    api_key = os.getenv('IPGEOLOCATION_API_KEY')
    if not api_key:
        logger.warning('IPGEOLOCATION_API_KEY not found')
        return None

    try:
        logger.info("Geo API called with IP: %s", ip_address)
        response = requests.get(
            'https://api.ipgeolocation.io/ipgeo',
            params={'apiKey': api_key, 'ip': ip_address},
            timeout=3
        )
        logger.info("API Status for IP %s: %s", ip_address, response.status_code)

        if response.status_code == 200:
            data = response.json()
            logger.info("Raw API Response for IP %s: %s", ip_address, data)

            if 'message' in data and 'error' in data.get('message', '').lower():
                logger.warning("IP API error for %s: %s", ip_address, data.get('message', 'Unknown'))
                return None

            location_data = {
                'city': data.get('city'),
                'region': data.get('state_prov'),
                'state_prov': data.get('state_prov'),
                'country': data.get('country_name'),
                'country_name': data.get('country_name'),
                'country_code': data.get('country_code2'),
                'latitude': data.get('latitude'),
                'longitude': data.get('longitude'),
            }

            cache.set(cache_key, location_data, 3600)
            logger.info(
                "Geo data obtained for IP %s: %s, %s (%s, %s)",
                ip_address, location_data['city'], location_data['region'],
                location_data['latitude'], location_data['longitude']
            )
            return location_data
        else:
            logger.error("IP API returned status %s for %s", response.status_code, ip_address)
            return None

    except requests.RequestException as e:
        logger.error("Error fetching geo data for IP %s: %s", ip_address, str(e), exc_info=True)
        return None
    except Exception as e:
        logger.error("Unexpected error in get_location_from_ip: %s", str(e), exc_info=True)
        return None


def check_geo_restriction(request):
    # BYPASS para desarrollo/testing
    skip_geo_check = getattr(settings, 'SKIP_GEO_CHECK', False)
    if skip_geo_check:
        logger.info("Geo check skipped (SKIP_GEO_CHECK=True)")
        return {
            'allowed': True,
            'city': 'Development Mode',
            'region': 'N/A',
            'state_prov': 'N/A',
            'country': 'N/A',
            'country_name': 'N/A',
            'country_code': None,
            'country_config': None,
            'latitude': None,
            'longitude': None,
            'service_area': None,
            'skip_check': True
        }

    # Verificar si ya está en sesión
    geo_data_session = request.session.get('geo_data')
    if geo_data_session:
        logger.debug("Using geo data from session")
        return geo_data_session

    ip_address = get_client_ip(request)
    logger.info("Checking geo restriction for IP: %s", ip_address)

    location_data = get_location_from_ip(ip_address)

    if not location_data:
        logger.warning("Could not detect location for IP %s, DENYING access", ip_address)
        geo_result = {
            'allowed': False,
            'city': 'Unknown',
            'region': 'Unknown',
            'state_prov': 'Unknown',
            'country': 'Unknown',
            'country_name': 'Unknown',
            'latitude': None,
            'longitude': None,
            'service_area': None,
            'skip_check': False,
            'detection_failed': True
        }
        request.session['geo_data'] = geo_result
        return geo_result

    latitude = location_data.get('latitude')
    longitude = location_data.get('longitude')

    if not latitude or not longitude:
        logger.warning("No coordinates in API response for IP %s, DENYING access", ip_address)
        geo_result = {
            'allowed': False,
            'city': location_data.get('city', 'Unknown'),
            'region': location_data.get('region', 'Unknown'),
            'state_prov': location_data.get('state_prov', location_data.get('region', 'Unknown')),
            'country': location_data.get('country', 'Unknown'),
            'country_name': location_data.get('country_name', location_data.get('country', 'Unknown')),
            'latitude': None,
            'longitude': None,
            'service_area': None,
            'skip_check': False,
            'no_coordinates': True
        }
        request.session['geo_data'] = geo_result
        return geo_result

    service_area_data = None  # ServiceArea eliminada — siempre None

    country_code = location_data.get('country_code', '')
    is_ecuador = (country_code == 'EC')
    country_config = (
        {
            'country_code': 'EC',
            'country_name': 'Ecuador',
            'active': True,
            'geo_restricted': False,
        }
        if is_ecuador
        else None
    )

    geo_result = {
        'allowed': is_ecuador,
        'city': location_data.get('city', 'Unknown'),
        'region': location_data.get('region', 'Unknown'),
        'state_prov': location_data.get('state_prov', location_data.get('region', 'Unknown')),
        'country': location_data.get('country', 'Unknown'),
        'country_name': location_data.get('country_name', location_data.get('country', 'Unknown')),
        'country_code': country_code,
        'latitude': latitude,
        'longitude': longitude,
        'service_area': service_area_data,
        'country_config': country_config,
        'skip_check': False,
        'ip_address': ip_address
    }

    request.session['geo_data'] = geo_result

    logger.info(
        "Geo restriction result for %s: allowed=%s, service_area=%s, country_config=%s",
        ip_address, is_ecuador, service_area_data, country_config
    )

    return geo_result


def set_test_ip(request, ip_address):
    if settings.DEBUG:
        request.session['test_ip'] = ip_address