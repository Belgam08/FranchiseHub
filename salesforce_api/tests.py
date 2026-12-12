from unittest.mock import patch
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.test import RequestFactory
from django.urls import reverse
from .views import (
    SalesforceReauthenticationRequired,
    _salesforce_request,
)
from .sync_service import SalesforceSyncService
from franchise.models import SalesforceSyncRecord


class SalesforceOAuthFlowTests(TestCase):
    def test_metadata_status_requires_salesforce_session(self):
        user = User.objects.create_user(
            username='metadata-no-session',
            password='test-password',
        )
        user.profile.role = 'ADMIN'
        user.profile.save()
        self.client.login(
            username='metadata-no-session',
            password='test-password',
        )

        response = self.client.get(reverse('salesforce_metadata_status'))

        self.assertEqual(response.status_code, 401)
        self.assertIn(
            'Reconnect Salesforce',
            response.content.decode(),
        )

    def test_login_redirects_to_configured_ngrok_host(self):
        response = self.client.get(reverse('salesforce_login'))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            response['Location'].startswith(
                'https://maternity-trapdoor-penalty.ngrok-free.dev/'
            )
        )

    def test_login_authorization_url_includes_pkce_and_state(self):
        response = self.client.get(
            reverse('salesforce_login'),
            HTTP_HOST='maternity-trapdoor-penalty.ngrok-free.dev',
        )

        self.assertEqual(response.status_code, 302)
        location = response['Location']
        self.assertIn('code_challenge=', location)
        self.assertIn('code_challenge_method=S256', location)
        self.assertIn('state=', location)
        session = self.client.session
        self.assertIn('salesforce_code_verifier', session)
        self.assertIn('salesforce_oauth_state', session)

    @patch('salesforce_api.views.requests.post')
    def test_callback_validates_state_and_stores_session_tokens(self, mock_post):
        session = self.client.session
        session['salesforce_code_verifier'] = 'test-verifier'
        session['salesforce_oauth_state'] = 'test-state'
        session.save()
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            'access_token': 'test-access-token',
            'instance_url': 'https://example.salesforce.com',
            'refresh_token': 'test-refresh-token',
        }

        response = self.client.get(
            reverse('salesforce_callback'),
            {'code': 'test-code', 'state': 'test-state'},
            HTTP_HOST='maternity-trapdoor-penalty.ngrok-free.dev',
        )

        self.assertEqual(response.status_code, 302)
        session = self.client.session
        self.assertEqual(
            session['salesforce_access_token'],
            'test-access-token',
        )
        self.assertEqual(
            session['salesforce_instance_url'],
            'https://example.salesforce.com',
        )
        self.assertNotIn('salesforce_code_verifier', session)
        self.assertNotIn('salesforce_oauth_state', session)
        self.assertEqual(
            session['salesforce_refresh_token'],
            'test-refresh-token',
        )

    @patch('salesforce_api.views.requests.post')
    @patch('salesforce_api.views.requests.get')
    def test_expired_token_refreshes_and_retries(
        self,
        mock_get,
        mock_post,
    ):
        session = self.client.session
        session['salesforce_access_token'] = 'expired-token'
        session['salesforce_instance_url'] = 'https://example.salesforce.com'
        session['salesforce_refresh_token'] = 'test-refresh-token'
        session.save()
        expired = type('Response', (), {
            'status_code': 401,
        })()
        recovered = type('Response', (), {
            'status_code': 200,
        })()
        mock_get.side_effect = [expired, recovered]
        mock_post.return_value.status_code = 200
        mock_post.return_value.json.return_value = {
            'access_token': 'refreshed-token',
            'instance_url': 'https://example.salesforce.com',
        }

        request = RequestFactory().get('/test/')
        request.session = self.client.session
        request.session.save()
        response = _salesforce_request(
            request,
            'get',
            'https://example.salesforce.com/services/data/v60.0/query/',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(mock_get.call_count, 2)
        self.assertEqual(
            request.session['salesforce_access_token'],
            'refreshed-token',
        )

    @patch('salesforce_api.views.requests.post')
    @patch('salesforce_api.views.requests.get')
    def test_refresh_failure_clears_salesforce_session(
        self,
        mock_get,
        mock_post,
    ):
        mock_get.return_value.status_code = 401
        mock_post.return_value.status_code = 400
        session = self.client.session
        session['salesforce_access_token'] = 'expired-token'
        session['salesforce_instance_url'] = 'https://example.salesforce.com'
        session['salesforce_refresh_token'] = 'invalid-refresh-token'
        session.save()
        request = RequestFactory().get('/test/')
        request.session = self.client.session

        with self.assertRaises(SalesforceReauthenticationRequired):
            _salesforce_request(
                request,
                'get',
                'https://example.salesforce.com/services/data/v60.0/query/',
            )

        self.assertNotIn(
            'salesforce_refresh_token',
            request.session,
        )
class SalesforceSyncServiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='sync-manager',
            password='test-password',
        )
        self.user.profile.role = 'BRAND_MANAGER'
        self.user.profile.save()
        self.client.login(
            username='sync-manager',
            password='test-password',
        )
        session = self.client.session
        session['salesforce_access_token'] = 'test-token'
        session['salesforce_instance_url'] = 'https://example.salesforce.com'
        session.save()
        self.request = RequestFactory().get('/test/')
        self.request.user = self.user
        self.request.session = self.client.session

    @patch('salesforce_api.sync_service.SalesforceSyncService._api_helpers')
    def test_create_is_idempotent_after_success(self, mock_helpers):
        mock_api_base = lambda request: 'https://example.salesforce.com/services/data/v60.0'
        mock_response = type('Response', (), {
            'status_code': 201,
            'json': lambda self: {'Id': 'a071000000000001'},
        })()
        mock_request = lambda *args, **kwargs: mock_response
        mock_helpers.return_value = (mock_api_base, mock_request)
        service = SalesforceSyncService(self.request)

        first = service.create_record(
            'Brand__c',
            'brand:Test Brand:1',
            {'Name': 'Test Brand'},
        )
        second = service.create_record(
            'Brand__c',
            'brand:Test Brand:1',
            {'Name': 'Test Brand'},
        )

        self.assertEqual(first, 'a071000000000001')
        self.assertEqual(second, 'a071000000000001')
        self.assertEqual(
            SalesforceSyncRecord.objects.filter(
                object_name='Brand__c',
                local_object_id='brand:Test Brand:1',
                operation='CREATE',
                status='Succeeded',
            ).count(),
            1,
        )

    @patch('salesforce_api.sync_service.SalesforceSyncService._api_helpers')
    def test_failed_create_tracks_safe_error_and_retry(self, mock_helpers):
        mock_api_base = lambda request: 'https://example.salesforce.com/services/data/v60.0'
        mock_response = type('Response', (), {
            'status_code': 400,
        })()
        mock_request = lambda *args, **kwargs: mock_response
        mock_helpers.return_value = (mock_api_base, mock_request)
        service = SalesforceSyncService(self.request)

        result = service.create_record(
            'Franchise_Opportunity__c',
            'opportunity:Test:1',
            {'Name': 'Test'},
        )

        self.assertIsNone(result)
        record = SalesforceSyncRecord.objects.get(
            object_name='Franchise_Opportunity__c',
            local_object_id='opportunity:Test:1',
            operation='CREATE',
        )
        self.assertEqual(record.status, 'Failed')
        self.assertEqual(record.retry_count, 1)
        self.assertEqual(
            record.safe_error,
            'HTTP 400 during Salesforce create',
        )

    def test_unsupported_object_is_rejected(self):
        service = SalesforceSyncService(self.request)
        with self.assertRaises(ValueError):
            service.read_record(
                'Unsupported_Object__c',
                'a001000000000001',
            )

    def test_all_live_supported_objects_are_registered(self):
        expected = {
            'Brand__c',
            'Franchise_Opportunity__c',
            'Applicant__c',
            'Franchise_Application__c',
            'Franchise_Agreement__c',
            'Outlet__c',
            'Audit_Template__c',
            'Audit__c',
            'Audit_Checklist_Item__c',
            'Corrective_Action__c',
        }
        self.assertEqual(
            SalesforceSyncService.SUPPORTED_OBJECTS,
            expected,
        )

    def test_live_sync_is_disabled_by_default(self):
        service = SalesforceSyncService(self.request)
        self.assertFalse(service.live_sync_enabled())

    @override_settings(SALESFORCE_SYNC_ENABLED=True)
    @patch('salesforce_api.sync_service.SalesforceSyncService._api_helpers')
    def test_applicant_profile_maps_live_metadata_fields(self, mock_helpers):
        from franchise.models import ApplicantProfile

        profile = ApplicantProfile.objects.create(
            user=self.user,
            investment_capacity='250000.00',
            experience='3-5 Years',
            preferred_location='Mumbai',
            details='Experienced retail operator',
        )
        mock_api_base = lambda request: 'https://example.salesforce.com/services/data/v60.0'
        mock_response = type('Response', (), {
            'status_code': 201,
            'json': lambda self: {'Id': 'a001000000000001'},
        })()
        captured = {}

        def mock_request(*args, **kwargs):
            captured.update(kwargs)
            return mock_response

        mock_helpers.return_value = (mock_api_base, mock_request)
        service = SalesforceSyncService(self.request)

        profile = service.sync_local_object(profile)

        payload = captured['json']
        self.assertEqual(profile.salesforce_applicant_id, 'a001000000000001')
        self.assertEqual(payload['Preferred_Location__c'], 'Mumbai')
        self.assertEqual(payload['Business_Experience__c'], '3-5 Years')
        self.assertEqual(payload['Applicant_Status__c'], 'Profile Completed')

    @override_settings(SALESFORCE_SYNC_ENABLED=True)
    @patch('salesforce_api.sync_service.SalesforceSyncService._api_helpers')
    def test_corrective_action_maps_live_metadata_fields(self, mock_helpers):
        from franchise.models import (
            AuditCriterion,
            AuditTemplate,
            AuditResponse,
            BrandOwnership,
            CorrectiveAction,
            FranchiseAgreement,
            FranchiseApplication,
            Outlet,
            OutletAudit,
        )

        brand = BrandOwnership.objects.create(
            salesforce_brand_id='001000000000001',
            brand_name='Test Brand',
            manager=self.user,
        )
        template = AuditTemplate.objects.create(
            brand=brand,
            name='Test Template',
            salesforce_template_id='a0T000000000001',
        )
        criterion = AuditCriterion.objects.create(
            template=template,
            name='Clean floor',
        )
        applicant = User.objects.create_user(
            username='action-applicant',
            password='test-password',
        )
        application = FranchiseApplication.objects.create(
            applicant=applicant,
            salesforce_opportunity_id='006000000000001',
            opportunity_name='Test Opportunity',
            salesforce_brand_id='001000000000001',
            brand_name='Test Brand',
            status='Approved',
            salesforce_application_id='a0A000000000001',
        )
        agreement = FranchiseAgreement.objects.create(
            application=application,
            salesforce_brand_id='001000000000001',
            agreement_number='FH-ACTION-TEST',
            status='Signed',
            salesforce_agreement_id='a0G000000000001',
        )
        outlet = Outlet.objects.create(
            name='Test Outlet',
            location='Test Location',
            salesforce_brand_id='001000000000001',
            brand_name='Test Brand',
            agreement=agreement,
            salesforce_outlet_id='a0O000000000001',
        )
        auditor = User.objects.create_user(
            username='action-auditor',
            password='test-password',
        )
        audit = OutletAudit.objects.create(
            outlet=outlet,
            template=template,
            auditor=auditor,
            inspection_date='2026-12-12',
            salesforce_audit_id='a0U000000000001',
        )
        response = AuditResponse.objects.create(
            audit=audit,
            criterion=criterion,
            passed=False,
        )
        action = CorrectiveAction.objects.create(
            audit=audit,
            response=response,
            description='Clean the outlet floor',
            status='In Progress',
        )

        mock_api_base = lambda request: 'https://example.salesforce.com/services/data/v60.0'
        mock_response = type('Response', (), {
            'status_code': 201,
            'json': lambda self: {'Id': 'a0X000000000001'},
        })()
        captured = {}

        def mock_request(*args, **kwargs):
            captured.update(kwargs)
            return mock_response

        mock_helpers.return_value = (mock_api_base, mock_request)
        service = SalesforceSyncService(self.request)

        action = service.sync_local_object(action)

        payload = captured['json']
        self.assertEqual(action.salesforce_action_id, 'a0X000000000001')
        self.assertEqual(payload['Audit__c'], 'a0U000000000001')
        self.assertEqual(payload['Outlet__c'], 'a0O000000000001')
        self.assertEqual(payload['Action_Status__c'], 'In Progress')

    @override_settings(SALESFORCE_SYNC_ENABLED=True)
    @patch('salesforce_api.sync_service.SalesforceSyncService._api_helpers')
    def test_checklist_mapping_is_guarded_until_fields_are_visible(self, mock_helpers):
        from franchise.models import AuditCriterion, AuditTemplate, BrandOwnership

        brand = BrandOwnership.objects.create(
            salesforce_brand_id='001000000000002',
            brand_name='Checklist Brand',
            manager=self.user,
        )
        template = AuditTemplate.objects.create(
            brand=brand,
            name='Checklist Template',
            salesforce_template_id='a0T000000000002',
        )
        criterion = AuditCriterion.objects.create(
            template=template,
            name='Fire extinguisher',
            weight=3,
            required=True,
        )
        mock_api_base = lambda request: 'https://example.salesforce.com/services/data/v60.0'

        def mock_request(*args, **kwargs):
            response = type('Response', (), {
                'status_code': 200,
                'json': lambda self: {'fields': []},
            })()
            return response

        mock_helpers.return_value = (mock_api_base, mock_request)
        service = SalesforceSyncService(self.request)

        result = service.sync_local_object(criterion)

        self.assertEqual(result.salesforce_checklist_item_id, '')
        record = SalesforceSyncRecord.objects.get(
            object_name='Audit_Checklist_Item__c',
            local_object_id=str(criterion.id),
            operation='CREATE',
        )
        self.assertEqual(record.status, 'Skipped')


class ApplicantOpportunityVisibilityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='spider',
            password='test-password',
        )
        self.user.profile.role = 'APPLICANT'
        self.user.profile.save()
        self.client.login(username='spider', password='test-password')
        session = self.client.session
        session['salesforce_access_token'] = 'test-token'
        session['salesforce_instance_url'] = 'https://example.salesforce.com'
        session.save()

    @patch('salesforce_api.views.requests.get')
    def test_applicant_query_filters_active_verified_opportunities(self, mock_get):
        mock_get.side_effect = [
            type('Response', (), {
                'raise_for_status': lambda self: None,
                'json': lambda self: [{'url': '/services/data/v60.0'}],
            })(),
            type('Response', (), {
                'raise_for_status': lambda self: None,
                'json': lambda self: {'records': [{
                    'Id': '006TEST',
                    'Name': 'Test Opportunity',
                    'Opportunity_Status__c': 'Active',
                    'Brand__r': {'Name': 'Verified Brand'},
                }]},
            })(),
        ]

        response = self.client.get(reverse('opportunity_list'))

        self.assertEqual(response.status_code, 200)
        query = mock_get.call_args_list[1].kwargs['params']['q']
        self.assertIn("Opportunity_Status__c = 'Active'", query)
        self.assertIn("Brand__r.Registration_Status__c = 'Verified'", query)

    @patch('salesforce_api.views.requests.get')
    def test_admin_opportunity_query_is_unfiltered_by_status_or_brand(self, mock_get):
        self.user.profile.role = 'ADMIN'
        self.user.profile.save()
        mock_get.side_effect = [
            type('Response', (), {
                'raise_for_status': lambda self: None,
                'json': lambda self: [{'url': '/services/data/v60.0'}],
            })(),
            type('Response', (), {
                'raise_for_status': lambda self: None,
                'json': lambda self: {'records': []},
            })(),
        ]

        response = self.client.get(reverse('opportunity_list'))

        self.assertEqual(response.status_code, 200)
        query = mock_get.call_args_list[1].kwargs['params']['q']
        self.assertNotIn('WHERE Opportunity_Status__c', query)

    @patch('salesforce_api.views.requests.get')
    def test_outlet_manager_cannot_access_opportunities(self, mock_get):
        outlet_manager = User.objects.create_user(
            username='blocked-outlet-manager',
            password='test-password',
        )
        outlet_manager.profile.role = 'OUTLET_MANAGER'
        outlet_manager.profile.save()
        self.client.login(
            username='blocked-outlet-manager',
            password='test-password',
        )

        response = self.client.get(reverse('opportunity_list'))

        self.assertEqual(response.status_code, 403)
        mock_get.assert_not_called()

    @patch('salesforce_api.views.requests.get')
    def test_auditor_cannot_access_opportunities(self, mock_get):
        auditor = User.objects.create_user(
            username='blocked-auditor',
            password='test-password',
        )
        auditor.profile.role = 'AUDITOR'
        auditor.profile.save()
        self.client.login(username='blocked-auditor', password='test-password')

        response = self.client.get(reverse('opportunity_list'))

        self.assertEqual(response.status_code, 403)
        mock_get.assert_not_called()


class BrandRegistrationPermissionTests(TestCase):
    def setUp(self):
        self.applicant = User.objects.create_user(
            username='brand-access-applicant',
            password='test-password',
        )
        self.applicant.profile.role = 'APPLICANT'
        self.applicant.profile.save()
        self.client.login(
            username='brand-access-applicant',
            password='test-password',
        )
        session = self.client.session
        session['salesforce_access_token'] = 'test-token'
        session['salesforce_instance_url'] = 'https://example.salesforce.com'
        session.save()

    @patch('salesforce_api.views.requests.get')
    def test_applicant_cannot_register_brand(self, mock_get):
        mock_get.side_effect = [
            type('Response', (), {
                'raise_for_status': lambda self: None,
                'json': lambda self: [{'url': '/services/data/v60.0'}],
            })(),
            type('Response', (), {
                'raise_for_status': lambda self: None,
                'json': lambda self: {'records': []},
            })(),
        ]
        response = self.client.post(
            reverse('brand_list'),
            {
                'brand_name': 'Unauthorized Brand',
                'industry': 'Retail',
            },
        )
        self.assertEqual(response.status_code, 403)

    @patch('salesforce_api.views.requests.get')
    def test_applicant_brand_query_excludes_sensitive_fields(self, mock_get):
        mock_get.side_effect = [
            type('Response', (), {
                'raise_for_status': lambda self: None,
                'json': lambda self: [{'url': '/services/data/v60.0'}],
            })(),
            type('Response', (), {
                'raise_for_status': lambda self: None,
                'json': lambda self: {'records': []},
            })(),
        ]
        response = self.client.get(reverse('brand_list'))
        self.assertEqual(response.status_code, 200)
        query = mock_get.call_args_list[1].kwargs['params']['q']
        self.assertIn("Registration_Status__c = 'Verified'", query)
        self.assertNotIn('Company_Email__c', query)

    @patch('salesforce_api.views.requests.get')
    def test_auditor_cannot_access_brand_records(self, mock_get):
        auditor = User.objects.create_user(
            username='brand-blocked-auditor',
            password='test-password',
        )
        auditor.profile.role = 'AUDITOR'
        auditor.profile.save()
        self.client.login(
            username='brand-blocked-auditor',
            password='test-password',
        )
        response = self.client.get(reverse('brand_list'))
        self.assertEqual(response.status_code, 403)
        mock_get.assert_not_called()
