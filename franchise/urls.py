from django.urls import path
from . import views

urlpatterns = [
    path('profile/', views.applicant_profile, name='applicant_profile'),
    path('applicants/', views.applicant_directory, name='applicant_directory'),
    path('applicants/<int:user_id>/invite/', views.invite_applicant, name='invite_applicant'),
    path('apply/', views.apply_for_opportunity, name='apply_for_opportunity'),
    path('applications/my/', views.my_applications, name='my_applications'),
    path('applications/brand/', views.brand_applications, name='brand_applications'),
    path('applications/<int:application_id>/review/', views.review_application, name='review_application'),
    path('agreements/', views.agreement_list, name='agreement_list'),
    path('agreements/<int:agreement_id>/status/', views.update_agreement_status, name='update_agreement_status'),
    path('applications/<int:application_id>/agreement/', views.create_agreement, name='create_agreement'),
    path('outlets/', views.outlet_list, name='outlet_list'),
    path('outlets/<int:outlet_id>/', views.outlet_detail, name='outlet_detail'),
    path('outlets/<int:outlet_id>/setup/', views.update_outlet_setup, name='update_outlet_setup'),
    path('agreements/<int:agreement_id>/outlet/', views.create_outlet, name='create_outlet'),
    path('agreements/<int:agreement_id>/detail/', views.agreement_detail, name='agreement_detail'),
    path('audit/templates/', views.audit_template_list, name='audit_templates'),
    path('audit/templates/create/', views.create_audit_template, name='create_audit_template'),
    path('audit/templates/<int:template_id>/edit/', views.update_audit_template, name='update_audit_template'),
    path('audits/', views.audit_list, name='audit_list'),
    path('audits/<int:audit_id>/', views.audit_detail, name='audit_detail'),
    path('audits/create/', views.create_audit, name='create_audit'),
    path('audits/<int:audit_id>/conduct/', views.conduct_audit, name='conduct_audit'),
    path('corrective-actions/<int:action_id>/close/', views.close_corrective_action, name='close_corrective_action'),
]
