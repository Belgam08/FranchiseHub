# FranchiseHub Architecture

## Application structure

- `accounts`: Django users and role profiles
- `dashboard`: role-specific overview metrics
- `franchise`: local brand ownership, applications, agreements, outlets, audits, criteria, and corrective actions
- `salesforce_api`: OAuth, REST API access, synchronization, and Salesforce callbacks
- `templates`: server-rendered Bootstrap user interface
- `static`: shared styling

## Roles

- Administrator: platform-wide visibility and brand verification
- Brand Manager: owned brand, application, agreement, outlet, and audit operations
- Applicant: profile, opportunity discovery, applications, and owned agreement access
- Auditor: assigned audit execution
- Outlet Manager: assigned outlet, audit, setup, and corrective-action operations
- Django superuser: platform administration equivalent to Administrator

## Salesforce model relationships

- Brand `Brand__c` owns franchise opportunities and local brand ownership records.
- Applicant `Applicant__c` relates to franchise applications.
- Franchise applications reference applicants and opportunities.
- Agreements reference applications and brands.
- Outlets reference brands, applications, and agreements.
- Audit templates reference brands.
- Audits reference outlets and templates.
- Corrective actions reference audits and outlets.

## Security model

- Django authentication and CSRF protection protect mutations.
- Role checks enforce object access in business views.
- Brand, applicant, outlet, and auditor scopes restrict list and detail queries.
- Salesforce OAuth uses PKCE, state validation, short-lived access tokens, and refresh tokens.
- Live synchronization is disabled unless `SALESFORCE_SYNC_ENABLED=True`.
- Salesforce sync records preserve operation status without storing secrets.

## Salesforce metadata state

Nine custom objects are verified live:
`Brand__c`, `Franchise_Opportunity__c`, `Applicant__c`,
`Franchise_Application__c`, `Franchise_Agreement__c`, `Outlet__c`,
`Audit_Template__c`, `Audit__c`, and `Corrective_Action__c`.

`Audit_Checklist_Item__c` custom fields are now live and verified through REST
describe and SOQL after a dedicated FranchiseHub permission set was assigned.
