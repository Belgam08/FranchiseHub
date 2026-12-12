
from django.shortcuts import render
from django.contrib.auth.decorators import login_required
from accounts.models import UserProfile
from franchise.models import (
    BrandOwnership,
    FranchiseApplication,
    Outlet,
    OutletAudit,
)


def home(request):
    return render(request, 'home.html')


@login_required
def dashboard_home(request):

    profile, created = UserProfile.objects.get_or_create(
        user=request.user
    )

    role = profile.role
    if request.user.is_superuser:
        role = 'ADMIN'

    if role == 'ADMIN':
        dashboard_type = 'admin'

    elif role == 'BRAND_MANAGER':
        dashboard_type = 'brand_manager'

    elif role == 'APPLICANT':
        dashboard_type = 'applicant'

    elif role == 'AUDITOR':
        dashboard_type = 'auditor'

    elif role == 'OUTLET_MANAGER':
        dashboard_type = 'outlet_manager'

    else:
        dashboard_type = 'applicant'

    application_queryset = FranchiseApplication.objects.all()
    approval_count = application_queryset.filter(status='Approved').count()
    rejection_count = application_queryset.filter(status='Rejected').count()
    outlet_queryset = Outlet.objects.all()
    audit_queryset = OutletAudit.objects.all()

    if role == 'BRAND_MANAGER':
        brand_ids = BrandOwnership.objects.filter(
            manager=request.user
        ).values_list('salesforce_brand_id', flat=True)
        application_queryset = application_queryset.filter(
            salesforce_brand_id__in=brand_ids
        )
        approval_count = application_queryset.filter(status='Approved').count()
        rejection_count = application_queryset.filter(status='Rejected').count()
        outlet_queryset = outlet_queryset.filter(
            salesforce_brand_id__in=brand_ids
        )
        audit_queryset = audit_queryset.filter(
            outlet__salesforce_brand_id__in=brand_ids
        )
    elif role == 'APPLICANT':
        application_queryset = application_queryset.filter(
            applicant=request.user
        )
        approval_count = application_queryset.filter(status='Approved').count()
        rejection_count = application_queryset.filter(status='Rejected').count()
        outlet_queryset = Outlet.objects.none()
        audit_queryset = OutletAudit.objects.none()
    elif role == 'AUDITOR':
        application_queryset = FranchiseApplication.objects.none()
        approval_count = 0
        rejection_count = 0
        outlet_queryset = Outlet.objects.filter(
            audits__auditor=request.user
        ).distinct()
        audit_queryset = audit_queryset.filter(auditor=request.user)
    elif role == 'OUTLET_MANAGER':
        application_queryset = FranchiseApplication.objects.none()
        approval_count = 0
        rejection_count = 0
        outlet_queryset = outlet_queryset.filter(manager=request.user)
        audit_queryset = audit_queryset.filter(outlet__manager=request.user)

    return render(
        request,
        'dashboard.html',
        {
            'profile': profile,
            'dashboard_type': dashboard_type,
            'application_count': application_queryset.count(),
            'approval_count': approval_count,
            'rejection_count': rejection_count,
            'active_outlet_count': outlet_queryset.filter(
                operational_status='Active'
            ).count(),
            'audit_count': audit_queryset.count(),
            'compliance_average': round(
                sum(
                    float(score)
                    for score in audit_queryset.values_list(
                        'compliance_score',
                        flat=True,
                    )
                ) / audit_queryset.count()
                if audit_queryset.count() else 0,
                2,
            ),
        }
    )
