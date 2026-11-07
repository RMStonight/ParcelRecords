from django.urls import include, path
from records.views import RecordLoginView, RecordLogoutView, password_change
from .health import health

urlpatterns = [
    path('healthz', health, name='health'),
    path('login/', RecordLoginView.as_view(), name='login'),
    path('logout/', RecordLogoutView.as_view(), name='logout'),
    path('password/', password_change, name='password_change'),
    path('', include('records.urls')),
]
