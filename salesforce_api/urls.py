
from django.urls import path
from . import views

urlpatterns = [
    # Brand management
    path('brands/', views.brand_list, name='brand_list'),
    path('brands/<str:brand_id>/approve/', views.approve_brand, name='approve_brand'),
    path('brands/<str:brand_id>/reject/', views.reject_brand, name='reject_brand'),

    # Franchise opportunity management
    path('opportunities/', views.opportunity_list, name='opportunity_list'),
    path('opportunities/create/', views.create_opportunity, name='create_opportunity'),
    path(
        'opportunities/<str:opportunity_id>/status/',
        views.update_opportunity_status,
        name='update_opportunity_status',
    ),

    # Salesforce OAuth
    path('salesforce/login/', views.salesforce_login, name='salesforce_login'),
    path('salesforce/callback/', views.salesforce_callback, name='salesforce_callback'),
    path(
        'salesforce/metadata/status/',
        views.salesforce_metadata_status,
        name='salesforce_metadata_status',
    ),
]
