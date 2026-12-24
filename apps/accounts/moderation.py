"""Ban/unban field mutation shared by the admin detail-page actions."""

from django.utils import timezone


def apply_ban(profile, reason):
    profile.is_banned = True
    profile.banned_at = timezone.now()
    profile.banned_reason = reason
    profile.save(update_fields=['is_banned', 'banned_at', 'banned_reason'])


def lift_ban(profile):
    profile.is_banned = False
    profile.banned_at = None
    profile.banned_reason = ''
    profile.save(update_fields=['is_banned', 'banned_at', 'banned_reason'])
