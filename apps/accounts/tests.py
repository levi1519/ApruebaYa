from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from apps.accounts.forms import ClientProfileEditForm, TutorProfileEditForm
from apps.accounts.models import ClientProfile, TutorProfile
from apps.academicTutoring.models import PlatformConfig


PNG_BYTES = (
    b'\x89PNG\r\n\x1a\n'
    b'\x00\x00\x00\rIHDR'
    b'\x00\x00\x00\x01'
    b'\x00\x00\x00\x01'
    b'\x08\x02\x00\x00\x00'
    b'\x90wS\xde'
    b'\x00\x00\x00\x0cIDAT'
    b'\x08\xd7c``\x00\x00\x00\x04\x00\x01'
    b'\x0e\x82\x02\x7d'
    b'\x00\x00\x00\x00IEND\xaeB`\x82'
)


class ProfilePhotoRequirementEditTests(TestCase):
    def setUp(self):
        self.User = get_user_model()
        self.config = PlatformConfig.get_config()
        self.config.require_tutor_photo = True
        self.config.require_student_photo = True
        self.config.save()

    def _create_user(self, *, email, name, user_type):
        return self.User.objects.create_user(
            email=email,
            name=name,
            password='TestPass123!',
            user_type=user_type,
        )

    def _avatar_file(self, name='avatar.png'):
        return SimpleUploadedFile(name, PNG_BYTES, content_type='image/png')

    def test_tutor_edit_view_requires_avatar_when_missing_and_config_enabled(self):
        user = self._create_user(email='tutor-no-avatar@example.com', name='Tutor Sin Foto', user_type='tutor')
        profile = TutorProfile.objects.create(user=user, phone_number='+593999999999')
        self.client.force_login(user)

        response = self.client.post(
            reverse('edit_tutor_profile'),
            {
                'email': user.email,
                'phone_number': profile.phone_number,
                'bio': 'Actualización de biografía',
                'experience': '',
                'hourly_rate': '',
                'linkedin_url': '',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<li><strong>Foto de perfil:</strong>', html=True)
        self.assertContains(response, 'La foto de perfil es obligatoria.', html=True)

    def test_tutor_edit_form_allows_save_when_avatar_already_exists(self):
        user = self._create_user(email='tutor-with-avatar@example.com', name='Tutor Con Foto', user_type='tutor')
        profile = TutorProfile.objects.create(user=user, phone_number='+593988888888')
        profile.avatar = self._avatar_file()
        profile.save()

        form = TutorProfileEditForm(
            data={
                'email': 'tutor-with-avatar@example.com',
                'phone_number': '+593977777777',
                'bio': 'Perfil actualizado',
                'experience': 'Experiencia actualizada',
                'hourly_rate': '',
                'linkedin_url': '',
            },
            files={},
            instance=profile,
            user=user,
        )

        self.assertTrue(form.is_valid(), form.errors)

    def test_client_edit_view_requires_avatar_when_missing_and_config_enabled(self):
        user = self._create_user(email='student-no-avatar@example.com', name='Estudiante Sin Foto', user_type='client')
        profile = ClientProfile.objects.create(user=user, phone_number='+593966666666')
        self.client.force_login(user)

        response = self.client.post(
            reverse('edit_client_profile'),
            {
                'email': user.email,
                'phone_number': profile.phone_number,
                'bio': 'Actualización de biografía',
                'cedula': '',
                'birth_date': '',
                'university_name': '',
                'document_file': '',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<li><strong>Foto de perfil:</strong>', html=True)
        self.assertContains(response, 'La foto de perfil es obligatoria.', html=True)

    def test_client_edit_form_allows_save_when_avatar_already_exists(self):
        user = self._create_user(email='student-with-avatar@example.com', name='Estudiante Con Foto', user_type='client')
        profile = ClientProfile.objects.create(user=user, phone_number='+593955555555')
        profile.avatar = self._avatar_file()
        profile.save()

        form = ClientProfileEditForm(
            data={
                'email': 'student-with-avatar@example.com',
                'phone_number': '+593944444444',
                'bio': 'Perfil actualizado',
                'cedula': '',
                'birth_date': '',
                'university_name': '',
                'document_file': '',
            },
            files={},
            instance=profile,
            user=user,
        )

        self.assertTrue(form.is_valid(), form.errors)