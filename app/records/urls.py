from django.urls import path
from . import views

app_name = 'records'
urlpatterns = [
    path('', views.parcel_list, name='list'),
    path('records/new/', views.parcel_create, name='create'),
    path('records/<uuid:pk>/', views.parcel_detail, name='detail'),
    path('records/<uuid:pk>/edit/', views.parcel_edit, name='edit'),
    path('records/<uuid:pk>/delete/', views.parcel_delete, name='delete'),
    path('records/<uuid:pk>/restore/', views.parcel_restore, name='restore'),
    path('photos/<uuid:pk>/', views.photo, name='photo'),
    path('photos/<uuid:pk>/preview/', views.photo_preview, name='photo_preview'),
    path('users/', views.users, name='users'),
    path('users/new/', views.user_create, name='user_create'),
    path('users/<int:pk>/edit/', views.user_edit, name='user_edit'),
    path('users/<int:pk>/reset-password/', views.user_reset, name='user_reset'),
    path('audit/', views.audit, name='audit'),
    path('export.csv', views.export_csv, name='export'),
]
