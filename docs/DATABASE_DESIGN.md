# Database Design

## Core entities

- `User` / `UserProfile`: authentication and application role
- `BrandOwnership`: Salesforce brand ownership and local brand manager
- `ApplicantProfile`: applicant investment, experience, location, and details
- `FranchiseApplication`: applicant opportunity applications and review status
- `ApplicationInvitation`: brand invitation to an applicant
- `FranchiseAgreement`: approved application agreement and lifecycle status
- `Outlet`: agreement-linked operational franchise location
- `AuditTemplate`: reusable brand audit template
- `AuditCriterion`: weighted template checklist item
- `OutletAudit`: scheduled or completed outlet audit
- `AuditResponse`: criterion result and comments
- `CorrectiveAction`: action associated with a failed audit response
- `SalesforceSyncRecord`: idempotency and safe synchronization status

## Key relationships

- User is one-to-one with UserProfile.
- Applicant is one-to-one with ApplicantProfile.
- Brand ownership belongs to a brand manager.
- Application belongs to an applicant and references Salesforce opportunity/brand IDs.
- Agreement is one-to-one with application.
- Outlet is one-to-one with agreement.
- Audit belongs to an outlet, template, and auditor.
- Audit response belongs to an audit and checklist criterion.
- Corrective action belongs to an audit and its failed response.

## Salesforce IDs

Salesforce 18-character IDs are stored locally on ApplicantProfile,
FranchiseApplication, FranchiseAgreement, Outlet, AuditTemplate, OutletAudit,
AuditCriterion, and CorrectiveAction. BrandOwnership already stores the
Salesforce brand ID.
