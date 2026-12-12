from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


class BrandManagerDashboardTests(TestCase):
    def test_superuser_is_treated_as_administrator(self):
        superuser = User.objects.create_superuser(
            username='demo-superuser',
            email='super@example.com',
            password='test-password',
        )
        superuser.profile.role = 'APPLICANT'
        superuser.profile.save()
        self.client.login(
            username='demo-superuser',
            password='test-password',
        )

        response = self.client.get(reverse('dashboard_home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Brand Verification')
    def test_brand_manager_sees_connect_salesforce_link(self):
        manager = User.objects.create_user(
            username='dashboard-manager',
            password='test-password',
        )
        manager.profile.role = 'BRAND_MANAGER'
        manager.profile.save()
        self.client.login(
            username='dashboard-manager',
            password='test-password',
        )

        response = self.client.get(reverse('dashboard_home'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Connect Salesforce')
        self.assertContains(
            response,
            'href="/franchise/salesforce/login/"',
        )
        self.assertContains(
            response,
            'href="/workflows/audit/templates/"',
        )
        self.assertContains(
            response,
            'href="/workflows/audits/"',
        )

    def test_applicant_does_not_get_connect_salesforce_button(self):
        applicant = User.objects.create_user(
            username='dashboard-applicant',
            password='test-password',
        )
        applicant.profile.role = 'APPLICANT'
        applicant.profile.save()
        self.client.login(
            username='dashboard-applicant',
            password='test-password',
        )

        response = self.client.get(reverse('dashboard_home'))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Connect Salesforce')
