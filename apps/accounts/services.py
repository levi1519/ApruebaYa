"""
Service functions for accounts app.
Handles business logic for profile management and user operations.
"""

import re
import uuid
import os

from datetime import date
from django.db import transaction
from django.contrib.auth import login
from django.utils import timezone
from .models import TutorProfile
from geoconfig.geo import check_geo_restriction
from apps.academicTutoring.models import Institution, PlatformConfig


def sanitize_filename(filename):
    """
    Sanitiza el nombre de archivo para compatibilidad con S3.
    Reemplaza espacios y caracteres especiales, conserva la extensión.
    """
    name, ext = os.path.splitext(filename)
    # Eliminar tildes y caracteres especiales
    name = name.encode('ascii', 'ignore').decode('ascii')
    # Reemplazar cualquier caracter no alfanumérico por guión
    name = re.sub(r'[^a-zA-Z0-9_-]', '_', name)
    # Limitar longitud + añadir UUID corto para evitar colisiones
    name = name[:40] + '_' + uuid.uuid4().hex[:8]
    return f"{name}{ext.lower()}"


def _get_registration_geo_data(request):
    return check_geo_restriction(request) or {}


def _derive_geo_fields(request) -> tuple[str, str, str]:
    """Extract city, province, and country from the request's geo-restriction data."""
    geo_data = _get_registration_geo_data(request)
    city = geo_data.get('city', '') or ''
    province = geo_data.get('state_prov') or geo_data.get('region', '') or ''
    country = geo_data.get('country_name') or geo_data.get('country', '') or ''
    return city, province, country


def _resolve_country(profile_country: str, chosen_country_code: str) -> str:
    """Resolve the final country string from detected geo data and user selection."""
    if chosen_country_code == 'EC' and not profile_country:
        return 'Ecuador'
    return profile_country or ('Ecuador' if chosen_country_code == 'EC' else '')


def _apply_avatar(profile, form) -> None:
    """Apply avatar file or URL from the form to the profile, handling ImageField vs URLField."""
    avatar = form.cleaned_data.get('avatar') or form.cleaned_data.get('avatar_url')
    if avatar:
        if hasattr(profile, 'avatar') and not isinstance(avatar, str):
            avatar.name = sanitize_filename(avatar.name)
            profile.avatar = avatar
        elif hasattr(profile, 'avatar_url'):
            profile.avatar_url = str(avatar)


def _apply_declared_location(profile, form) -> None:
    """Set declared province and city on the profile, handling the 'Otra' manual fallback."""
    profile.declared_province = form.cleaned_data.get('declared_province', '')
    declared_city = form.cleaned_data.get('declared_city', '')
    declared_city_manual = form.cleaned_data.get('declared_city_manual', '').strip()
    if declared_city == 'Otra' and declared_city_manual:
        profile.declared_city = declared_city_manual
    else:
        profile.declared_city = declared_city


def _resolve_institution(form) -> Institution | None:
    """Resolve an Institution instance from form data, or None if unresolved."""
    institution_id = form.cleaned_data.get('institution_id')
    institution_manual = form.cleaned_data.get('institution_manual', '').strip()
    if institution_id:
        try:
            return Institution.objects.get(pk=institution_id, active=True)
        except Institution.DoesNotExist:
            return None
    elif institution_manual:
        return Institution.objects.get_or_create(
            name=institution_manual,
            defaults={
                'type': 'universidad',
                'is_manual': True,
                'needs_review': True,
                'active': True,
            }
        )[0]
    return None


def register_tutor(request, form, country_code=''):
    """
    Creates User with user_type='tutor' and associated TutorProfile.
    MUST NOT be called from template logic.
    Returns: (success: bool, user: User, error: str)
    """
    if not form.is_valid():
        return False, None, 'Invalid form data'
    try:
        # atomic() lives inside the try so an exception rolls back every
        # write before being converted to the (False, None, error) contract.
        with transaction.atomic():
            profile_city, profile_province, profile_country = _derive_geo_fields(request)
            user = form.save(commit=False, country_code=country_code)
            birth_date = getattr(form.instance, 'birth_date', None) or form.cleaned_data.get('birth_date')
            # Age gate: tutors must be at least 18; reject registration immediately if underage.
            if birth_date:
                today = date.today()
                age = today.year - birth_date.year - ((today.month, today.day) < (birth_date.month, birth_date.day))
                if age < 18:
                    return False, None, 'El tutor debe ser mayor de 18 años.'
            user.save()
            profile = TutorProfile.objects.create(
                user=user,
                bio=form.cleaned_data.get('bio', ''),
                experience=form.cleaned_data.get('experience', ''),
                phone_number=form.cleaned_data.get('phone_number', ''),
                city=profile_city,
                province=profile_province,
                country=_resolve_country(profile_country, form.cleaned_data.get('country_code', '')),
            )

            _apply_avatar(profile, form)

            # Cedula y birth_date
            cedula = form.cleaned_data.get('cedula', '')
            if cedula:
                profile.cedula = cedula
            if birth_date:
                profile.birth_date = birth_date

            _apply_declared_location(profile, form)

            # When admin approval is required, mark the profile unapproved and skip automatic login.
            config = PlatformConfig.get_config()
            needs_approval = config.require_tutor_approval
            if needs_approval:
                profile.is_approved = False
                profile.welcome_shown = False
            profile.save()

            # Guardar campos nuevos
            cv = form.cleaned_data.get('cv_file')
            if cv:
                cv.name = sanitize_filename(cv.name)
                profile.cv_file = cv
            if form.cleaned_data.get('employment_status'):
                profile.employment_status = form.cleaned_data['employment_status']
            if form.cleaned_data.get('education_level'):
                profile.education_level = form.cleaned_data['education_level']
            education_cert = form.cleaned_data.get('education_certificate_file')
            if education_cert:
                education_cert.name = sanitize_filename(education_cert.name)
                profile.education_certificate_file = education_cert
            institutional_cred = form.cleaned_data.get('institutional_credential_file')
            if institutional_cred:
                institutional_cred.name = sanitize_filename(institutional_cred.name)
                profile.institutional_credential_file = institutional_cred
            knowledge_docs = form.cleaned_data.get('knowledge_document_file')
            if knowledge_docs:
                profile.merge_knowledge_documents(knowledge_docs)
            id_doc = form.cleaned_data.get('id_document_file')
            if id_doc:
                id_doc.name = sanitize_filename(id_doc.name)
                profile.id_document_file = id_doc

            institution = _resolve_institution(form)
            if institution:
                profile.institution = institution

            profile.save()
            # Refresh after M2M set to ensure the updated relation is visible in subsequent reads.
            subjects = form.cleaned_data.get('subjects_taught')
            if subjects:
                profile.subjects_taught.set(subjects)
                profile.refresh_from_db()

            if needs_approval:
                return True, user, 'pending_approval'

            login(request, user)
            return True, user, None
    except Exception as e:
        return False, None, str(e)


def register_client(request, form, country_code=''):
    """
    Creates User with user_type='client' and associated ClientProfile.
    Returns: (success: bool, user: User, error: str)
    """
    if not form.is_valid():
        return False, None, 'Invalid form data'
    try:
        # atomic() lives inside the try so an exception rolls back every
        # write before being converted to the (False, None, error) contract.
        with transaction.atomic():
            profile_city, profile_province, profile_country = _derive_geo_fields(request)
            user = form.save(country_code=country_code)
            profile = user.client_profile
            profile.city = profile_city
            profile.province = profile_province
            profile.country = _resolve_country(profile_country, form.cleaned_data.get('country_code', ''))
            profile.save()

            _apply_avatar(profile, form)

            # Cedula y birth_date
            cedula = form.cleaned_data.get('cedula', '')
            if cedula:
                profile.cedula = cedula
            birth_date = form.cleaned_data.get('birth_date')
            if birth_date:
                profile.birth_date = birth_date

            _apply_declared_location(profile, form)

            if form.cleaned_data.get('student_type'):
                profile.student_type = form.cleaned_data['student_type']
            id_doc = form.cleaned_data.get('id_document_file')
            if id_doc:
                id_doc.name = sanitize_filename(id_doc.name)
                profile.id_document_file = id_doc
            enrollment = form.cleaned_data.get('enrollment_file')
            if enrollment:
                enrollment.name = sanitize_filename(enrollment.name)
                profile.enrollment_file = enrollment

            institution = _resolve_institution(form)
            if institution:
                profile.institution = institution

            # When admin approval is required, mark the profile unapproved and skip automatic login.
            config = PlatformConfig.get_config()
            needs_approval = config.require_student_approval
            if needs_approval:
                profile.is_approved = False

            profile.save()

            if needs_approval:
                return True, user, 'pending_approval'

            login(request, user)
            return True, user, None
    except Exception as e:
        return False, None, str(e)


def update_tutor_profile(user, form):
    """
    Updates TutorProfile and User.email atomically.
    Returns: (success: bool, profile: TutorProfile|None, error: str|None)
    """
    if not form.is_valid():
        return False, None, 'Invalid form data'
    try:
        # atomic() lives inside the try so an exception rolls back every
        # write before being converted to the (False, None, error) contract.
        with transaction.atomic():
            profile = form.save()
            # Track hourly_rate change for cooldown
            if 'hourly_rate' in form.changed_data:
                profile.hourly_rate_updated_at = timezone.now()
                profile.save(update_fields=['hourly_rate_updated_at'])
            return True, profile, None
    except Exception as e:
        return False, None, str(e)


def update_client_profile(user, form):
    """
    Updates ClientProfile and User.email atomically.
    Returns: (success: bool, profile: ClientProfile|None, error: str|None)
    """
    if not form.is_valid():
        return False, None, 'Invalid form data'
    try:
        # atomic() lives inside the try so an exception rolls back every
        # write before being converted to the (False, None, error) contract.
        with transaction.atomic():
            profile = form.save()
            return True, profile, None
    except Exception as e:
        return False, None, str(e)


def manage_tutor_subjects(user, form):
    """
    Updates TutorProfile.subjects_taught ManyToMany.
    Returns: (success: bool, subjects_queryset|None, error: str|None)
    """
    if not form.is_valid():
        return False, None, 'Invalid form data'
    try:
        # atomic() lives inside the try so an exception rolls back every
        # write before being converted to the (False, None, error) contract.
        with transaction.atomic():
            profile = form.save(commit=False)
            subjects = form.cleaned_data['subjects_taught']
            profile.subjects_taught.set(subjects)
            profile.save()
            return True, profile.subjects_taught.all(), None
    except Exception as e:
        return False, None, str(e)
