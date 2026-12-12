from datetime import date
from django.utils import timezone
from decimal import Decimal, InvalidOperation
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.conf import settings
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
import requests
import logging
from .models import (
    ApplicantProfile,
    AuditCriterion,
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

logger = logging.getLogger(__name__)


def _sync_local_object(request, instance):
    if not request.session.get('salesforce_access_token'):
        return instance
    from salesforce_api.sync_service import SalesforceSyncService
    from salesforce_api.views import (
        SalesforceReauthenticationRequired,
    )
    try:
        return SalesforceSyncService(request).sync_local_object(instance)
    except ValueError as exc:
        logger.warning("Salesforce sync rejected local model: %s", exc)
        return instance
    except SalesforceReauthenticationRequired:
        logger.warning("Salesforce sync skipped because reauthorization is required")
        return instance
    except requests.RequestException:
        logger.warning("Salesforce sync request failed")
        return instance


def _role(request, role):
    if request.user.is_superuser:
        return role == 'ADMIN'
    return hasattr(request.user, 'profile') and request.user.profile.role == role


@login_required
def applicant_profile(request):
    if not _role(request, 'APPLICANT'):
        return HttpResponseForbidden('Applicant access required.')
    profile, _ = ApplicantProfile.objects.get_or_create(user=request.user)
    if request.method == 'POST':
        investment_capacity = request.POST.get('investment_capacity', '').strip()
        if investment_capacity:
            try:
                investment = Decimal(investment_capacity)
                if investment < 0:
                    return HttpResponseForbidden('Investment capacity cannot be negative.')
            except InvalidOperation:
                return HttpResponseForbidden('Invalid investment capacity.')
            profile.investment_capacity = investment
        else:
            profile.investment_capacity = None
        profile.experience = request.POST.get('experience', '').strip()
        profile.preferred_location = request.POST.get('preferred_location', '').strip()
        profile.details = request.POST.get('details', '').strip()
        profile.save()
        _sync_local_object(request, profile)
        return redirect('applicant_profile')
    return render(request, 'franchise/applicant_profile.html', {'profile': profile})


@login_required
def applicant_directory(request):
    if not _role(request, 'BRAND_MANAGER'):
        return HttpResponseForbidden('Brand Manager access required.')
    location = request.GET.get('location', '').strip()
    profiles = ApplicantProfile.objects.select_related('user').all()
    if location:
        profiles = profiles.filter(preferred_location__icontains=location)
    return render(request, 'franchise/applicant_directory.html', {'profiles': profiles})


@login_required
@require_POST
def invite_applicant(request, user_id):
    if not _role(request, 'BRAND_MANAGER'):
        return HttpResponseForbidden('Brand Manager access required.')
    applicant = get_object_or_404(User, id=user_id)
    opportunity_id = request.POST.get('opportunity_id', '').strip()
    opportunity_name = request.POST.get('opportunity_name', '').strip()
    brand_id = request.POST.get('brand_id', '').strip()
    brand = BrandOwnership.objects.filter(
        salesforce_brand_id=brand_id,
        manager=request.user,
    ).first()
    if not brand or not opportunity_id:
        return HttpResponseForbidden('Only the owning brand can invite applicants.')
    ApplicationInvitation.objects.create(
        applicant=applicant,
        brand=brand,
        salesforce_opportunity_id=opportunity_id,
        opportunity_name=opportunity_name,
        message=request.POST.get('message', '').strip(),
    )
    return redirect('applicant_directory')


@login_required
@require_POST
def apply_for_opportunity(request):
    if not _role(request, 'APPLICANT'):
        return HttpResponseForbidden('Applicant access required.')
    opportunity_id = request.POST.get('opportunity_id', '').strip()
    brand_id = request.POST.get('brand_id', '').strip()
    opportunity_name = request.POST.get('opportunity_name', '').strip()
    brand_name = request.POST.get('brand_name', '').strip()
    if not opportunity_id or not brand_id:
        return HttpResponseForbidden('Opportunity and brand are required.')
    if FranchiseApplication.objects.filter(
        applicant=request.user,
        salesforce_opportunity_id=opportunity_id,
    ).exists():
        return HttpResponseForbidden('You have already applied to this opportunity.')

    access_token = request.session.get('salesforce_access_token')
    instance_url = request.session.get('salesforce_instance_url')
    if not access_token or not instance_url:
        return HttpResponseForbidden('Salesforce is not connected.')

    try:
        from salesforce_api.views import (
            SalesforceReauthenticationRequired,
            _require_salesforce_reauthorization,
            _salesforce_api_base,
            _salesforce_request,
        )
        api_base = _salesforce_api_base(request)
        escaped_opportunity_id = opportunity_id.replace("\\", "\\\\").replace("'", "\\'")
        escaped_brand_id = brand_id.replace("\\", "\\\\").replace("'", "\\'")
        opportunity_soql = (
            "SELECT Id, Name, Brand__c, Opportunity_Status__c, "
            "Brand__r.Name, Brand__r.Registration_Status__c "
            "FROM Franchise_Opportunity__c "
            f"WHERE Id = '{escaped_opportunity_id}' "
            f"AND Brand__c = '{escaped_brand_id}' "
            "AND Opportunity_Status__c = 'Active' "
            "AND Brand__r.Registration_Status__c = 'Verified'"
        )
        opportunity_response = _salesforce_request(
            request,
            'get',
            f'{api_base}/query/',
            params={'q': opportunity_soql},
            timeout=30,
        )
        opportunity_response.raise_for_status()
        records = opportunity_response.json().get('records', [])
        if not records:
            return HttpResponseForbidden(
                'Applications are only accepted for Active opportunities from Verified brands.'
            )
        opportunity = records[0]
        opportunity_name = opportunity.get('Name') or opportunity_name
        brand_name = (opportunity.get('Brand__r') or {}).get('Name') or brand_name
    except SalesforceReauthenticationRequired:
        return _require_salesforce_reauthorization(request)
    except requests.RequestException:
        return HttpResponseForbidden(
            'Unable to verify this opportunity with Salesforce.'
        )

    application = FranchiseApplication.objects.create(
        applicant=request.user,
        salesforce_opportunity_id=opportunity_id,
        opportunity_name=opportunity_name,
        salesforce_brand_id=brand_id,
        brand_name=brand_name,
    )
    _sync_local_object(request, application)
    return redirect('my_applications')


@login_required
def my_applications(request):
    if not _role(request, 'APPLICANT'):
        return HttpResponseForbidden('Applicant access required.')
    applications = FranchiseApplication.objects.filter(applicant=request.user).order_by('-created_at')
    return render(request, 'franchise/my_applications.html', {'applications': applications})


@login_required
def brand_applications(request):
    if not _role(request, 'BRAND_MANAGER'):
        return HttpResponseForbidden('Brand Manager access required.')
    brand_ids = BrandOwnership.objects.filter(manager=request.user).values_list(
        'salesforce_brand_id', flat=True
    )
    applications = FranchiseApplication.objects.filter(
        salesforce_brand_id__in=brand_ids
    ).select_related('applicant', 'applicant__applicant_profile').order_by('-created_at')
    return render(request, 'franchise/brand_applications.html', {'applications': applications})


@login_required
@require_POST
def review_application(request, application_id):
    if not _role(request, 'BRAND_MANAGER'):
        return HttpResponseForbidden('Brand Manager access required.')
    application = get_object_or_404(FranchiseApplication, id=application_id)
    owned_ids = BrandOwnership.objects.filter(manager=request.user).values_list(
        'salesforce_brand_id', flat=True
    )
    if application.salesforce_brand_id not in owned_ids:
        return HttpResponseForbidden('This application belongs to another brand.')
    status = request.POST.get('status', '').strip()
    valid_statuses = dict(FranchiseApplication.STATUS_CHOICES)
    if status not in valid_statuses:
        return HttpResponseForbidden('Invalid application status.')
    allowed_transitions = {
        'Submitted': {'Under Review', 'Additional Information Required', 'Rejected'},
        'Under Review': {'Documents Verification', 'Eligibility Evaluation', 'Additional Information Required', 'Rejected'},
        'Documents Verification': {'Eligibility Evaluation', 'Additional Information Required', 'Rejected'},
        'Eligibility Evaluation': {'Approved', 'Rejected', 'Additional Information Required'},
        'Additional Information Required': {'Under Review', 'Documents Verification', 'Eligibility Evaluation', 'Rejected'},
        'Approved': set(),
        'Rejected': set(),
    }
    if status != application.status and status not in allowed_transitions.get(application.status, set()):
        return HttpResponseForbidden('Invalid application status transition.')
    application.status = status
    application.rejection_reason = request.POST.get('rejection_reason', '').strip()
    application.additional_information_request = request.POST.get(
        'additional_information_request', ''
    ).strip()
    application.save()
    _sync_local_object(request, application)
    return redirect('brand_applications')


@login_required
def agreement_list(request):
    if not (_role(request, 'BRAND_MANAGER') or _role(request, 'ADMIN')):
        return HttpResponseForbidden('Brand Manager access required.')
    agreements = FranchiseAgreement.objects.select_related('application')
    if _role(request, 'BRAND_MANAGER'):
        brand_ids = BrandOwnership.objects.filter(manager=request.user).values_list(
            'salesforce_brand_id', flat=True
        )
        agreements = agreements.filter(salesforce_brand_id__in=brand_ids)
    return render(request, 'franchise/agreement_list.html', {'agreements': agreements})


@login_required
def agreement_detail(request, agreement_id):
    agreement = get_object_or_404(
        FranchiseAgreement.objects.select_related('application', 'application__applicant'),
        id=agreement_id,
    )
    if _role(request, 'BRAND_MANAGER'):
        owned = BrandOwnership.objects.filter(
            manager=request.user,
            salesforce_brand_id=agreement.salesforce_brand_id,
        ).exists()
        if not owned:
            return HttpResponseForbidden('This agreement belongs to another brand.')
    elif not (_role(request, 'ADMIN') or _role(request, 'APPLICANT')):
        return HttpResponseForbidden('Agreement detail access required.')
    if _role(request, 'APPLICANT') and agreement.application.applicant_id != request.user.id:
        return HttpResponseForbidden('This agreement belongs to another applicant.')
    return render(request, 'franchise/agreement_detail.html', {'agreement': agreement})


@login_required
@require_POST
def create_agreement(request, application_id):
    if not _role(request, 'BRAND_MANAGER'):
        return HttpResponseForbidden('Brand Manager access required.')
    application = get_object_or_404(FranchiseApplication, id=application_id)
    owned_ids = BrandOwnership.objects.filter(manager=request.user).values_list(
        'salesforce_brand_id', flat=True
    )
    if application.salesforce_brand_id not in owned_ids or application.status != 'Approved':
        return HttpResponseForbidden('Only an approved application for your brand can receive an agreement.')
    if hasattr(application, 'agreement'):
        return HttpResponseForbidden('This application already has an agreement.')
    start_date_value = request.POST.get('start_date') or None
    end_date_value = request.POST.get('end_date') or None
    if start_date_value:
        try:
            start_date_value = date.fromisoformat(start_date_value)
        except ValueError:
            return HttpResponseForbidden('Invalid agreement start date.')
    if end_date_value:
        try:
            end_date_value = date.fromisoformat(end_date_value)
        except ValueError:
            return HttpResponseForbidden('Invalid agreement end date.')
    fee_value = None
    fee_text = request.POST.get('fee', '').strip()
    if fee_text:
        try:
            fee_value = Decimal(fee_text)
            if fee_value < 0:
                return HttpResponseForbidden('Agreement fee cannot be negative.')
        except InvalidOperation:
            return HttpResponseForbidden('Invalid agreement fee.')
    if start_date_value and end_date_value and end_date_value < start_date_value:
        return HttpResponseForbidden('Agreement end date cannot precede start date.')
    agreement, _ = FranchiseAgreement.objects.get_or_create(
        application=application,
        defaults={
            'salesforce_brand_id': application.salesforce_brand_id,
            'agreement_number': f"FH-{application.id}-{application.applicant_id}",
            'agreement_details': request.POST.get('agreement_details', '').strip(),
            'start_date': start_date_value,
            'end_date': end_date_value,
            'fee': fee_value,
            'terms': request.POST.get('terms', '').strip(),
            'status': 'Draft',
        },
    )
    _sync_local_object(request, agreement)
    return redirect('agreement_list')


@login_required
@require_POST
def update_agreement_status(request, agreement_id):
    agreement = get_object_or_404(FranchiseAgreement, id=agreement_id)
    if not (_role(request, 'BRAND_MANAGER') or _role(request, 'ADMIN')):
        return HttpResponseForbidden('Agreement management access required.')
    if _role(request, 'BRAND_MANAGER'):
        owned = BrandOwnership.objects.filter(
            manager=request.user,
            salesforce_brand_id=agreement.salesforce_brand_id,
        ).exists()
        if not owned:
            return HttpResponseForbidden('This agreement belongs to another brand.')
    status = request.POST.get('status', '').strip()
    if status not in dict(FranchiseAgreement.STATUS_CHOICES):
        return HttpResponseForbidden('Invalid agreement status.')
    allowed_transitions = {
        'Draft': {'Pending', 'Sent', 'Cancelled'},
        'Pending': {'Sent', 'Signed', 'Cancelled'},
        'Sent': {'Signed', 'Cancelled'},
        'Signed': {'Expired', 'Cancelled'},
        'Expired': set(),
        'Cancelled': set(),
    }
    if status != agreement.status and status not in allowed_transitions.get(agreement.status, set()):
        return HttpResponseForbidden('Invalid agreement status transition.')
    agreement.status = status
    agreement.save(update_fields=['status'])
    _sync_local_object(request, agreement)
    return redirect('agreement_list')


@login_required
def outlet_list(request):
    allowed = _role(request, 'ADMIN') or _role(request, 'BRAND_MANAGER') or _role(request, 'OUTLET_MANAGER')
    if not allowed:
        return HttpResponseForbidden('Outlet access required.')
    outlets = Outlet.objects.all()
    if _role(request, 'BRAND_MANAGER'):
        brand_ids = BrandOwnership.objects.filter(manager=request.user).values_list(
            'salesforce_brand_id', flat=True
        )
        outlets = outlets.filter(salesforce_brand_id__in=brand_ids)
    elif _role(request, 'OUTLET_MANAGER'):
        outlets = outlets.filter(manager=request.user)
    return render(request, 'franchise/outlet_list.html', {'outlets': outlets})


@login_required
def outlet_detail(request, outlet_id):
    outlet = get_object_or_404(Outlet.objects.select_related(
        'agreement',
        'agreement__application',
        'manager',
    ), id=outlet_id)
    if _role(request, 'BRAND_MANAGER'):
        owned = BrandOwnership.objects.filter(
            manager=request.user,
            salesforce_brand_id=outlet.salesforce_brand_id,
        ).exists()
        if not owned:
            return HttpResponseForbidden('This outlet belongs to another brand.')
    elif _role(request, 'OUTLET_MANAGER'):
        if outlet.manager_id != request.user.id:
            return HttpResponseForbidden('This is not your assigned outlet.')
    elif not _role(request, 'ADMIN'):
        return HttpResponseForbidden('Outlet detail access required.')
    audits = outlet.audits.select_related('template', 'auditor').order_by('-inspection_date')
    return render(request, 'franchise/outlet_detail.html', {
        'outlet': outlet,
        'audits': audits,
    })


@login_required
@require_POST
def update_outlet_setup(request, outlet_id):
    outlet = get_object_or_404(Outlet, id=outlet_id)
    allowed = _role(request, 'ADMIN')
    if _role(request, 'BRAND_MANAGER'):
        allowed = BrandOwnership.objects.filter(
            manager=request.user,
            salesforce_brand_id=outlet.salesforce_brand_id,
        ).exists()
    elif _role(request, 'OUTLET_MANAGER'):
        allowed = outlet.manager_id == request.user.id
    if not allowed:
        return HttpResponseForbidden('You cannot manage this outlet setup.')

    for field in (
        'physical_location_confirmed',
        'infrastructure_ready',
        'equipment_ready',
        'staff_ready',
        'licenses_ready',
        'operational_ready',
    ):
        setattr(outlet, field, request.POST.get(field) == 'on')
    outlet.setup_notes = request.POST.get('setup_notes', '').strip()
    setup_completion = request.POST.get('setup_completion_date', '').strip()
    if setup_completion:
        try:
            outlet.setup_completion_date = date.fromisoformat(setup_completion)
        except ValueError:
            return HttpResponseForbidden('Invalid setup completion date.')
    else:
        outlet.setup_completion_date = None

    required_fields = (
        outlet.physical_location_confirmed,
        outlet.infrastructure_ready,
        outlet.equipment_ready,
        outlet.staff_ready,
        outlet.licenses_ready,
        outlet.operational_ready,
    )
    if request.POST.get('setup_ready') == 'on':
        if not all(required_fields) or not outlet.setup_completion_date:
            return HttpResponseForbidden(
                'Setup Ready requires all setup conditions and a completion date.'
            )
        outlet.setup_ready = True
        outlet.operational_status = 'Ready'
    else:
        outlet.setup_ready = False
        if outlet.operational_status == 'Ready':
            outlet.operational_status = 'Setup'
    outlet.save()
    _sync_local_object(request, outlet)
    return redirect('outlet_detail', outlet_id=outlet.id)


@login_required
@require_POST
def create_outlet(request, agreement_id):
    if not _role(request, 'BRAND_MANAGER'):
        return HttpResponseForbidden('Brand Manager access required.')
    agreement = get_object_or_404(FranchiseAgreement, id=agreement_id)
    owned = BrandOwnership.objects.filter(
        manager=request.user,
        salesforce_brand_id=agreement.salesforce_brand_id,
    ).exists()
    if not owned:
        return HttpResponseForbidden('Outlet belongs to another brand.')
    if agreement.application.status != 'Approved':
        return HttpResponseForbidden('An approved application is required to create an outlet.')
    if agreement.status != 'Signed':
        return HttpResponseForbidden('This agreement cannot create an outlet.')
    if hasattr(agreement, 'outlet'):
        return HttpResponseForbidden('This agreement already has an outlet.')
    name = request.POST.get('name', '').strip()
    location = request.POST.get('location', '').strip()
    if not name or not location:
        return HttpResponseForbidden('Outlet name and location are required.')
    manager = None
    manager_id = request.POST.get('manager_id', '').strip()
    if manager_id:
        manager = User.objects.filter(id=manager_id, profile__role='OUTLET_MANAGER').first()
        if not manager:
            return HttpResponseForbidden('Invalid Outlet Manager.')
    outlet = Outlet.objects.create(
        name=name,
        location=location,
        salesforce_brand_id=agreement.salesforce_brand_id,
        brand_name=agreement.application.brand_name,
        agreement=agreement,
        manager=manager,
        operational_status='Setup',
    )
    _sync_local_object(request, outlet)
    return redirect('outlet_list')


@login_required
def audit_template_list(request):
    if not _role(request, 'BRAND_MANAGER'):
        return HttpResponseForbidden('Brand Manager access required.')
    brands = BrandOwnership.objects.filter(manager=request.user)
    templates = []
    seen = set()
    for template in AuditTemplate.objects.filter(
        brand__in=brands,
    ).prefetch_related('criteria').order_by('brand_id', 'name', 'id'):
        key = (template.brand_id, template.name)
        if key in seen:
            continue
        seen.add(key)
        templates.append(template)
    return render(request, 'franchise/audit_templates.html', {'brands': brands, 'templates': templates})


@login_required
@require_POST
def create_audit_template(request):
    if not _role(request, 'BRAND_MANAGER'):
        return HttpResponseForbidden('Brand Manager access required.')
    brand = get_object_or_404(
        BrandOwnership,
        id=request.POST.get('brand_id'),
        manager=request.user,
    )
    template, _ = AuditTemplate.objects.update_or_create(
        brand=brand,
        name=request.POST.get('name', '').strip(),
        defaults={'is_active': True},
    )
    existing_names = set(
        template.criteria.values_list('name', flat=True)
    )
    for line in request.POST.get('criteria', '').splitlines():
        name = line.strip()
        if name and name not in existing_names:
            criterion = AuditCriterion.objects.create(template=template, name=name)
            _sync_local_object(request, criterion)
            existing_names.add(name)
    _sync_local_object(request, template)
    return redirect('audit_templates')


@login_required
@require_POST
def update_audit_template(request, template_id):
    if not _role(request, 'BRAND_MANAGER'):
        return HttpResponseForbidden('Brand Manager access required.')
    template = get_object_or_404(AuditTemplate, id=template_id)
    owned = BrandOwnership.objects.filter(
        id=template.brand_id,
        manager=request.user,
    ).exists()
    if not owned:
        return HttpResponseForbidden('This audit template belongs to another brand.')
    template.name = request.POST.get('name', '').strip() or template.name
    template.description = request.POST.get('description', '').strip()
    template.is_active = request.POST.get('is_active') == 'on'
    template.save(update_fields=['name', 'description', 'is_active'])
    for criterion in template.criteria.all():
        name = request.POST.get(f"criterion_name_{criterion.id}", '').strip()
        weight = request.POST.get(f"criterion_weight_{criterion.id}", '').strip()
        if name:
            criterion.name = name
        if weight:
            try:
                criterion.weight = max(1, int(weight))
            except ValueError:
                pass
        criterion.save(update_fields=['name', 'weight'])
    _sync_local_object(request, criterion)
    _sync_local_object(request, template)
    return redirect('audit_templates')


@login_required
def audit_list(request):
    if not (_role(request, 'ADMIN') or _role(request, 'AUDITOR') or _role(request, 'BRAND_MANAGER') or _role(request, 'OUTLET_MANAGER')):
        return HttpResponseForbidden('Audit access required.')
    audits = OutletAudit.objects.select_related('outlet', 'template', 'auditor').all()
    if _role(request, 'AUDITOR'):
        audits = audits.filter(auditor=request.user)
    elif _role(request, 'BRAND_MANAGER'):
        brand_ids = BrandOwnership.objects.filter(manager=request.user).values_list(
            'salesforce_brand_id', flat=True
        )
        audits = audits.filter(outlet__salesforce_brand_id__in=brand_ids)
    elif _role(request, 'OUTLET_MANAGER'):
        audits = audits.filter(outlet__manager=request.user)
    context = {'audits': audits}
    if _role(request, 'BRAND_MANAGER'):
        brand_ids = BrandOwnership.objects.filter(manager=request.user).values_list(
            'salesforce_brand_id', flat=True
        )
        context['outlets'] = Outlet.objects.filter(
            salesforce_brand_id__in=brand_ids,
            setup_ready=True,
        )
        templates = AuditTemplate.objects.filter(
            brand__manager=request.user,
            is_active=True,
        ).select_related('brand').order_by('brand_id', 'name', 'id')
        unique_templates = []
        seen_templates = set()
        for template in templates:
            key = (template.brand_id, template.name)
            if key not in seen_templates:
                seen_templates.add(key)
                unique_templates.append(template)
        context['templates'] = unique_templates
        context['auditors'] = User.objects.filter(profile__role='AUDITOR')
    return render(request, 'franchise/audit_list.html', context)


@login_required
def audit_detail(request, audit_id):
    audit = get_object_or_404(
        OutletAudit.objects.select_related('outlet', 'template', 'auditor'),
        id=audit_id,
    )
    if _role(request, 'AUDITOR'):
        if audit.auditor_id != request.user.id:
            return HttpResponseForbidden('This audit is not assigned to you.')
    elif _role(request, 'BRAND_MANAGER'):
        owned = BrandOwnership.objects.filter(
            manager=request.user,
            salesforce_brand_id=audit.outlet.salesforce_brand_id,
        ).exists()
        if not owned:
            return HttpResponseForbidden('This audit belongs to another brand.')
    elif _role(request, 'OUTLET_MANAGER'):
        if audit.outlet.manager_id != request.user.id:
            return HttpResponseForbidden('This audit belongs to another outlet.')
    elif not _role(request, 'ADMIN'):
        return HttpResponseForbidden('Audit detail access required.')
    return render(request, 'franchise/audit_detail.html', {'audit': audit})


@login_required
@require_POST
def conduct_audit(request, audit_id):
    if not _role(request, 'AUDITOR'):
        return HttpResponseForbidden('Only auditors can conduct audits.')
    audit = get_object_or_404(OutletAudit, id=audit_id, auditor=request.user)
    if audit.completed:
        return HttpResponseForbidden('This audit is already completed.')
    criteria = list(audit.template.criteria.all())
    if not criteria:
        return HttpResponseForbidden('This audit template has no checklist criteria.')
    total_weight = sum(audit.template.criteria.values_list('weight', flat=True))
    passed_weight = 0
    due_date_text = request.POST.get('due_date', '').strip()
    corrective_due_date = None
    if due_date_text:
        try:
            corrective_due_date = date.fromisoformat(due_date_text)
        except ValueError:
            return HttpResponseForbidden('Invalid corrective action due date.')
    for criterion in criteria:
        passed_value = request.POST.get(f"criterion_{criterion.id}", '').strip()
        if passed_value not in {'Pass', 'Fail'}:
            return HttpResponseForbidden('Every checklist item requires a pass or fail response.')
        passed = passed_value == 'Pass'
        score = criterion.weight if passed else 0
        passed_weight += score
        AuditResponse.objects.update_or_create(
            audit=audit,
            criterion=criterion,
            defaults={
                'passed': passed,
                'score': score,
                'comments': request.POST.get(f"comments_{criterion.id}", '').strip(),
            },
        )
        if not passed:
            CorrectiveAction.objects.get_or_create(
                audit=audit,
                response=AuditResponse.objects.get(audit=audit, criterion=criterion),
                defaults={
                    'description': f"Correct failed criterion: {criterion.name}",
                    'due_date': corrective_due_date,
                },
            )
    audit.compliance_score = (
        (passed_weight / total_weight * 100) if total_weight else 0
    )
    audit.completed = True
    audit.notes = request.POST.get('notes', '').strip()
    audit.save()
    if audit.compliance_score >= 80:
        audit.outlet.operational_status = 'Active'
        audit.outlet.save(update_fields=['operational_status'])
    _sync_local_object(request, audit)
    for action in audit.corrective_actions.all():
        _sync_local_object(request, action)
    return redirect('audit_list')


@login_required
@require_POST
def close_corrective_action(request, action_id):
    action = get_object_or_404(CorrectiveAction, id=action_id)
    if _role(request, 'BRAND_MANAGER'):
        owned = BrandOwnership.objects.filter(
            manager=request.user,
            salesforce_brand_id=action.audit.outlet.salesforce_brand_id,
        ).exists()
        if not owned:
            return HttpResponseForbidden('This corrective action belongs to another brand.')
    elif _role(request, 'OUTLET_MANAGER'):
        if action.audit.outlet.manager_id != request.user.id:
            return HttpResponseForbidden('This corrective action belongs to another outlet.')
    elif not _role(request, 'ADMIN'):
        return HttpResponseForbidden('Corrective action management access required.')
    status = request.POST.get('status', '').strip()
    if status not in dict(CorrectiveAction.STATUS_CHOICES):
        return HttpResponseForbidden('Invalid corrective action status.')
    action.status = status
    action.closure_notes = request.POST.get('closure_notes', '').strip()
    assigned_to_id = request.POST.get('assigned_to', '').strip()
    if assigned_to_id:
        assigned_to = User.objects.filter(
            id=assigned_to_id,
            profile__role__in=['BRAND_MANAGER', 'OUTLET_MANAGER', 'AUDITOR', 'ADMIN'],
        ).first()
        if not assigned_to:
            return HttpResponseForbidden('Invalid responsible user.')
        action.assigned_to = assigned_to
    due_date = request.POST.get('due_date', '').strip()
    if due_date:
        try:
            action.due_date = date.fromisoformat(due_date)
        except ValueError:
            return HttpResponseForbidden('Invalid target completion date.')
    if status in ['Resolved', 'Completed']:
        action.closed_at = timezone.now()
    elif status in ['Open', 'In Progress', 'Overdue']:
        action.closed_at = None
    action.save()
    _sync_local_object(request, action)
    return redirect('audit_list')


@login_required
@require_POST
def create_audit(request):
    if not _role(request, 'BRAND_MANAGER'):
        return HttpResponseForbidden('Brand Manager access required.')
    outlet = get_object_or_404(Outlet, id=request.POST.get('outlet_id'))
    template = get_object_or_404(AuditTemplate, id=request.POST.get('template_id'))
    auditor = get_object_or_404(User, id=request.POST.get('auditor_id'), profile__role='AUDITOR')
    owned = BrandOwnership.objects.filter(
        manager=request.user,
        salesforce_brand_id=outlet.salesforce_brand_id,
    ).exists()
    if not owned:
        return HttpResponseForbidden('This outlet belongs to another brand.')
    if template.brand_id not in BrandOwnership.objects.filter(
        manager=request.user,
        salesforce_brand_id=outlet.salesforce_brand_id,
    ).values_list('id', flat=True):
        return HttpResponseForbidden('The template does not belong to this outlet brand.')
    if not template.is_active:
        return HttpResponseForbidden('The audit template is inactive.')
    if not template.criteria.exists():
        return HttpResponseForbidden('The audit template has no checklist criteria.')
    if not outlet.setup_ready:
        return HttpResponseForbidden('The outlet must be setup-ready before scheduling an audit.')
    inspection_date_text = request.POST.get('inspection_date', '').strip()
    if inspection_date_text:
        try:
            inspection_date = date.fromisoformat(inspection_date_text)
        except ValueError:
            return HttpResponseForbidden('Invalid audit inspection date.')
    else:
        inspection_date = date.today()
    follow_up_id = request.POST.get('follow_up_of') or None
    if follow_up_id:
        if not OutletAudit.objects.filter(
            id=follow_up_id,
            outlet=outlet,
        ).exists():
            return HttpResponseForbidden('The follow-up audit must belong to this outlet.')
    if OutletAudit.objects.filter(
        outlet=outlet,
        template=template,
        inspection_date=inspection_date,
    ).exists():
        return HttpResponseForbidden('This audit is already scheduled.')
    audit = OutletAudit.objects.create(
        outlet=outlet,
        template=template,
        auditor=auditor,
        follow_up_of_id=follow_up_id,
        inspection_date=inspection_date,
    )
    _sync_local_object(request, audit)
    return redirect('audit_list')
