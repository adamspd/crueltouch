# client/urls.py
from django.urls import path
from . import views

app_name = 'client'

urlpatterns = [
    # --- Dashboard & Core ---
    path('', views.index, name='client_homepage'),

    # --- Authentication ---
    path('register/', views.register_page, name='register'),
    path('login/', views.login_page, name='login'),
    path('logout/', views.logout_user, name='logout'),

    # --- Profile Management ---
    path('profile/edit/', views.edit_profile, name='edit_profile'),
    path('profile/change-password/', views.change_password, name='change_password'),

    # --- Invoices ---
    path('invoices/', views.invoice_list, name='invoice_list'),
    path('invoices/<str:invoice_number>/', views.invoice_detail, name='invoice_detail'),
    path('invoices/<str:invoice_number>/pdf/', views.invoice_pdf, name='invoice_pdf'),

    # --- Album & Photos ---
    # Moved to bottom to prevent ID collision with other text-based paths
    # Replaced re_path regex with modern <int:pk> converter
    path('<int:pk>/', views.user_album_details, name='album_details'),
    path('<int:pk>/finished/', views.finish_selection, name='finish_selection'),
    path('toggle-favorite/', views.toggle_favorite, name='toggle_favorite'),
]
