from django.db import models
from django.contrib.auth.models import User


class BrandOwnership(models.Model):
    salesforce_brand_id = models.CharField(max_length=18, unique=True)
    brand_name = models.CharField(max_length=255, blank=True)
    manager = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='owned_brands',
    )

    def __str__(self):
        return f"{self.brand_name or self.salesforce_brand_id} - {self.manager.username}"


class ApplicantProfile(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='applicant_profile',
    )
    investment_capacity = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    experience = models.CharField(max_length=500, blank=True)
    preferred_location = models.CharField(max_length=255, blank=True)
    details = models.TextField(blank=True)
    salesforce_applicant_id = models.CharField(
        max_length=18,
        blank=True,
        default='',
        db_index=True,
    )

    def __str__(self):
        return f"Applicant profile - {self.user.username}"


class FranchiseApplication(models.Model):
    STATUS_CHOICES = [
        ('Submitted', 'Submitted'),
        ('Under Review', 'Under Review'),
        ('Documents Verification', 'Documents Verification'),
        ('Eligibility Evaluation', 'Eligibility Evaluation'),
        ('Approved', 'Approved'),
        ('Rejected', 'Rejected'),
        ('Additional Information Required', 'Additional Information Required'),
    ]

    applicant = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='franchise_applications',
    )
    salesforce_opportunity_id = models.CharField(max_length=18)
    opportunity_name = models.CharField(max_length=255)
    salesforce_brand_id = models.CharField(max_length=18)
    brand_name = models.CharField(max_length=255)
    status = models.CharField(
        max_length=40,
        choices=STATUS_CHOICES,
        default='Submitted',
    )
    rejection_reason = models.TextField(blank=True)
    additional_information_request = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    salesforce_application_id = models.CharField(
        max_length=18,
        blank=True,
        default='',
        db_index=True,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['applicant', 'salesforce_opportunity_id'],
                name='unique_applicant_opportunity_application',
            )
        ]


class ApplicationInvitation(models.Model):
    applicant = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='franchise_invitations',
    )
    brand = models.ForeignKey(
        BrandOwnership,
        on_delete=models.CASCADE,
        related_name='invitations',
    )
    salesforce_opportunity_id = models.CharField(max_length=18)
    opportunity_name = models.CharField(max_length=255)
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class FranchiseAgreement(models.Model):
    STATUS_CHOICES = [
        ('Draft', 'Draft'),
        ('Pending', 'Pending'),
        ('Sent', 'Sent'),
        ('Signed', 'Signed'),
        ('Expired', 'Expired'),
        ('Cancelled', 'Cancelled'),
    ]

    application = models.OneToOneField(
        FranchiseApplication,
        on_delete=models.CASCADE,
        related_name='agreement',
    )
    salesforce_brand_id = models.CharField(max_length=18)
    agreement_number = models.CharField(max_length=100, unique=True)
    agreement_details = models.TextField(blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    fee = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    terms = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Draft')
    created_at = models.DateTimeField(auto_now_add=True)
    salesforce_agreement_id = models.CharField(
        max_length=18,
        blank=True,
        default='',
        db_index=True,
    )


class Outlet(models.Model):
    STATUS_CHOICES = [
        ('Setup', 'Setup'),
        ('Ready', 'Ready'),
        ('Active', 'Active'),
        ('Suspended', 'Suspended'),
    ]

    name = models.CharField(max_length=255)
    location = models.CharField(max_length=255)
    salesforce_brand_id = models.CharField(max_length=18)
    brand_name = models.CharField(max_length=255)
    agreement = models.OneToOneField(
        FranchiseAgreement,
        on_delete=models.CASCADE,
        related_name='outlet',
    )
    manager = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='managed_outlets',
    )
    operational_status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='Setup',
    )
    setup_ready = models.BooleanField(default=False)
    physical_location_confirmed = models.BooleanField(default=False)
    infrastructure_ready = models.BooleanField(default=False)
    equipment_ready = models.BooleanField(default=False)
    staff_ready = models.BooleanField(default=False)
    licenses_ready = models.BooleanField(default=False)
    operational_ready = models.BooleanField(default=False)
    setup_completion_date = models.DateField(null=True, blank=True)
    setup_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    salesforce_outlet_id = models.CharField(
        max_length=18,
        blank=True,
        default='',
        db_index=True,
    )


class AuditTemplate(models.Model):
    brand = models.ForeignKey(
        BrandOwnership,
        on_delete=models.CASCADE,
        related_name='audit_templates',
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    salesforce_template_id = models.CharField(
        max_length=18,
        blank=True,
        default='',
        db_index=True,
    )


class AuditCriterion(models.Model):
    template = models.ForeignKey(
        AuditTemplate,
        on_delete=models.CASCADE,
        related_name='criteria',
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    weight = models.PositiveIntegerField(default=1)
    required = models.BooleanField(default=True)
    salesforce_checklist_item_id = models.CharField(
        max_length=18,
        blank=True,
        default='',
        db_index=True,
    )


class OutletAudit(models.Model):
    outlet = models.ForeignKey(
        Outlet,
        on_delete=models.CASCADE,
        related_name='audits',
    )
    template = models.ForeignKey(
        AuditTemplate,
        on_delete=models.PROTECT,
        related_name='audits',
    )
    auditor = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name='conducted_audits',
    )
    follow_up_of = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='follow_ups',
    )
    inspection_date = models.DateField()
    notes = models.TextField(blank=True)
    compliance_score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
    )
    completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    salesforce_audit_id = models.CharField(
        max_length=18,
        blank=True,
        default='',
        db_index=True,
    )


class AuditResponse(models.Model):
    audit = models.ForeignKey(
        OutletAudit,
        on_delete=models.CASCADE,
        related_name='responses',
    )
    criterion = models.ForeignKey(
        AuditCriterion,
        on_delete=models.PROTECT,
        related_name='responses',
    )
    passed = models.BooleanField(default=False)
    score = models.PositiveIntegerField(default=0)
    comments = models.TextField(blank=True)


class CorrectiveAction(models.Model):
    STATUS_CHOICES = [
        ('Open', 'Open'),
        ('In Progress', 'In Progress'),
        ('Resolved', 'Resolved'),
        ('Completed', 'Completed'),
        ('Overdue', 'Overdue'),
    ]

    audit = models.ForeignKey(
        OutletAudit,
        on_delete=models.CASCADE,
        related_name='corrective_actions',
    )
    response = models.ForeignKey(
        AuditResponse,
        on_delete=models.CASCADE,
        related_name='corrective_actions',
    )
    description = models.TextField()
    due_date = models.DateField(null=True, blank=True)
    assigned_to = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_corrective_actions',
    )
    closure_notes = models.TextField(blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='Open',
    )
    salesforce_action_id = models.CharField(
        max_length=18,
        blank=True,
        default='',
        db_index=True,
    )


class SalesforceSyncRecord(models.Model):
    STATUS_CHOICES = [
        ('Pending', 'Pending'),
        ('Succeeded', 'Succeeded'),
        ('Failed', 'Failed'),
        ('Skipped', 'Skipped'),
    ]

    object_name = models.CharField(max_length=100)
    local_object_id = models.CharField(max_length=100)
    salesforce_record_id = models.CharField(
        max_length=18,
        blank=True,
        default='',
    )
    operation = models.CharField(max_length=20)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='Pending',
    )
    last_attempt_at = models.DateTimeField(auto_now=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    retry_count = models.PositiveIntegerField(default=0)
    safe_error = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['object_name', 'local_object_id', 'operation'],
                name='unique_salesforce_sync_operation',
            )
        ]
