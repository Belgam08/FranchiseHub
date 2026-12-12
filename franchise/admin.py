from django.contrib import admin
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
    SalesforceSyncRecord,
)

admin.site.register(ApplicantProfile)
admin.site.register(ApplicationInvitation)
admin.site.register(AuditCriterion)
admin.site.register(AuditResponse)
admin.site.register(AuditTemplate)
admin.site.register(BrandOwnership)
admin.site.register(CorrectiveAction)
admin.site.register(FranchiseAgreement)
admin.site.register(FranchiseApplication)
admin.site.register(Outlet)
admin.site.register(OutletAudit)
admin.site.register(SalesforceSyncRecord)
