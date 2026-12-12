
from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseForbidden
from django.conf import settings
from django.contrib import messages
from django.views.decorators.http import require_POST

import urllib.parse
import secrets
import hashlib
import base64
import requests
import logging

from franchise.models import BrandOwnership
from .sync_service import SalesforceSyncService


def _soql_quote(value):
    return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"


logger = logging.getLogger(__name__)


class SalesforceReauthenticationRequired(Exception):
    pass


def _clear_salesforce_session(request):
    for key in (
        'salesforce_access_token',
        'salesforce_instance_url',
        'salesforce_refresh_token',
    ):
        request.session.pop(key, None)


def _refresh_salesforce_token(request):
    refresh_token = request.session.get('salesforce_refresh_token')
    if not refresh_token:
        raise SalesforceReauthenticationRequired()

    try:
        response = requests.post(
            f'{settings.SALESFORCE_LOGIN_URL}/services/oauth2/token',
            data={
                'grant_type': 'refresh_token',
                'refresh_token': refresh_token,
                'client_id': settings.SALESFORCE_CLIENT_ID,
                'client_secret': settings.SALESFORCE_CLIENT_SECRET,
            },
            timeout=30,
        )
    except requests.RequestException as exc:
        logger.warning(
            "Salesforce token refresh request failed: %s",
            exc.__class__.__name__,
        )
        raise SalesforceReauthenticationRequired() from exc

    if response.status_code != 200:
        logger.warning(
            "Salesforce token refresh failed with HTTP %s",
            response.status_code,
        )
        raise SalesforceReauthenticationRequired()

    try:
        token_data = response.json()
    except ValueError:
        raise SalesforceReauthenticationRequired()
    access_token = token_data.get('access_token')
    instance_url = token_data.get('instance_url')
    if not access_token or not instance_url:
        raise SalesforceReauthenticationRequired()

    request.session['salesforce_access_token'] = access_token
    request.session['salesforce_instance_url'] = instance_url.rstrip('/')
    return access_token, instance_url.rstrip('/')


def _salesforce_request(request, method, url, **kwargs):
    access_token = request.session.get('salesforce_access_token')
    instance_url = request.session.get('salesforce_instance_url')
    if not access_token or not instance_url:
        raise SalesforceReauthenticationRequired()

    headers = dict(kwargs.pop('headers', {}) or {})
    headers['Authorization'] = f'Bearer {access_token}'
    response = getattr(requests, method)(
        url,
        headers=headers,
        timeout=kwargs.pop('timeout', 30),
        **kwargs,
    )

    if getattr(response, 'status_code', 200) != 401:
        return response

    logger.warning("Salesforce API request returned HTTP 401")
    previous_instance_url = instance_url.rstrip('/')
    try:
        access_token, instance_url = _refresh_salesforce_token(request)
    except SalesforceReauthenticationRequired:
        _clear_salesforce_session(request)
        raise

    refreshed_url = url.replace(
        previous_instance_url,
        instance_url.rstrip('/'),
        1,
    )
    headers['Authorization'] = f'Bearer {access_token}'
    return getattr(requests, method)(
        refreshed_url,
        headers=headers,
        timeout=kwargs.pop('timeout', 30),
        **kwargs,
    )


def _salesforce_api_base(request):
    instance_url = request.session.get('salesforce_instance_url')
    access_token = request.session.get('salesforce_access_token')
    if not instance_url or not access_token:
        raise SalesforceReauthenticationRequired()

    response = _salesforce_request(
        request,
        'get',
        f'{instance_url.rstrip("/")}/services/data/',
    )
    response.raise_for_status()
    versions = response.json()
    if not versions:
        raise SalesforceReauthenticationRequired()
    latest_version = versions[-1]['url']
    return f'{instance_url.rstrip("/")}{latest_version}'


def _require_salesforce_reauthorization(request):
    _clear_salesforce_session(request)
    messages.warning(
        request,
        'Salesforce authorization expired. Please reconnect Salesforce.',
    )
    return redirect('salesforce_login')


@login_required
def salesforce_metadata_status(request):
    access_token = request.session.get('salesforce_access_token')
    instance_url = request.session.get('salesforce_instance_url')
    if not access_token or not instance_url:
        return HttpResponse(
            "Salesforce authorization is missing. Reconnect Salesforce.",
            status=401,
        )
    try:
        response = _salesforce_request(
            request,
            'get',
            f'{instance_url.rstrip("/")}/services/data/',
            timeout=30,
        )
        response.raise_for_status()
    except SalesforceReauthenticationRequired:
        return _require_salesforce_reauthorization(request)
    except requests.RequestException:
        return HttpResponse(
            "Salesforce authorization could not be validated.",
            status=502,
        )
    return HttpResponse(
        "Salesforce authorization is usable.",
        status=200,
    )


# ==========================================
# 1. SALESFORCE LOGIN WITH PKCE
# ==========================================

def salesforce_login(request):
    redirect_uri = settings.SALESFORCE_REDIRECT_URI
    callback_origin = urllib.parse.urlparse(redirect_uri)
    request_origin = urllib.parse.urlparse(
        request.build_absolute_uri('/')
    )

    if (
        callback_origin.scheme == 'https'
        and callback_origin.netloc
        and callback_origin.netloc != request_origin.netloc
    ):
        return redirect(
            f"{callback_origin.scheme}://{callback_origin.netloc}"
            f"{request.path}"
        )

    code_verifier = secrets.token_urlsafe(64)
    oauth_state = secrets.token_urlsafe(32)

    digest = hashlib.sha256(
        code_verifier.encode('utf-8')
    ).digest()

    code_challenge = (
        base64.urlsafe_b64encode(digest)
        .decode('utf-8')
        .rstrip('=')
    )

    request.session['salesforce_code_verifier'] = code_verifier
    request.session['salesforce_oauth_state'] = oauth_state

    params = {
        'response_type': 'code',
        'client_id': settings.SALESFORCE_CLIENT_ID,
        'redirect_uri': settings.SALESFORCE_REDIRECT_URI,
        'scope': 'api refresh_token',
        'code_challenge': code_challenge,
        'code_challenge_method': 'S256',
        'state': oauth_state,
    }

    authorization_url = (
        settings.SALESFORCE_LOGIN_URL
        + '/services/oauth2/authorize?'
        + urllib.parse.urlencode(params)
    )

    return redirect(authorization_url)


# ==========================================
# 2. SALESFORCE CALLBACK
# ==========================================

def salesforce_callback(request):

    if request.method != 'GET':
        return HttpResponse("Invalid request method.", status=405)

    error = request.GET.get('error')

    if error:
        return HttpResponse(
            f"Salesforce authorization failed: {error}"
        )

    code = request.GET.get('code')

    if not code:
        return HttpResponse(
            "Authorization code not received.",
            status=400
        )

    code_verifier = request.session.get(
        'salesforce_code_verifier'
    )
    oauth_state = request.session.get(
        'salesforce_oauth_state'
    )
    returned_state = request.GET.get('state')

    if not oauth_state or not returned_state:
        return HttpResponse(
            "OAuth state is missing.",
            status=400
        )

    if not secrets.compare_digest(oauth_state, returned_state):
        return HttpResponse(
            "OAuth state validation failed.",
            status=400
        )

    if not code_verifier:
        return HttpResponse(
            "PKCE code verifier is missing.",
            status=400
        )

    token_url = (
        settings.SALESFORCE_LOGIN_URL
        + '/services/oauth2/token'
    )

    data = {
        'grant_type': 'authorization_code',
        'code': code,
        'client_id': settings.SALESFORCE_CLIENT_ID,
        'client_secret': settings.SALESFORCE_CLIENT_SECRET,
        'redirect_uri': settings.SALESFORCE_REDIRECT_URI,
        'code_verifier': code_verifier,
    }

    try:
        response = requests.post(
            token_url,
            data=data,
            timeout=30
        )

        if response.status_code == 200:

            try:
                token_data = response.json()
            except ValueError:
                return HttpResponse(
                    "Salesforce token response was invalid.",
                    status=502,
                )
            access_token = token_data.get('access_token')
            instance_url = token_data.get('instance_url')
            if not access_token or not instance_url:
                return HttpResponse(
                    "Salesforce token response was incomplete.",
                    status=502,
                )

            request.session['salesforce_access_token'] = (
                access_token
            )

            request.session['salesforce_instance_url'] = (
                instance_url.rstrip('/')
            )
            if token_data.get('refresh_token'):
                request.session['salesforce_refresh_token'] = (
                    token_data['refresh_token']
                )

            request.session.pop(
                'salesforce_code_verifier',
                None
            )
            request.session.pop(
                'salesforce_oauth_state',
                None
            )

            return redirect(
                'opportunity_list'
            )

        logger.warning(
            "Salesforce authorization-code exchange failed with HTTP %s",
            response.status_code,
        )
        return HttpResponse(
            "Salesforce token exchange failed. Please reconnect Salesforce.",
            status=400,
        )

    except requests.RequestException:
        return HttpResponse(
            "Salesforce connection error.",
            status=500
        )


# ==========================================
# 3. BRAND MANAGEMENT
# ==========================================

@login_required
def brand_list(request):
    try:
        role = getattr(getattr(request.user, 'profile', None), 'role', None)
        if role not in {'ADMIN', 'BRAND_MANAGER', 'APPLICANT'}:
            return HttpResponseForbidden(
                "This role is not permitted to access brand records."
            )

        api_base = _salesforce_api_base(request)
        headers = {
            'Authorization': (
                f"Bearer {request.session['salesforce_access_token']}"
            )
        }

        # REGISTER A NEW BRAND
        if request.method == 'POST':
            if (
                not hasattr(request.user, 'profile')
                or request.user.profile.role not in ['ADMIN', 'BRAND_MANAGER']
            ):
                return HttpResponseForbidden(
                    "Only Administrators and Brand Managers can register brands."
                )

            brand_data = {
                'Name': request.POST.get('brand_name', '').strip(),
                'Company_Email__c': request.POST.get('company_email', '').strip(),
                'Company_Registration_Number__c': request.POST.get('registration_number', '').strip(),
                'Contact_Number__c': request.POST.get('contact_number', '').strip(),
                'Description__c': request.POST.get('description', '').strip(),
                'Headquarters__c': request.POST.get('headquarters', '').strip(),
                'Industry__c': request.POST.get('industry', ''),
                'Registration_Status__c': 'Submitted',
                'Website__c': request.POST.get('website', '').strip(),
            }

            if not brand_data['Name'] or not brand_data['Industry__c']:
                messages.error(
                    request,
                    'Brand Name and Industry are required.'
                )
                return redirect('brand_list')
            if not brand_data['Company_Email__c']:
                messages.error(
                    request,
                    'Company Email is required by Salesforce.',
                )
                return redirect('brand_list')

            sync_service = SalesforceSyncService(request)
            created_brand_id = sync_service.create_record(
                'Brand__c',
                f"brand:{brand_data['Name']}:{request.user.id}",
                brand_data,
            )

            if created_brand_id:
                if request.user.profile.role == 'BRAND_MANAGER':
                    BrandOwnership.objects.update_or_create(
                        salesforce_brand_id=created_brand_id,
                        defaults={
                            'brand_name': brand_data['Name'],
                            'manager': request.user,
                        },
                    )
                messages.success(
                    request,
                    'Brand successfully registered in Salesforce!'
                )
                return redirect('brand_list')

            messages.error(
                request,
                'Brand creation failed or is pending synchronization retry.',
            )

        # FETCH BRAND RECORDS
        if role == 'ADMIN':
            soql = (
                "SELECT Id, Name, Industry__c, "
                "Registration_Status__c, Company_Email__c "
                "FROM Brand__c ORDER BY CreatedDate DESC"
            )
        elif role == 'BRAND_MANAGER':
            owned_ids = list(
                BrandOwnership.objects.filter(manager=request.user)
                .values_list('salesforce_brand_id', flat=True)
            )
            if owned_ids:
                quoted_ids = ', '.join(
                    _soql_quote(brand_id)
                    for brand_id in owned_ids
                )
                soql = (
                    "SELECT Id, Name, Industry__c, "
                    "Registration_Status__c, Company_Email__c "
                    f"FROM Brand__c WHERE Id IN ({quoted_ids}) "
                    "ORDER BY CreatedDate DESC"
                )
            else:
                soql = "SELECT Id, Name FROM Brand__c WHERE Id = null"
        else:
            soql = (
                "SELECT Id, Name, Industry__c, Registration_Status__c "
                "FROM Brand__c "
                "WHERE Registration_Status__c = 'Verified' "
                "ORDER BY CreatedDate DESC"
            )

        query_url = f'{api_base}/query/'

        response = _salesforce_request(
            request,
            'get',
            query_url,
            params={'q': soql},
            timeout=30
        )

        response.raise_for_status()

        records = response.json().get('records', [])

        industries = [
            'Food & Beverage',
            'Retail',
            'Education',
            'Fitness',
            'Healthcare',
            'Other'
        ]

        return render(
            request,
            'franchise/brand_list.html',
            {
                'brands': records,
                'industries': industries
            }
        )

    except SalesforceReauthenticationRequired:
        return _require_salesforce_reauthorization(request)
    except requests.RequestException:
        logger.warning("Salesforce brand query/request failed")
        return HttpResponse("Salesforce API request failed.", status=502)


# ==========================================
# 4. ADMIN BRAND STATUS UPDATE
# ==========================================

@login_required
@require_POST
def update_brand_status(request, brand_id, new_status):

    # Only Platform Admin can update brand status
    if (
        not hasattr(request.user, 'profile')
        or request.user.profile.role != 'ADMIN'
    ):
        return HttpResponseForbidden(
            "Only Platform Admin can update brand registrations."
        )

    if new_status not in ['Verified', 'Rejected']:
        return HttpResponse("Invalid status.", status=400)

    if not request.session.get('salesforce_access_token') or not request.session.get('salesforce_instance_url'):
        messages.error(request, "Salesforce is not connected.")
        return redirect('brand_list')

    try:
        api_base = _salesforce_api_base(request)
        update_url = f'{api_base}/sobjects/Brand__c/{brand_id}'
        response = _salesforce_request(
            request,
            'patch',
            update_url,
            json={
                'Registration_Status__c': new_status
            },
            timeout=30
        )

        if response.status_code == 204:
            sync_service = SalesforceSyncService(request)
            sync_service.update_record(
                'Brand__c',
                f'brand-status:{brand_id}',
                brand_id,
                {'Registration_Status__c': new_status},
            )

            if new_status == 'Verified':
                messages.success(
                    request,
                    'Brand approved successfully!'
                )
            else:
                messages.success(
                    request,
                    'Brand registration rejected.'
                )

        else:
            messages.error(
                request,
                f"Salesforce update failed: {response.text}"
            )

    except SalesforceReauthenticationRequired:
        return _require_salesforce_reauthorization(request)
    except requests.RequestException:
        logger.warning("Salesforce brand status update request failed")
        messages.error(request, "Salesforce connection failed.")

    return redirect('brand_list')


# ==========================================
# 5. APPROVE BRAND
# ==========================================

@require_POST
@login_required
def approve_brand(request, brand_id):

    return update_brand_status(
        request,
        brand_id,
        'Verified'
    )


# ==========================================
# 6. REJECT BRAND
# ==========================================

@require_POST
@login_required
def reject_brand(request, brand_id):

    return update_brand_status(
        request,
        brand_id,
        'Rejected'
    )

# ==========================================
# 7. FRANCHISE OPPORTUNITY LIST
# ==========================================


@login_required
def opportunity_list(request):
    try:
        user_role = (
            request.user.profile.role
            if hasattr(request.user, 'profile')
            else None
        )

        if user_role not in {'ADMIN', 'BRAND_MANAGER', 'APPLICANT'}:
            return HttpResponseForbidden(
                "This role is not permitted to access opportunity records."
            )

        api_base = _salesforce_api_base(request)

        # Base SOQL query
        soql = (
            "SELECT Id, Name, Industry__c, Opportunity_Status__c, "
            "Application_Deadline__c, Investment_Minimum__c, "
            "Investment_Maximum__c, Target_Location__c, "
            "Required_Experience__c, Brand__c, Brand__r.Name "
            "FROM Franchise_Opportunity__c "
        )

        # Applicants can see only Active opportunities
        # belonging to Verified brands
        if user_role == 'APPLICANT':
            soql += (
                "WHERE Opportunity_Status__c = 'Active' "
                "AND Brand__r.Registration_Status__c = 'Verified' "
            )
        elif user_role == 'BRAND_MANAGER':
            owned_ids = list(
                BrandOwnership.objects.filter(manager=request.user)
                .values_list('salesforce_brand_id', flat=True)
            )
            if owned_ids:
                quoted_ids = ', '.join(
                    _soql_quote(brand_id)
                    for brand_id in owned_ids
                )
                soql += f"WHERE Brand__c IN ({quoted_ids}) "
            else:
                soql += "WHERE Id = null "
        elif user_role == 'ADMIN':
            pass

        soql += "ORDER BY CreatedDate DESC"

        response = _salesforce_request(
            request,
            'get',
            f'{api_base}/query/',
            params={'q': soql},
            timeout=30
        )
        response.raise_for_status()

        opportunities = response.json().get('records', [])

        return render(
            request,
            'franchise/opportunity_list.html',
            {
                'opportunities': opportunities
            }
        )

    except SalesforceReauthenticationRequired:
        return _require_salesforce_reauthorization(request)
    except requests.RequestException:
        logger.warning("Salesforce opportunity query/request failed")
        return HttpResponse("Salesforce API request failed.", status=502)


# ==========================================
# 9. SECURE OPPORTUNITY STATUS UPDATE
# ==========================================

@login_required
@require_POST
def update_opportunity_status(request, opportunity_id):
    if (
        not hasattr(request.user, 'profile')
        or request.user.profile.role != 'BRAND_MANAGER'
    ):
        return HttpResponseForbidden(
            "Only Brand Managers can manage opportunities."
        )

    new_status = request.POST.get('status', '').strip()
    if new_status not in ['Draft', 'Active', 'Closed']:
        return HttpResponse("Invalid status.", status=400)

    if not request.session.get('salesforce_access_token') or not request.session.get('salesforce_instance_url'):
        return HttpResponse("Salesforce is not connected.", status=400)

    try:
        api_base = _salesforce_api_base(request)

        opportunity_soql = (
            "SELECT Id, Brand__c FROM Franchise_Opportunity__c "
            f"WHERE Id = {_soql_quote(opportunity_id)}"
        )
        opportunity_response = _salesforce_request(
            request,
            'get',
            f'{api_base}/query/',
            params={'q': opportunity_soql},
            timeout=30,
        )
        opportunity_response.raise_for_status()
        records = opportunity_response.json().get('records', [])
        if not records:
            return HttpResponse("Opportunity not found.", status=404)

        brand_id = records[0].get('Brand__c')
        owned = BrandOwnership.objects.filter(
            manager=request.user,
            salesforce_brand_id=brand_id,
        ).exists()
        if not owned:
            return HttpResponseForbidden(
                "You do not own this opportunity."
            )

        if new_status == 'Active':
            brand_soql = (
                "SELECT Id, Registration_Status__c FROM Brand__c "
                f"WHERE Id = {_soql_quote(brand_id)}"
            )
            brand_response = _salesforce_request(
                request,
                'get',
                f'{api_base}/query/',
                params={'q': brand_soql},
                timeout=30,
            )
            brand_response.raise_for_status()
            brands = brand_response.json().get('records', [])
            if not brands or brands[0].get('Registration_Status__c') != 'Verified':
                return HttpResponseForbidden(
                    "Only verified brands can publish Active opportunities."
                )

        update_url = (
            f'{api_base}/sobjects/Franchise_Opportunity__c/'
            f'{opportunity_id}'
        )
        sync_service = SalesforceSyncService(request)
        updated = sync_service.update_record(
            'Franchise_Opportunity__c',
            opportunity_id,
            opportunity_id,
            {'Opportunity_Status__c': new_status},
        )
        if not updated:
            messages.error(
                request,
                'Salesforce opportunity update failed.',
            )
        else:
            messages.success(
                request,
                f"Opportunity status changed to {new_status}.",
            )
        return redirect('opportunity_list')

    except SalesforceReauthenticationRequired:
        return _require_salesforce_reauthorization(request)
    except requests.RequestException:
        logger.warning("Salesforce opportunity status update request failed")
        return HttpResponse("Salesforce API request failed.", status=502)



# ==========================================
# 8. CREATE FRANCHISE OPPORTUNITY
# ==========================================

@login_required
def create_opportunity(request):

    if (
        not hasattr(request.user, 'profile')
        or request.user.profile.role != 'BRAND_MANAGER'
    ):
        return HttpResponseForbidden(
            "Only Brand Managers can create opportunities."
        )

    if not request.session.get('salesforce_access_token') or not request.session.get('salesforce_instance_url'):
        return HttpResponse(
            "Salesforce is not connected. Please connect first."
        )

    try:
        api_base = _salesforce_api_base(request)

        # Fetch verified brands for the dropdown
        owned_brand_ids = list(
            BrandOwnership.objects.filter(manager=request.user)
            .values_list('salesforce_brand_id', flat=True)
        )
        if owned_brand_ids:
            quoted_ids = ', '.join(
                _soql_quote(brand_id)
                for brand_id in owned_brand_ids
            )
            brand_soql = (
                "SELECT Id, Name FROM Brand__c "
                f"WHERE Id IN ({quoted_ids}) "
                "AND Registration_Status__c = 'Verified' "
                "ORDER BY Name"
            )
        else:
            brand_soql = (
                "SELECT Id, Name FROM Brand__c "
                "WHERE Id = null "
            )

        brand_response = _salesforce_request(
            request,
            'get',
            f'{api_base}/query/',
            params={'q': brand_soql},
            timeout=30
        )
        brand_response.raise_for_status()

        brands = brand_response.json().get('records', [])

        industries = [
            'Food & Beverage',
            'Retail',
            'Education',
            'Fitness',
            'Healthcare',
            'Other'
        ]

        experiences = [
            'No Experience',
            '1-2 Years',
            '3-5 Years',
            '5+ Years'
        ]

        if request.method == 'POST':

            brand_id = request.POST.get('brand_id', '').strip()

            # Confirm that the selected brand is verified
            valid_brand_ids = [brand['Id'] for brand in brands]

            if brand_id not in valid_brand_ids:
                messages.error(request, 'Please select a valid verified brand.')
                return redirect('create_opportunity')

            opportunity_data = {
                'Name': request.POST.get('opportunity_name', '').strip(),
                'Brand__c': brand_id,
                'Industry__c': request.POST.get('industry', ''),
                'Opportunity_Status__c': 'Draft',
                'Target_Location__c': request.POST.get('target_location', '').strip(),
                'Eligibility_Criteria__c': request.POST.get('eligibility_criteria', '').strip(),
                'Required_Experience__c': request.POST.get('required_experience', ''),
            }

            deadline = request.POST.get('application_deadline', '').strip()
            minimum = request.POST.get('investment_minimum', '').strip()
            maximum = request.POST.get('investment_maximum', '').strip()
            space = request.POST.get('required_space', '').strip()

            if not opportunity_data['Name'] or not opportunity_data['Industry__c']:
                messages.error(request, 'Opportunity Name and Industry are required.')
                return redirect('create_opportunity')

            if deadline:
                opportunity_data['Application_Deadline__c'] = deadline

            try:
                if minimum:
                    opportunity_data['Investment_Minimum__c'] = float(minimum)

                if maximum:
                    opportunity_data['Investment_Maximum__c'] = float(maximum)

                if space:
                    opportunity_data['Required_Space_Sq_Ft__c'] = int(space)

            except ValueError:
                messages.error(request, 'Enter valid numeric investment and space values.')
                return redirect('create_opportunity')

            if (
                minimum and maximum
                and float(minimum) > float(maximum)
            ):
                messages.error(
                    request,
                    'Minimum investment cannot exceed maximum investment.'
                )
                return redirect('create_opportunity')

            sync_service = SalesforceSyncService(request)
            created_opportunity_id = sync_service.create_record(
                'Franchise_Opportunity__c',
                f"opportunity:{opportunity_data['Name']}:{request.user.id}",
                opportunity_data,
            )

            if created_opportunity_id:
                messages.success(
                    request,
                    'Franchise opportunity created successfully!'
                )
                return redirect('opportunity_list')

            messages.error(
                request,
                'Franchise opportunity creation failed or is pending synchronization retry.',
            )

        return render(
            request,
            'franchise/create_opportunity.html',
            {
                'brands': brands,
                'industries': industries,
                'experiences': experiences
            }
        )

    except requests.RequestException:
        logger.warning("Salesforce opportunity creation request failed")
        return HttpResponse("Salesforce API request failed.", status=502)

