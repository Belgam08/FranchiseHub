from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.contrib.auth.models import User

from franchise.models import (
    ApplicantProfile,
    AuditCriterion,
    AuditTemplate,
    BrandOwnership,
    FranchiseAgreement,
    FranchiseApplication,
    Outlet,
)


class Command(BaseCommand):
    help = 'Create realistic local demonstration data without Salesforce writes.'

    def handle(self, *args, **options):
        users = {}
        roles = {
            'demo_admin': 'ADMIN',
            'demo_manager': 'BRAND_MANAGER',
            'demo_applicant': 'APPLICANT',
            'demo_auditor': 'AUDITOR',
            'demo_outlet_manager': 'OUTLET_MANAGER',
        }
        for username, role in roles.items():
            user, created = User.objects.get_or_create(
                username=username,
                defaults={'email': f'{username}@example.com'},
            )
            if created:
                user.set_password('Demo-Password-123!')
                user.save()
            user.profile.role = role
            user.profile.save()
            users[username] = user

        applicant_profile, _ = ApplicantProfile.objects.update_or_create(
            user=users['demo_applicant'],
            defaults={
                'investment_capacity': 250000,
                'experience': '3-5 Years',
                'preferred_location': 'Mumbai',
                'details': 'Experienced multi-site retail operator.',
            },
        )

        brand, _ = BrandOwnership.objects.update_or_create(
            salesforce_brand_id='001hg0000000001AAA',
            defaults={
                'brand_name': 'TechNova Foods',
                'manager': users['demo_manager'],
            },
        )

        application, _ = FranchiseApplication.objects.update_or_create(
            applicant=users['demo_applicant'],
            salesforce_opportunity_id='006hg0000000001AAA',
            defaults={
                'opportunity_name': 'Mumbai Central Franchise',
                'brand_name': brand.brand_name,
                'status': 'Approved',
            },
        )
        # Correct the demo relationship defensively if an older local row is reused.
        application.salesforce_brand_id = brand.salesforce_brand_id
        application.save(update_fields=['salesforce_brand_id'])

        agreement, _ = FranchiseAgreement.objects.update_or_create(
            application=application,
            defaults={
                'salesforce_brand_id': brand.salesforce_brand_id,
                'agreement_number': 'FH-DEMO-2026-001',
                'agreement_details': 'Demonstration franchise agreement.',
                'start_date': date.today(),
                'end_date': date.today() + timedelta(days=365),
                'fee': 50000,
                'terms': 'Standard local demonstration terms.',
                'status': 'Signed',
            },
        )

        outlet, _ = Outlet.objects.update_or_create(
            agreement=agreement,
            defaults={
                'name': 'TechNova Mumbai Central',
                'location': 'Mumbai Central, Maharashtra',
                'salesforce_brand_id': brand.salesforce_brand_id,
                'brand_name': brand.brand_name,
                'manager': users['demo_outlet_manager'],
                'operational_status': 'Ready',
                'setup_ready': True,
                'physical_location_confirmed': True,
                'infrastructure_ready': True,
                'equipment_ready': True,
                'staff_ready': True,
                'licenses_ready': True,
                'operational_ready': True,
                'setup_completion_date': date.today(),
                'setup_notes': 'Demonstration setup completed.',
            },
        )

        template, _ = AuditTemplate.objects.update_or_create(
            brand=brand,
            name='Food Safety and Hygiene',
            defaults={
                'description': 'Demonstration outlet compliance checklist.',
                'is_active': True,
            },
        )
        for name, weight, required in [
            ('Fire extinguisher available', 2, True),
            ('Staff hygiene procedures followed', 3, True),
            ('Food storage temperature maintained', 3, True),
            ('Customer seating clean', 2, False),
        ]:
            AuditCriterion.objects.update_or_create(
                template=template,
                name=name,
                defaults={'weight': weight, 'required': required},
            )

        self.stdout.write(self.style.SUCCESS(
            'Created or updated demonstration users and local franchise data.'
        ))
