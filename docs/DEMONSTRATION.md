# FranchiseHub Demonstration Guide

## Start the application

```powershell
venv\Scripts\python.exe manage.py migrate
venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Open `http://127.0.0.1:8000/`.

To create realistic local demo users and records:

```powershell
venv\Scripts\python.exe manage.py create_demo_data
```

Demo accounts use username `demo_admin`, `demo_manager`, `demo_applicant`,
`demo_auditor`, or `demo_outlet_manager` and password `Demo-Password-123!`.

## Demonstration flow

1. Register an applicant and complete the applicant profile.
2. Sign in as a brand manager.
3. Register and verify a brand.
4. Create a franchise opportunity.
5. Sign in as an applicant and apply.
6. Return to the brand manager and review the application.
7. Approve the application and create a signed agreement.
8. Create an outlet and assign an outlet manager.
9. Configure an audit template and schedule an audit.
10. Sign in as an auditor and complete the audit.
11. Review and close corrective actions.

## Salesforce demonstration

1. Sign in to the Salesforce-connected Django account.
2. Open `/franchise/salesforce/login/`.
3. Complete Salesforce consent.
4. Open `/franchise/salesforce/metadata/status/`.
5. Demonstrate Salesforce reads by browsing brands and opportunities.

Live writes remain disabled until `SALESFORCE_SYNC_ENABLED=True` is explicitly
enabled and approved.
