from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class RegistrationPasswordValidationTests(TestCase):
    def test_logout_requires_post(self):
        user = User.objects.create_user(
            username='logout-user',
            password='test-password',
        )
        self.client.login(
            username='logout-user',
            password='test-password',
        )

        response = self.client.get(reverse('logout'))

        self.assertEqual(response.status_code, 405)
        self.assertTrue('_auth_user_id' in self.client.session)
    def test_weak_password_is_rejected(self):
        response = self.client.post(
            reverse('register'),
            {
                'username': 'weak-user',
                'email': 'weak@example.com',
                'password': 'short',
                'confirm_password': 'short',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(username='weak-user').exists())

    def test_matching_confirmation_is_not_enough_for_weak_password(self):
        response = self.client.post(
            reverse('register'),
            {
                'username': 'same',
                'email': 'same@example.com',
                'password': 'same',
                'confirm_password': 'same',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(username='same').exists())
