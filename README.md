# FranchiseHub

FranchiseHub is a Django franchise onboarding, application, agreement, outlet, and audit management platform with Salesforce OAuth and REST integration.

## Features

- Role-based authentication and dashboards for administrators, brand managers, applicants, auditors, and outlet managers
- Brand registration and Salesforce verification
- Franchise opportunity discovery and creation
- Applicant profiles, invitations, applications, and application review
- Agreement, outlet setup, audit template, audit, and corrective-action workflows
- Salesforce OAuth 2.0 authorization with PKCE, refresh tokens, safe sync records, and role-scoped SOQL queries

## Supported roles

- Administrator
- Brand Manager
- Applicant
- Auditor
- Outlet Manager
- Django superuser, which is treated as an Administrator

## Local setup

1. Create and activate a virtual environment.
2. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and configure local values.
4. Apply database migrations:
   ```powershell
   python manage.py migrate
   ```
5. Create an administrator:
   ```powershell
   python manage.py createsuperuser
   ```
6. Start the development server:
   ```powershell
   python manage.py runserver
   ```

Open `http://127.0.0.1:8000/`.

## Salesforce setup

Create a Salesforce External/Connected App and configure the callback URL defined by `SALESFORCE_REDIRECT_URI`. Enable OAuth for the API and refresh-token scopes. The app requires the Salesforce custom objects and fields referenced in `salesforce_api/views.py`; field names must match the target Salesforce org.

Never commit `.env`, OAuth tokens, refresh tokens, or client secrets.

Live Salesforce writes are disabled by default. Set `SALESFORCE_SYNC_ENABLED=True`
only after reviewing the target Salesforce Playground and explicitly approving
outbound creates and updates.

## Salesforce object mappings

The live org exposes these custom objects and is read-accessible:
`Brand__c`, `Franchise_Opportunity__c`, `Applicant__c`,
`Franchise_Application__c`, `Franchise_Agreement__c`, `Outlet__c`,
`Audit_Template__c`, `Audit__c`, `Audit_Checklist_Item__c`, and
`Corrective_Action__c`.

`Audit_Checklist_Item__c` fields are live and verified after a dedicated
permission set was assigned. Django stores Salesforce IDs and synchronizes
checklist criteria when live writes are enabled.

Synchronization is implemented for all ten existing objects. It stores the
Salesforce 18-character ID on the corresponding Django model and uses existing
sync records for create/update idempotency and safe error reporting.

Additional project documentation:

- [Architecture](docs/ARCHITECTURE.md)
- [Database design](docs/DATABASE_DESIGN.md)
- [Salesforce mapping](docs/SALESFORCE_MAPPING.md)
- [Demonstration guide](docs/DEMONSTRATION.md)
- [Final-year report material](docs/REPORT_MATERIAL.md)

## Tests

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

## Production settings

Set `DJANGO_ENV=production`, provide `DJANGO_SECRET_KEY`, set `ALLOWED_HOSTS`, and set `CSRF_TRUSTED_ORIGINS`. Production mode enables secure cookies and SSL redirect when `SECURE_SSL_REDIRECT=True` (the default). Configure a persistent database and static-file hosting before deployment.
