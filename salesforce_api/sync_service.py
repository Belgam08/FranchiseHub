from django.conf import settings
from django.utils import timezone
import requests

from franchise.models import SalesforceSyncRecord


class SalesforceSyncService:
    SUPPORTED_OBJECTS = {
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

    def __init__(self, request):
        self.request = request

    def _api_helpers(self):
        from .views import _salesforce_api_base, _salesforce_request
        return _salesforce_api_base, _salesforce_request

    def record_attempt(
        self,
        object_name,
        local_object_id,
        operation,
        salesforce_record_id='',
    ):
        record, _ = SalesforceSyncRecord.objects.update_or_create(
            object_name=object_name,
            local_object_id=str(local_object_id),
            operation=operation,
            defaults={
                'salesforce_record_id': salesforce_record_id,
                'status': 'Pending',
                'safe_error': '',
            },
        )
        return record

    def mark_succeeded(
        self,
        record,
        salesforce_record_id='',
    ):
        record.status = 'Succeeded'
        record.salesforce_record_id = (
            salesforce_record_id or record.salesforce_record_id
        )
        record.last_success_at = timezone.now()
        record.safe_error = ''
        record.save(update_fields=[
            'status',
            'salesforce_record_id',
            'last_success_at',
            'safe_error',
            'last_attempt_at',
        ])

    def mark_failed(self, record, safe_error):
        record.status = 'Failed'
        record.retry_count += 1
        record.safe_error = safe_error[:255]
        record.save(update_fields=[
            'status',
            'retry_count',
            'safe_error',
            'last_attempt_at',
        ])

    def mark_skipped(self, record, safe_error='Object metadata unavailable'):
        record.status = 'Skipped'
        record.safe_error = safe_error[:255]
        record.save(update_fields=[
            'status',
            'safe_error',
            'last_attempt_at',
        ])

    def read_record(self, object_name, salesforce_record_id):
        if object_name not in self.SUPPORTED_OBJECTS:
            raise ValueError('Salesforce object is not supported for synchronization.')
        sync = self.record_attempt(
            object_name,
            salesforce_record_id,
            'READ',
            salesforce_record_id,
        )
        from .views import SalesforceReauthenticationRequired
        try:
            api_base, salesforce_request = self._api_helpers()
            api_base = api_base(self.request)
            response = salesforce_request(
                self.request,
                'get',
                f'{api_base}/sobjects/{object_name}/{salesforce_record_id}',
                timeout=30,
            )
            if response.status_code != 200:
                self.mark_failed(
                    sync,
                    f'HTTP {response.status_code} during Salesforce read',
                )
                return None
            self.mark_succeeded(sync, salesforce_record_id)
            return response.json()
        except (
            SalesforceReauthenticationRequired,
            requests.RequestException,
            ValueError,
        ) as exc:
            self.mark_failed(sync, exc.__class__.__name__)
            raise

    def update_record(
        self,
        object_name,
        local_object_id,
        salesforce_record_id,
        payload,
    ):
        if object_name not in self.SUPPORTED_OBJECTS:
            raise ValueError('Salesforce object is not supported for synchronization.')
        sync = self.record_attempt(
            object_name,
            local_object_id,
            'UPDATE',
            salesforce_record_id,
        )
        from .views import SalesforceReauthenticationRequired
        try:
            api_base, salesforce_request = self._api_helpers()
            api_base = api_base(self.request)
            response = salesforce_request(
                self.request,
                'patch',
                f'{api_base}/sobjects/{object_name}/{salesforce_record_id}',
                json=payload,
                timeout=30,
            )
            if response.status_code != 204:
                self.mark_failed(
                    sync,
                    f'HTTP {response.status_code} during Salesforce update',
                )
                return False
            self.mark_succeeded(sync, salesforce_record_id)
            return True
        except (
            SalesforceReauthenticationRequired,
            requests.RequestException,
            ValueError,
        ) as exc:
            self.mark_failed(sync, exc.__class__.__name__)
            raise

    def create_record(
        self,
        object_name,
        local_object_id,
        payload,
    ):
        if object_name not in self.SUPPORTED_OBJECTS:
            raise ValueError('Salesforce object is not supported for synchronization.')
        existing = SalesforceSyncRecord.objects.filter(
            object_name=object_name,
            local_object_id=str(local_object_id),
            operation='CREATE',
            status='Succeeded',
        ).exclude(salesforce_record_id='').first()
        if existing:
            return existing.salesforce_record_id

        sync = self.record_attempt(
            object_name,
            local_object_id,
            'CREATE',
        )
        from .views import SalesforceReauthenticationRequired
        try:
            api_base, salesforce_request = self._api_helpers()
            api_base = api_base(self.request)
            response = salesforce_request(
                self.request,
                'post',
                f'{api_base}/sobjects/{object_name}/',
                json=payload,
                timeout=30,
            )
            if response.status_code != 201:
                self.mark_failed(
                    sync,
                    f'HTTP {response.status_code} during Salesforce create',
                )
                return None
            salesforce_record_id = response.json().get('Id', '')
            if not salesforce_record_id:
                self.mark_failed(sync, 'Salesforce create returned no record ID')
                return None
            self.mark_succeeded(sync, salesforce_record_id)
            return salesforce_record_id
        except (
            SalesforceReauthenticationRequired,
            requests.RequestException,
            ValueError,
        ) as exc:
            self.mark_failed(sync, exc.__class__.__name__)
            raise

    def retry_failed(self, object_name=None):
        queryset = SalesforceSyncRecord.objects.filter(status='Failed')
        if object_name:
            queryset = queryset.filter(object_name=object_name)
        retried = 0
        for record in queryset:
            record.status = 'Pending'
            record.retry_count += 1
            record.safe_error = ''
            record.save(update_fields=[
                'status',
                'retry_count',
                'safe_error',
                'last_attempt_at',
            ])
            retried += 1
        return retried

    def live_sync_enabled(self):
        return getattr(settings, 'SALESFORCE_SYNC_ENABLED', False)

    def checklist_fields_available(self):
        try:
            api_base, salesforce_request = self._api_helpers()
            api_base = api_base(self.request)
            response = salesforce_request(
                self.request,
                'get',
                f'{api_base}/sobjects/Audit_Checklist_Item__c/describe',
                timeout=30,
            )
            if response.status_code != 200:
                return False
            names = {
                field.get('name')
                for field in response.json().get('fields', [])
            }
            return {
                'Name',
                'Audit_Template__c',
                'Description__c',
                'Weight__c',
                'Required__c',
            }.issubset(names)
        except (requests.RequestException, ValueError):
            return False

    def sync_local_object(self, instance):
        if not self.live_sync_enabled():
            return instance

        from franchise.models import (
            ApplicantProfile,
            AuditCriterion,
            AuditTemplate,
            CorrectiveAction,
            FranchiseAgreement,
            FranchiseApplication,
            Outlet,
            OutletAudit,
        )

        if isinstance(instance, ApplicantProfile):
            experience = instance.experience.strip()
            experience_values = {'No Experience', '1-2 Years', '3-5 Years', '5+ Years'}
            payload = {
                'Name': instance.user.username,
                'Email__c': instance.user.email or None,
                'Preferred_Location__c': instance.preferred_location or None,
                'Investment_Capacity__c': (
                    float(instance.investment_capacity)
                    if instance.investment_capacity is not None else None
                ),
                'Business_Experience__c': experience if experience in experience_values else None,
                'Profile_Description__c': instance.details or None,
                'Applicant_Status__c': 'Profile Completed' if (
                    instance.preferred_location or instance.details or instance.experience
                ) else 'New',
            }
            return self._sync_instance(
                instance,
                'Applicant__c',
                'salesforce_applicant_id',
                payload,
            )

        if isinstance(instance, FranchiseApplication):
            profile = getattr(instance.applicant, 'applicant_profile', None)
            applicant_id = getattr(profile, 'salesforce_applicant_id', '') if profile else ''
            if not applicant_id:
                if profile:
                    profile = self.sync_local_object(profile)
                    applicant_id = profile.salesforce_applicant_id
            payload = {
                'Applicant__c': applicant_id or None,
                'Franchise_Opportunity__c': instance.salesforce_opportunity_id or None,
                'Application_Status__c': instance.status,
                'Rejection_Reason__c': instance.rejection_reason or None,
                'Evaluation_Remarks__c': (
                    instance.additional_information_request or None
                ),
            }
            return self._sync_instance(
                instance,
                'Franchise_Application__c',
                'salesforce_application_id',
                payload,
            )

        if isinstance(instance, FranchiseAgreement):
            application = instance.application
            payload = {
                'Franchise_Application__c': application.salesforce_application_id or None,
                'Brand__c': instance.salesforce_brand_id or None,
                'Agreement_Start_Date__c': (
                    instance.start_date.isoformat() if instance.start_date else None
                ),
                'Agreement_End_Date__c': (
                    instance.end_date.isoformat() if instance.end_date else None
                ),
                'Agreement_Fee__c': (
                    float(instance.fee) if instance.fee is not None else None
                ),
                'Agreement_Status__c': self._map_agreement_status(instance.status),
            }
            return self._sync_instance(
                instance,
                'Franchise_Agreement__c',
                'salesforce_agreement_id',
                payload,
            )

        if isinstance(instance, Outlet):
            agreement = instance.agreement
            application = agreement.application
            status_map = {
                'Setup': 'Setup in Progress',
                'Ready': 'Ready for Inspection',
                'Active': 'Active',
                'Suspended': 'Suspended',
            }
            payload = {
                'Name': instance.name,
                'Brand__c': instance.salesforce_brand_id or None,
                'Franchise_Application__c': (
                    application.salesforce_application_id or None
                ),
                'Franchise_Agreement__c': (
                    agreement.salesforce_agreement_id or None
                ),
                'Outlet_Location__c': instance.location,
                'Outlet_Status__c': status_map.get(
                    instance.operational_status,
                    'Setup in Progress',
                ),
                'Outlet_Manager_Name__c': (
                    instance.manager.get_full_name() or instance.manager.username
                    if instance.manager else None
                ),
            }
            return self._sync_instance(
                instance,
                'Outlet__c',
                'salesforce_outlet_id',
                payload,
            )

        if isinstance(instance, AuditTemplate):
            payload = {
                'Name': instance.name,
                'Brand__c': instance.brand.salesforce_brand_id or None,
                'Description__c': instance.description or None,
                'Template_Status__c': 'Active' if instance.is_active else 'Inactive',
            }
            return self._sync_instance(
                instance,
                'Audit_Template__c',
                'salesforce_template_id',
                payload,
            )

        if isinstance(instance, OutletAudit):
            status = 'Scheduled'
            if instance.completed:
                if float(instance.compliance_score) >= 80:
                    status = 'Compliant'
                elif float(instance.compliance_score) > 0:
                    status = 'Partially Compliant'
                else:
                    status = 'Non-Compliant'
            payload = {
                'Outlet__c': instance.outlet.salesforce_outlet_id or None,
                'Audit_Template__c': (
                    instance.template.salesforce_template_id or None
                ),
                'Auditor_Name__c': (
                    instance.auditor.get_full_name() or instance.auditor.username
                ),
                'Scheduled_Date__c': instance.inspection_date.isoformat(),
                'Audit_Date__c': (
                    instance.inspection_date.isoformat() if instance.completed else None
                ),
                'Audit_Score__c': float(instance.compliance_score),
                'Compliance_Status__c': status,
                'Audit_Remarks__c': instance.notes or None,
            }
            return self._sync_instance(
                instance,
                'Audit__c',
                'salesforce_audit_id',
                payload,
            )

        if isinstance(instance, CorrectiveAction):
            status_map = {
                'Open': 'Open',
                'In Progress': 'In Progress',
                'Resolved': 'Resolved',
                'Completed': 'Resolved',
                'Overdue': 'Overdue',
            }
            payload = {
                'Audit__c': instance.audit.salesforce_audit_id or None,
                'Outlet__c': instance.audit.outlet.salesforce_outlet_id or None,
                'Issue_Description__c': instance.description,
                'Assigned_To__c': (
                    instance.assigned_to.get_full_name() or instance.assigned_to.username
                    if instance.assigned_to else None
                ),
                'Due_Date__c': (
                    instance.due_date.isoformat() if instance.due_date else None
                ),
                'Action_Status__c': status_map.get(instance.status, 'Open'),
                'Resolution_Remarks__c': instance.closure_notes or None,
            }
            return self._sync_instance(
                instance,
                'Corrective_Action__c',
                'salesforce_action_id',
                payload,
            )

        if isinstance(instance, AuditCriterion):
            if not self.checklist_fields_available():
                sync = self.record_attempt(
                    'Audit_Checklist_Item__c',
                    instance.id,
                    'CREATE',
                )
                self.mark_skipped(
                    sync,
                    'Audit_Checklist_Item__c custom fields are not published',
                )
                return instance
            payload = {
                'Name': instance.name,
                'Audit_Template__c': (
                    instance.template.salesforce_template_id or None
                ),
                'Description__c': instance.description or None,
                'Weight__c': instance.weight,
                'Required__c': instance.required,
            }
            return self._sync_instance(
                instance,
                'Audit_Checklist_Item__c',
                'salesforce_checklist_item_id',
                payload,
            )

        raise ValueError('This Django model is not supported for Salesforce synchronization.')

    def _map_agreement_status(self, status):
        return {
            'Draft': 'Draft',
            'Pending': 'Sent',
            'Sent': 'Sent',
            'Signed': 'Signed',
            'Expired': 'Expired',
            'Cancelled': 'Terminated',
        }.get(status, 'Draft')

    def _sync_instance(
        self,
        instance,
        object_name,
        id_field,
        payload,
    ):
        salesforce_id = getattr(instance, id_field, '')
        if salesforce_id:
            success = self.update_record(
                object_name,
                instance.id,
                salesforce_id,
                payload,
            )
            if success:
                setattr(instance, id_field, salesforce_id)
                instance.save(update_fields=[id_field])
            return instance

        salesforce_id = self.create_record(
            object_name,
            f'{object_name}:{instance.id}',
            payload,
        )
        if salesforce_id:
            setattr(instance, id_field, salesforce_id)
            instance.save(update_fields=[id_field])
        return instance
