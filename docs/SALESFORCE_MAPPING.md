# Salesforce Mapping Reference

## Brand__c

- Name: Django brand name
- Company_Email__c: company email
- Company_Registration_Number__c: registration number
- Contact_Number__c: contact number
- Headquarters__c: headquarters
- Industry__c: approved industry picklist
- Description__c: description
- Website__c: website
- Registration_Status__c: Submitted, Under Review, Verified, or Rejected

Relationship: local `BrandOwnership.salesforce_brand_id`.

## Franchise_Opportunity__c

- Name, Brand__c, Industry__c, Opportunity_Status__c
- Application_Deadline__c
- Investment_Minimum__c, Investment_Maximum__c
- Target_Location__c
- Required_Experience__c
- Required_Space_Sq_Ft__c
- Eligibility_Criteria__c

Relationship: Brand__c lookup to Brand__c.

## Applicant__c

- Name, Email__c, Phone__c
- Preferred_Location__c
- Investment_Capacity__c
- Business_Experience__c
- Industry_Preference__c
- Property_Available__c
- Available_Space_Sq_Ft__c
- Applicant_Status__c
- Profile_Description__c

## Franchise_Application__c

- Applicant__c lookup
- Franchise_Opportunity__c lookup
- Application_Status__c
- Document_Verification__c
- Investment_Offered__c
- Rejection_Reason__c
- Evaluation_Remarks__c

## Franchise_Agreement__c

- Franchise_Application__c lookup
- Brand__c lookup
- Agreement_Start_Date__c
- Agreement_End_Date__c
- Agreement_Fee__c
- Agreement_Status__c
- Agreement_Document__c

## Outlet__c

- Brand__c lookup
- Franchise_Application__c lookup
- Franchise_Agreement__c lookup
- Outlet_Location__c
- City__c
- State__c
- Opening_Date__c
- Outlet_Status__c
- Outlet_Manager_Name__c
- Contact_Number__c

## Audit_Template__c

- Name
- Brand__c lookup
- Industry__c
- Description__c
- Total_Possible_Score__c
- Template_Status__c

## Audit__c

- Outlet__c lookup
- Audit_Template__c lookup
- Auditor_Name__c
- Scheduled_Date__c
- Audit_Date__c
- Audit_Score__c
- Compliance_Status__c
- Audit_Remarks__c

## Corrective_Action__c

- Audit__c lookup
- Outlet__c lookup
- Issue_Description__c
- Assigned_To__c
- Due_Date__c
- Action_Status__c
- Resolution_Remarks__c

## Audit_Checklist_Item__c
Live REST describe and SOQL are verified.

- `Audit_Template__c` lookup to `Audit_Template__c`
- `Description__c` text area
- `Weight__c` number
- `Required__c` checkbox
