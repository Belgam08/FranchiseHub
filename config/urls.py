from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('dashboard.urls')),
    path('accounts/', include('accounts.urls')),
    path('franchise/', include('salesforce_api.urls')),
    path('workflows/', include('franchise.urls')),
]