# FranchiseHub Final-Year Report Material

## Abstract

FranchiseHub is a Django-based franchise operations platform that connects
role-based local workflows with Salesforce custom-object integration. It covers
brand verification, applicant onboarding, franchise applications, agreements,
outlets, audit templates, audits, and corrective actions.

## System architecture

The application uses Django models, server-rendered templates, role-aware views,
SQLite for local development, and Salesforce REST and OAuth APIs for integration.
Authorization uses OAuth 2.0 with PKCE, state validation, refresh tokens, and
session-bound credentials.

## Modules

- Authentication and role management
- Applicant profile and opportunity discovery
- Brand and franchise opportunity management
- Application review and agreement workflow
- Outlet setup and operational status
- Audit templates, scheduled audits, and corrective actions
- Salesforce synchronization and status tracking

## Testing

Validation includes Django system checks, migration checks, unit and integration
tests, role-isolation tests, mock Salesforce API tests, live read-only metadata
tests, and live SOQL read tests.

## Limitations

Live Salesforce writes are intentionally opt-in. `Audit_Checklist_Item__c`
requires field publication completion before checklist synchronization can be
enabled.
