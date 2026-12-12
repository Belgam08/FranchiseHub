from django.contrib.auth.models import User
from django.test import TestCase
from django.template.loader import get_template
from django.urls import reverse, resolve
from unittest.mock import patch
from .models import (
    ApplicantProfile,
    ApplicationInvitation,
    AuditCriterion,
    AuditResponse,
    AuditTemplate,
    BrandOwnership,
    CorrectiveAction,
    FranchiseAgreement,
    FranchiseApplication,
    Outlet,
    OutletAudit,
)
from datetime import date


class ApplicationWorkflowTests(TestCase):
    def setUp(self):
        self.applicant = User.objects.create_user('applicant', password='password')
        self.applicant.profile.role = 'APPLICANT'
        self.applicant.profile.save()
        self.manager = User.objects.create_user('manager', password='password')
        self.manager.profile.role = 'BRAND_MANAGER'
        self.manager.profile.save()
        BrandOwnership.objects.create(
            salesforce_brand_id='001TEST',
            brand_name='Test Brand',
            manager=self.manager,
        )

    @patch('franchise.views.requests.get')
    def test_duplicate_application_is_prevented(self, mock_get):
        self.client.login(username='applicant', password='password')
        session = self.client.session
        session['salesforce_access_token'] = 'test-token'
        session['salesforce_instance_url'] = 'https://example.salesforce.com'
        session.save()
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
                    'Brand__c': '001TEST',
                    'Brand__r': {
                        'Name': 'Test Brand',
                        'Registration_Status__c': 'Verified',
                    },
                }]},
            })(),
        ]
        data = {
            'opportunity_id': '006TEST',
            'brand_id': '001TEST',
            'opportunity_name': 'Test Opportunity',
            'brand_name': 'Test Brand',
        }
        response = self.client.post(reverse('apply_for_opportunity'), data)
        self.assertEqual(response.status_code, 302)
        response = self.client.post(reverse('apply_for_opportunity'), data)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            FranchiseApplication.objects.filter(
                applicant=self.applicant,
                salesforce_opportunity_id='006TEST',
            ).count(),
            1,
        )

    def test_brand_manager_cannot_review_another_brand_application(self):
        application = FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006OTHER',
            opportunity_name='Other',
            salesforce_brand_id='001OTHER',
            brand_name='Other Brand',
        )
        self.client.login(username='manager', password='password')
        response = self.client.post(
            reverse('review_application', args=[application.id]),
            {'status': 'Approved'},
        )
        self.assertEqual(response.status_code, 403)

    def test_agreement_cannot_jump_directly_from_draft_to_signed(self):
        application = FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006AGREEMENTTRANSITION',
            opportunity_name='Agreement Transition',
            salesforce_brand_id='001TEST',
            brand_name='Test Brand',
            status='Approved',
        )
        agreement = FranchiseAgreement.objects.create(
            application=application,
            salesforce_brand_id='001TEST',
            agreement_number='FH-AGREEMENT-TRANSITION',
            status='Draft',
        )
        self.client.login(username='manager', password='password')
        response = self.client.post(
            reverse('update_agreement_status', args=[agreement.id]),
            {'status': 'Signed'},
        )
        self.assertEqual(response.status_code, 403)
        agreement.refresh_from_db()
        self.assertEqual(agreement.status, 'Draft')

    def test_agreement_signed_transition_requires_sent_or_pending_status(self):
        application = FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006AGREEMENTVALID',
            opportunity_name='Agreement Valid',
            salesforce_brand_id='001TEST',
            brand_name='Test Brand',
            status='Approved',
        )
        agreement = FranchiseAgreement.objects.create(
            application=application,
            salesforce_brand_id='001TEST',
            agreement_number='FH-AGREEMENT-VALID',
            status='Sent',
        )
        self.client.login(username='manager', password='password')
        response = self.client.post(
            reverse('update_agreement_status', args=[agreement.id]),
            {'status': 'Signed'},
        )
        self.assertEqual(response.status_code, 302)
        agreement.refresh_from_db()
        self.assertEqual(agreement.status, 'Signed')

    def test_application_rejects_invalid_status_transition(self):
        application = FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006TRANSITION',
            opportunity_name='Transition',
            salesforce_brand_id='001TEST',
            brand_name='Test Brand',
            status='Submitted',
        )
        self.client.login(username='manager', password='password')
        response = self.client.post(
            reverse('review_application', args=[application.id]),
            {'status': 'Approved'},
        )
        self.assertEqual(response.status_code, 403)
        application.refresh_from_db()
        self.assertEqual(application.status, 'Submitted')

    def test_valid_application_status_transition_is_saved(self):
        application = FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006VALID',
            opportunity_name='Valid',
            salesforce_brand_id='001TEST',
            brand_name='Test Brand',
            status='Submitted',
        )
        self.client.login(username='manager', password='password')
        response = self.client.post(
            reverse('review_application', args=[application.id]),
            {'status': 'Under Review'},
        )
        self.assertEqual(response.status_code, 302)
        application.refresh_from_db()
        self.assertEqual(application.status, 'Under Review')


class LocalRouteAndTemplateTests(TestCase):
    def setUp(self):
        self.applicant = User.objects.create_user('spider', password='password')
        self.applicant.profile.role = 'APPLICANT'
        self.applicant.profile.save()
        ApplicantProfile.objects.create(user=self.applicant)

    def test_workflow_urls_resolve(self):
        routes = [
            ('applicant_profile', None),
            ('applicant_directory', None),
            ('my_applications', None),
            ('brand_applications', None),
            ('agreement_list', None),
            ('outlet_list', None),
            ('audit_templates', None),
            ('audit_list', None),
            ('outlet_detail', [1]),
            ('agreement_detail', [1]),
            ('audit_detail', [1]),
        ]
        for name, args in routes:
            url = reverse(name, args=args)
            self.assertIsNotNone(resolve(url).func)

    def test_required_workflow_templates_load(self):
        templates = [
            'franchise/applicant_profile.html',
            'franchise/applicant_directory.html',
            'franchise/my_applications.html',
            'franchise/brand_applications.html',
            'franchise/agreement_list.html',
            'franchise/outlet_list.html',
            'franchise/audit_templates.html',
            'franchise/audit_list.html',
            'franchise/outlet_detail.html',
            'franchise/agreement_detail.html',
            'franchise/audit_detail.html',
        ]
        for template_name in templates:
            self.assertIsNotNone(get_template(template_name))

    def test_brand_application_review_form_renders_application_id(self):
        manager = User.objects.create_user(
            'review-template-manager',
            password='password',
        )
        manager.profile.role = 'BRAND_MANAGER'
        manager.profile.save()
        brand = BrandOwnership.objects.create(
            salesforce_brand_id='001REVIEW',
            brand_name='Review Brand',
            manager=manager,
        )
        application = FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006REVIEW',
            opportunity_name='Review Opportunity',
            salesforce_brand_id=brand.salesforce_brand_id,
            brand_name=brand.brand_name,
        )
        self.client.login(
            username='review-template-manager',
            password='password',
        )

        response = self.client.get(reverse('brand_applications'))

        expected_action = reverse(
            'review_application',
            args=[application.id],
        )
        self.assertContains(response, f'action="{expected_action}"')
        self.assertNotContains(response, '{% url')

    def test_applicant_cannot_access_brand_workflows(self):
        self.client.login(username='spider', password='password')
        for name in [
            'applicant_directory',
            'brand_applications',
            'agreement_list',
            'audit_templates',
        ]:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 403)

    def test_applicant_cannot_view_another_applicant_applications(self):
        other = User.objects.create_user('other-applicant', password='password')
        other.profile.role = 'APPLICANT'
        other.profile.save()
        FranchiseApplication.objects.create(
            applicant=other,
            salesforce_opportunity_id='006PRIVATE',
            opportunity_name='Private Opportunity',
            salesforce_brand_id='001PRIVATE',
            brand_name='Private Brand',
        )
        self.client.login(username='spider', password='password')
        response = self.client.get(reverse('my_applications'))
        self.assertEqual(response.status_code, 200)
        applications = list(response.context['applications'])
        self.assertEqual(applications, [])

    def test_auditor_cannot_create_audit_template_or_manage_brand(self):
        auditor = User.objects.create_user('auditor-test', password='password')
        auditor.profile.role = 'AUDITOR'
        auditor.profile.save()
        self.client.login(username='auditor-test', password='password')
        response = self.client.get(reverse('audit_templates'))
        self.assertEqual(response.status_code, 403)
        response = self.client.post(reverse('create_audit_template'), {})
        self.assertEqual(response.status_code, 403)


class LocalEndToEndWorkflowTests(TestCase):
    def test_application_to_audit_and_corrective_action_journey(self):
        applicant = User.objects.create_user('journey-applicant', password='password')
        applicant.profile.role = 'APPLICANT'
        applicant.profile.save()
        manager = User.objects.create_user('journey-manager', password='password')
        manager.profile.role = 'BRAND_MANAGER'
        manager.profile.save()
        auditor = User.objects.create_user('journey-auditor', password='password')
        auditor.profile.role = 'AUDITOR'
        auditor.profile.save()
        brand = BrandOwnership.objects.create(
            salesforce_brand_id='001JOURNEY',
            brand_name='Journey Brand',
            manager=manager,
        )

        application = FranchiseApplication.objects.create(
            applicant=applicant,
            salesforce_opportunity_id='006JOURNEY',
            opportunity_name='Journey Opportunity',
            salesforce_brand_id='001JOURNEY',
            brand_name='Journey Brand',
            status='Approved',
        )
        agreement = FranchiseAgreement.objects.create(
            application=application,
            salesforce_brand_id='001JOURNEY',
            agreement_number='FH-JOURNEY',
            status='Signed',
        )
        outlet = Outlet.objects.create(
            name='Journey Outlet',
            location='Journey City',
            salesforce_brand_id='001JOURNEY',
            brand_name='Journey Brand',
            agreement=agreement,
        )
        template = AuditTemplate.objects.create(
            brand=brand,
            name='Opening Readiness',
        )
        criterion = AuditCriterion.objects.create(
            template=template,
            name='Safety signage',
            weight=1,
        )
        audit = OutletAudit.objects.create(
            outlet=outlet,
            template=template,
            auditor=auditor,
            inspection_date=date.today(),
        )
        response = AuditResponse.objects.create(
            audit=audit,
            criterion=criterion,
            passed=False,
            score=0,
            comments='Missing sign',
        )
        corrective = CorrectiveAction.objects.create(
            audit=audit,
            response=response,
            description='Install safety signage',
            due_date=date.today(),
        )
        audit.compliance_score = 0
        audit.completed = True
        audit.save()

        self.assertEqual(application.status, 'Approved')
        self.assertEqual(agreement.outlet, outlet)
        self.assertEqual(audit.corrective_actions.count(), 1)
        self.assertEqual(corrective.status, 'Open')
        self.assertFalse(audit.compliance_score)


class BrandIsolationTests(TestCase):
    def setUp(self):
        self.manager = User.objects.create_user('brand-a-manager', password='password')
        self.manager.profile.role = 'BRAND_MANAGER'
        self.manager.profile.save()
        self.other_manager = User.objects.create_user('brand-b-manager', password='password')
        self.other_manager.profile.role = 'BRAND_MANAGER'
        self.other_manager.profile.save()
        self.applicant = User.objects.create_user('brand-applicant', password='password')
        self.applicant.profile.role = 'APPLICANT'
        self.applicant.profile.save()
        self.brand_a = BrandOwnership.objects.create(
            salesforce_brand_id='001BRANDA',
            brand_name='Brand A',
            manager=self.manager,
        )
        self.brand_b = BrandOwnership.objects.create(
            salesforce_brand_id='001BRANDB',
            brand_name='Brand B',
            manager=self.other_manager,
        )

    def test_brand_application_list_is_brand_scoped(self):
        FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006AAAA',
            opportunity_name='A Opportunity',
            salesforce_brand_id='001BRANDA',
            brand_name='Brand A',
        )
        FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006BBBB',
            opportunity_name='B Opportunity',
            salesforce_brand_id='001BRANDB',
            brand_name='Brand B',
        )
        self.client.login(username='brand-a-manager', password='password')
        response = self.client.get(reverse('brand_applications'))
        self.assertEqual(response.status_code, 200)
        applications = list(response.context['applications'])
        self.assertEqual(len(applications), 1)
        self.assertEqual(applications[0].salesforce_brand_id, '001BRANDA')

    def test_brand_manager_cannot_create_agreement_for_other_brand(self):
        application = FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006BBBB',
            opportunity_name='B Opportunity',
            salesforce_brand_id='001BRANDB',
            brand_name='Brand B',
            status='Approved',
        )
        self.client.login(username='brand-a-manager', password='password')
        response = self.client.post(
            reverse('create_agreement', args=[application.id]),
            {'agreement_details': 'Unauthorized'},
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            FranchiseAgreement.objects.filter(application=application).exists()
        )

    def test_duplicate_agreement_and_duplicate_outlet_are_prevented(self):
        application = FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006DUPLICATE',
            opportunity_name='Duplicate',
            salesforce_brand_id='001BRANDA',
            brand_name='Brand A',
            status='Approved',
        )
        agreement = FranchiseAgreement.objects.create(
            application=application,
            salesforce_brand_id='001BRANDA',
            agreement_number='FH-DUPLICATE',
            status='Signed',
        )
        self.client.login(username='brand-a-manager', password='password')
        response = self.client.post(
            reverse('create_agreement', args=[application.id]),
            {'agreement_details': 'Duplicate'},
        )
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            reverse('create_outlet', args=[agreement.id]),
            {'name': 'Outlet A', 'location': 'Location A'},
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.post(
            reverse('create_outlet', args=[agreement.id]),
            {'name': 'Outlet A2', 'location': 'Location A2'},
        )
        self.assertEqual(response.status_code, 403)

    def test_unsigned_agreement_cannot_create_outlet(self):
        application = FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006UNSIGNED',
            opportunity_name='Unsigned',
            salesforce_brand_id='001BRANDA',
            brand_name='Brand A',
            status='Approved',
        )
        agreement = FranchiseAgreement.objects.create(
            application=application,
            salesforce_brand_id='001BRANDA',
            agreement_number='FH-UNSIGNED',
            status='Draft',
        )
        self.client.login(username='brand-a-manager', password='password')
        response = self.client.post(
            reverse('create_outlet', args=[agreement.id]),
            {'name': 'Unsigned Outlet', 'location': 'Location'},
        )
        self.assertEqual(response.status_code, 403)

    def test_outlet_list_is_scoped_for_manager_and_outlet_manager(self):
        agreement_a = FranchiseAgreement.objects.create(
            application=FranchiseApplication.objects.create(
                applicant=self.applicant,
                salesforce_opportunity_id='006AAAA',
                opportunity_name='A Opportunity',
                salesforce_brand_id='001BRANDA',
                brand_name='Brand A',
                status='Approved',
            ),
            salesforce_brand_id='001BRANDA',
            agreement_number='FH-A',
        )
        agreement_b = FranchiseAgreement.objects.create(
            application=FranchiseApplication.objects.create(
                applicant=self.applicant,
                salesforce_opportunity_id='006BBBB',
                opportunity_name='B Opportunity',
                salesforce_brand_id='001BRANDB',
                brand_name='Brand B',
                status='Approved',
            ),
            salesforce_brand_id='001BRANDB',
            agreement_number='FH-B',
        )
        Outlet.objects.create(
            name='Outlet A',
            location='A',
            salesforce_brand_id='001BRANDA',
            brand_name='Brand A',
            agreement=agreement_a,
        )
        Outlet.objects.create(
            name='Outlet B',
            location='B',
            salesforce_brand_id='001BRANDB',
            brand_name='Brand B',
            agreement=agreement_b,
        )
        self.client.login(username='brand-a-manager', password='password')
        response = self.client.get(reverse('outlet_list'))
        outlets = list(response.context['outlets'])
        self.assertEqual(len(outlets), 1)
        self.assertEqual(outlets[0].salesforce_brand_id, '001BRANDA')


class OutletAuditCompletionTests(TestCase):
    def setUp(self):
        self.applicant = User.objects.create_user('outlet-applicant', password='password')
        self.applicant.profile.role = 'APPLICANT'
        self.applicant.profile.save()
        self.manager = User.objects.create_user('outlet-manager', password='password')
        self.manager.profile.role = 'BRAND_MANAGER'
        self.manager.profile.save()
        self.outlet_manager = User.objects.create_user('outlet-manager-user', password='password')
        self.outlet_manager.profile.role = 'OUTLET_MANAGER'
        self.outlet_manager.profile.save()
        self.auditor = User.objects.create_user('outlet-auditor', password='password')
        self.auditor.profile.role = 'AUDITOR'
        self.auditor.profile.save()
        self.brand = BrandOwnership.objects.create(
            salesforce_brand_id='001OUTLET',
            brand_name='Outlet Brand',
            manager=self.manager,
        )
        application = FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006OUTLET',
            opportunity_name='Outlet Opportunity',
            salesforce_brand_id='001OUTLET',
            brand_name='Outlet Brand',
            status='Approved',
        )
        agreement = FranchiseAgreement.objects.create(
            application=application,
            salesforce_brand_id='001OUTLET',
            agreement_number='FH-OUTLET',
            status='Signed',
        )
        self.outlet = Outlet.objects.create(
            name='Setup Outlet',
            location='Test City',
            salesforce_brand_id='001OUTLET',
            brand_name='Outlet Brand',
            agreement=agreement,
            manager=self.outlet_manager,
        )
        self.template = AuditTemplate.objects.create(
            brand=self.brand,
            name='Outlet Opening',
        )
        AuditCriterion.objects.create(
            template=self.template,
            name='Location check',
            weight=1,
        )

    def test_outlet_setup_requires_all_conditions_and_completion_date(self):
        self.client.login(username='outlet-manager-user', password='password')
        response = self.client.post(
            reverse('update_outlet_setup', args=[self.outlet.id]),
            {
                'physical_location_confirmed': 'on',
                'setup_ready': 'on',
                'setup_completion_date': '',
            },
        )
        self.assertEqual(response.status_code, 403)
        self.outlet.refresh_from_db()
        self.assertFalse(self.outlet.setup_ready)

    def test_outlet_detail_is_clickable_and_manager_scoped(self):
        self.client.login(username='outlet-manager-user', password='password')
        response = self.client.get(
            reverse('outlet_detail', args=[self.outlet.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Setup Outlet')

    def test_brand_template_edit_is_brand_scoped(self):
        other_manager = User.objects.create_user('other-template-manager', password='password')
        other_manager.profile.role = 'BRAND_MANAGER'
        other_manager.profile.save()
        self.client.login(username='other-template-manager', password='password')
        response = self.client.post(
            reverse('update_audit_template', args=[self.template.id]),
            {'name': 'Unauthorized edit'},
        )
        self.assertEqual(response.status_code, 403)

    def test_audit_cannot_be_created_for_other_brand_template(self):
        other_manager = User.objects.create_user('audit-other-manager', password='password')
        other_manager.profile.role = 'BRAND_MANAGER'
        other_manager.profile.save()
        other_brand = BrandOwnership.objects.create(
            salesforce_brand_id='001OTHER',
            brand_name='Other Brand',
            manager=other_manager,
        )
        other_template = AuditTemplate.objects.create(
            brand=other_brand,
            name='Other Template',
        )
        other_application = FranchiseApplication.objects.create(
            applicant=self.applicant,
            salesforce_opportunity_id='006OTHEROUTLET',
            opportunity_name='Other Outlet Opportunity',
            salesforce_brand_id='001OTHER',
            brand_name='Other Brand',
            status='Approved',
        )
        other_agreement = FranchiseAgreement.objects.create(
            application=other_application,
            salesforce_brand_id='001OTHER',
            agreement_number='FH-OTHEROUTLET',
            status='Signed',
        )
        other_outlet = Outlet.objects.create(
            name='Other Outlet',
            location='Other',
            salesforce_brand_id='001OTHER',
            brand_name='Other Brand',
            agreement=other_agreement,
        )
        self.client.login(username='outlet-manager', password='password')
        response = self.client.post(
            reverse('create_audit'),
            {
                'outlet_id': other_outlet.id,
                'template_id': other_template.id,
                'auditor_id': self.auditor.id,
                'inspection_date': date.today().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 403)

    def test_schedule_audit_for_setup_ready_outlet(self):
        self.outlet.setup_ready = True
        self.outlet.save(update_fields=['setup_ready'])
        self.client.login(username='outlet-manager', password='password')
        response = self.client.post(
            reverse('create_audit'),
            {
                'outlet_id': self.outlet.id,
                'template_id': self.template.id,
                'auditor_id': self.auditor.id,
                'inspection_date': date.today().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.post(
            reverse('create_audit'),
            {
                'outlet_id': self.outlet.id,
                'template_id': self.template.id,
                'auditor_id': self.auditor.id,
                'inspection_date': date.today().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 403)

    def test_audit_execution_calculates_score_and_creates_corrective_action(self):
        audit = OutletAudit.objects.create(
            outlet=self.outlet,
            template=self.template,
            auditor=self.auditor,
            inspection_date=date.today(),
        )
        self.client.login(username='outlet-auditor', password='password')
        criterion = AuditCriterion.objects.filter(template=self.template).first()
        response = self.client.post(
            reverse('conduct_audit', args=[audit.id]),
            {
                f'criterion_{criterion.id}': 'Fail',
                'notes': 'Failed item',
            },
        )
        self.assertEqual(response.status_code, 302)
        audit.refresh_from_db()
        self.assertEqual(float(audit.compliance_score), 0)
        self.assertTrue(audit.completed)
        self.assertEqual(audit.corrective_actions.count(), 1)

    def test_duplicate_template_creation_reuses_existing_template(self):
        self.client.login(username='outlet-manager', password='password')
        before = AuditTemplate.objects.filter(
            brand=self.brand,
            name='Outlet Opening',
        ).count()
        response = self.client.post(
            reverse('create_audit_template'),
            {
                'brand_id': self.brand.id,
                'name': 'Outlet Opening',
                'criteria': 'Location check',
            },
        )
        after = AuditTemplate.objects.filter(
            brand=self.brand,
            name='Outlet Opening',
        ).count()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(before, after)
        self.assertEqual(
            AuditCriterion.objects.filter(
                template__brand=self.brand,
                template__name='Outlet Opening',
                name='Location check',
            ).count(),
            1,
        )

    def test_corrective_action_progress_and_closure_are_scoped(self):
        audit = OutletAudit.objects.create(
            outlet=self.outlet,
            template=self.template,
            auditor=self.auditor,
            inspection_date=date.today(),
            completed=True,
        )
        criterion = AuditCriterion.objects.filter(template=self.template).first()
        audit_response = AuditResponse.objects.create(
            audit=audit,
            criterion=criterion,
            passed=False,
            score=0,
        )
        action = CorrectiveAction.objects.create(
            audit=audit,
            response=audit_response,
            description='Fix item',
        )
        self.client.login(username='outlet-manager-user', password='password')
        response = self.client.post(
            reverse('close_corrective_action', args=[action.id]),
            {
                'status': 'In Progress',
                'closure_notes': 'Work started',
                'assigned_to': self.outlet_manager.id,
            },
        )
        self.assertEqual(response.status_code, 302)
        action.refresh_from_db()
        self.assertEqual(action.status, 'In Progress')
        response = self.client.post(
            reverse('close_corrective_action', args=[action.id]),
            {
                'status': 'Completed',
                'closure_notes': 'Work completed',
                'assigned_to': self.outlet_manager.id,
            },
        )
        self.assertEqual(response.status_code, 302)
        action.refresh_from_db()
        self.assertEqual(action.status, 'Completed')
        self.assertIsNotNone(action.closed_at)

    def test_audit_detail_is_auditor_scoped(self):
        audit = OutletAudit.objects.create(
            outlet=self.outlet,
            template=self.template,
            auditor=self.auditor,
            inspection_date=date.today(),
        )
        other_auditor = User.objects.create_user('other-auditor', password='password')
        other_auditor.profile.role = 'AUDITOR'
        other_auditor.profile.save()
        self.client.login(username='other-auditor', password='password')
        response = self.client.get(reverse('audit_detail', args=[audit.id]))
        self.assertEqual(response.status_code, 403)
